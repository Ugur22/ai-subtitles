from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
DEPLOY_IMAGE = REPO / "infra" / "scripts" / "deploy_image.sh"


def test_deploy_sh_is_the_only_deployment_definition():
    for stale in ("cloudrun-service.yaml", "deploy-yaml.sh", "redeploy-only.sh"):
        assert not (BACKEND / stale).exists()
    assert not list(BACKEND.glob("cloudrun-*.yaml"))


def test_worker_job_gets_its_timeout_and_can_dispatch_continuations():
    script = DEPLOY_IMAGE.read_text(encoding="utf-8")
    worker = script[script.index("deploy_worker_job() {"):]
    worker = worker[:worker.index("\n}\n")]

    assert '--task-timeout="${WORKER_TASK_TIMEOUT}"' in worker
    assert "CLOUD_RUN_TASK_TIMEOUT=${WORKER_TASK_TIMEOUT}" in worker
    assert "WORKER_JOB_NAME=${WORKER_JOB_NAME}" in worker
    assert '--max-retries="${WORKER_MAX_RETRIES}"' in worker
    assert 'WORKER_MAX_RETRIES="0"' in script


def test_skip_build_only_skips_the_image_build():
    script = DEPLOY_IMAGE.read_text(encoding="utf-8")
    main = script[script.index("\nmain() {"):]

    assert "--skip-build) SKIP_BUILD=\"true\"" in script
    assert main.index('if [ "${SKIP_BUILD}" == "true" ]') < main.index("build_and_push")
    assert main.index("build_and_push") < main.index("deploy_to_cloud_run") < main.index("deploy_worker_job")


def test_deploy_sh_delegates_to_the_shared_deploy_script():
    wrapper = (BACKEND / "deploy.sh").read_text(encoding="utf-8")
    assert "infra/scripts/deploy_image.sh" in wrapper
    assert "gcloud run" not in wrapper


def test_images_are_immutable_and_shared_by_service_and_job():
    script = DEPLOY_IMAGE.read_text(encoding="utf-8")
    for path in (DEPLOY_IMAGE, BACKEND / "cloudbuild.yaml", BACKEND / "deploy.sh", REPO / "infra/scripts/rollback.sh"):
        # Secret versions stay :latest on purpose; only image references must be pinned.
        assert "ai-subs-backend:latest" not in path.read_text(encoding="utf-8"), path
    assert 'IMAGE_REPO="${REGION}-docker.pkg.dev/${PROJECT_ID}/ai-subs-repo/ai-subs-backend"' in script
    assert "rev-parse --short=12 HEAD" in script
    assert 'IMAGE_TAG="${sha}-dirty"' in script
    for function in ("deploy_to_cloud_run() {", "deploy_worker_job() {"):
        body = script[script.index(function):]
        body = body[:body.index("\n}\n")]
        assert '--image="${IMAGE_REF}"' in body


def test_a_dirty_tree_is_refused_before_any_gcloud_call():
    main = DEPLOY_IMAGE.read_text(encoding="utf-8")
    main = main[main.index("\nmain() {"):]
    assert main.index("resolve_tag") < main.index("check_prerequisites")


def _hub_pin(text):
    import re
    match = re.search(r"huggingface-hub==([\w.]+)", text)
    assert match, "huggingface-hub must be pinned"
    return match.group(1)


def test_model_fetch_layer_uses_the_runtime_huggingface_hub_version():
    # Fetch runs before requirements.txt; a different hub version could write a cache layout the runtime can't read.
    dockerfile = (BACKEND / "Dockerfile").read_text()
    assert _hub_pin(dockerfile) == _hub_pin((BACKEND / "requirements.txt").read_text())


def test_download_models_imports_only_stdlib_and_huggingface_hub():
    import ast
    import sys

    def third_party_imports(name):
        imported = set()
        for node in ast.walk(ast.parse((BACKEND / name).read_text())):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module.split(".")[0])
        return imported - set(sys.stdlib_module_names)

    assert third_party_imports("download_models.py") == {"huggingface_hub", "whisper_models"}
    assert third_party_imports("whisper_models.py") == set()
    assert "COPY download_models.py whisper_models.py /tmp/models/" in (BACKEND / "Dockerfile").read_text()


def test_transformers_reads_the_cache_snapshot_download_writes():
    # TRANSFORMERS_CACHE overrides HF_HOME/hub in transformers 4.x, so the baked
    # models would be invisible offline (build a27d789c failed this way).
    for name in ("Dockerfile", "download_models.py", "verify_models.py", "deploy.sh"):
        assert "TRANSFORMERS_CACHE" not in (BACKEND / name).read_text(encoding="utf-8"), name


def test_models_are_fetched_before_requirements_and_verified_after():
    lines = (BACKEND / "Dockerfile").read_text().splitlines()

    def index_of(fragment):
        return next(i for i, line in enumerate(lines) if fragment in line)

    fetch = index_of("python /tmp/models/download_models.py")
    torch = index_of("pip install --no-cache-dir torch==")
    requirements = index_of("COPY requirements.txt")
    verify = index_of("python /tmp/models/verify_models.py")
    app_copy = index_of("COPY . .")
    assert fetch < torch < requirements < verify < app_copy


def _cloudbuild_script():
    import yaml

    steps = yaml.safe_load((BACKEND / "cloudbuild.yaml").read_text(encoding="utf-8"))["steps"]
    assert len(steps) == 1
    return steps[0]["args"][-1]


def test_cloud_build_uses_a_registry_layer_cache():
    # Cache hits are never downloaded: no full-image pulls before the build.
    cloudbuild = (BACKEND / "cloudbuild.yaml").read_text(encoding="utf-8")
    script = _cloudbuild_script()
    assert "docker pull" not in cloudbuild and "'pull'" not in cloudbuild
    assert "--driver docker-container" in script
    assert "docker buildx build --push" in script
    assert "-t '${_IMAGE}'" in script
    assert "--cache-from 'type=registry,ref=${_CACHE}'" in script
    cache_to = script[script.index("--cache-to"):]
    for option in ("type=registry,ref=${_CACHE}", "mode=max", "image-manifest=true", "ignore-error=true"):
        assert option in cache_to, option


def test_cloud_build_pushes_a_single_image_manifest():
    # Attestations would add untagged child versions that the keep-count cleanup counts and deletes.
    script = _cloudbuild_script()
    assert "--provenance=false" in script
    assert "--sbom=false" in script


def test_cloud_build_script_has_no_bash_variables_cloud_build_would_substitute():
    import re

    assert set(re.findall(r"\$\{?\w+", _cloudbuild_script())) == {"${_IMAGE", "${_CACHE"}


def test_deploy_passes_exactly_the_substitutions_cloud_build_declares():
    import re
    import yaml

    declared = set(yaml.safe_load((BACKEND / "cloudbuild.yaml").read_text(encoding="utf-8"))["substitutions"])
    script = DEPLOY_IMAGE.read_text(encoding="utf-8")
    passed = re.search(r'--substitutions="([^"]+)"', script).group(1)
    assert {pair.split("=", 1)[0] for pair in passed.split(",")} == declared


def test_build_cache_lives_in_its_own_package():
    import re

    script = DEPLOY_IMAGE.read_text(encoding="utf-8")
    image_repo = re.search(r'^IMAGE_REPO="([^"]+)"', script, re.M).group(1)
    cache_ref = re.search(r'^CACHE_REF="([^"]+)"', script, re.M).group(1)
    cache_package = cache_ref.rsplit(":", 1)[0]
    assert cache_package.rsplit("/", 1)[0] == image_repo.rsplit("/", 1)[0]
    assert cache_package != image_repo
    assert "_CACHE=${CACHE_REF}" in script


def _function_body(script, name):
    body = script[script.index(f"{name}() {{"):]
    return body[:body.index("\n}\n")]


def test_the_running_image_is_tagged_after_a_successful_deploy():
    script = DEPLOY_IMAGE.read_text(encoding="utf-8")
    main = script[script.index("\nmain() {"):]
    assert main.index("deploy_worker_job") < main.index("verify_deployment") < main.index("tag_deployed_image")
    assert 'DEPLOYED_TAG="deployed"' in script
    assert 'DEPLOYED_PREV_TAG="deployed-prev"' in script

    tagging = _function_body(script, "tag_deployed_image")
    assert '"${IMAGE_REPO}:${DEPLOYED_TAG}"' in tagging
    # A same-image redeploy must not move :deployed-prev off the real rollback target.
    assert '[ "${previous}" != "${current}" ]' in tagging


def test_a_tagging_failure_never_fails_a_deploy_that_succeeded():
    tagging = _function_body(DEPLOY_IMAGE.read_text(encoding="utf-8"), "tag_deployed_image")
    assert "exit" not in tagging and "return 1" not in tagging
    commands = tagging.split("gcloud artifacts docker tags add")[1:]
    assert len(commands) == 2
    for command in commands:
        assert "|| tag_warning" in command


def _requirement_lines(path):
    lines = []
    for raw in path.read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            lines.append(line)
    return lines


def _canonical(name):
    import re
    return re.sub(r"[-_.]+", "-", name).lower()


def _constraint_pins():
    pins = {}
    for line in _requirement_lines(BACKEND / "constraints.txt"):
        name, version = line.split("==")
        pins[_canonical(name)] = version
    return pins


# Installed by the Dockerfile's own torch step from the cu126 index.
_TORCH_STACK = {"torch", "torchaudio"}


def test_requirements_install_uses_the_constraints_lock():
    # Without -c, any requirements.txt edit re-resolves every unpinned package to its newest release.
    dockerfile = (BACKEND / "Dockerfile").read_text()
    assert "COPY requirements.txt constraints.txt ./" in dockerfile
    assert "pip install --no-cache-dir -r requirements.txt -c constraints.txt" in dockerfile


def test_every_direct_requirement_is_locked_to_a_compatible_version():
    import re

    pins = _constraint_pins()
    for requirement in _requirement_lines(BACKEND / "requirements.txt"):
        name = _canonical(re.split(r"[<>=!~\[;\s]", requirement, maxsplit=1)[0])
        if name in _TORCH_STACK:
            continue
        assert name in pins, f"{name} is not in constraints.txt"
        exact = re.search(r"==\s*([\w.+]+)", requirement)
        if exact:
            assert pins[name] == exact.group(1), f"{name}: requirements.txt pins {exact.group(1)}, constraints.txt {pins[name]}"


_LOCAL_SECRETS = (".env.*", "api-key-transcribe", "*.key", "*.pem", "local_data/")


def test_build_context_excludes_local_secrets_and_data():
    # .gcloudignore pulls these in through #!include:.gitignore; .dockerignore has no include.
    assert "#!include:.gitignore" in (BACKEND / ".gcloudignore").read_text()
    for name in (".gitignore", ".dockerignore"):
        lines = (BACKEND / name).read_text().splitlines()
        for pattern in _LOCAL_SECRETS:
            assert pattern in lines, f"{name} must exclude {pattern}"


def test_image_swaps_in_gpu_onnxruntime_and_headless_opencv_from_the_lock():
    dockerfile = (BACKEND / "Dockerfile").read_text()
    assert "pip uninstall -y opencv-python onnxruntime" in dockerfile
    assert "pip install --no-cache-dir --no-deps -c constraints.txt opencv-python-headless onnxruntime-gpu" in dockerfile
    assert "onnxruntime-gpu" not in (BACKEND / "requirements.txt").read_text()
    for package in ("build-essential", "libgl1-mesa-glx", "python3-dev"):
        assert package not in dockerfile


def test_cuda_libraries_come_from_torch_wheels():
    dockerfile = (BACKEND / "Dockerfile").read_text()
    base = next(line for line in dockerfile.splitlines() if line.startswith("FROM "))
    assert "cudnn" not in base and "runtime" not in base, base
    assert "/etc/ld.so.conf.d/nvidia-pip.conf" in dockerfile


def _run_tag_deployed_image(tmp_path, previous, current, fail_tags=False):
    """Run tag_deployed_image against a stub gcloud; returns (exit code, the `tags add` calls)."""
    import subprocess

    calls = tmp_path / "calls"
    script = f'''
source "{DEPLOY_IMAGE}"
IMAGE_REF="${{IMAGE_REPO}}:abc123"
gcloud() {{
    if [ "$1 $2 $3 $4" = "artifacts docker images describe" ]; then
        case "$5" in
            *:deployed) printf '%s' "{previous}" ;;
            *) printf '%s' "{current}" ;;
        esac
        return 0
    fi
    echo "$*" >> "{calls}"
    {"return 1" if fail_tags else "return 0"}
}}
tag_deployed_image
'''
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    lines = calls.read_text().splitlines() if calls.exists() else []
    return result.returncode, [line for line in lines if line.startswith("artifacts docker tags add")]


def test_tagging_moves_deployed_and_keeps_the_previous_image_as_rollback_target(tmp_path):
    code, adds = _run_tag_deployed_image(tmp_path, previous="sha256:old", current="sha256:new")
    assert code == 0
    assert len(adds) == 2
    assert "@sha256:old" in adds[0] and adds[0].split()[5].endswith(":deployed-prev")
    assert adds[1].split()[4].endswith(":abc123") and adds[1].split()[5].endswith(":deployed")


def test_redeploying_the_same_image_leaves_deployed_prev_alone(tmp_path):
    code, adds = _run_tag_deployed_image(tmp_path, previous="sha256:same", current="sha256:same")
    assert code == 0
    assert len(adds) == 1 and adds[0].split()[5].endswith(":deployed")


def test_first_deploy_without_a_deployed_tag_only_sets_deployed(tmp_path):
    code, adds = _run_tag_deployed_image(tmp_path, previous="", current="sha256:new")
    assert code == 0
    assert len(adds) == 1 and adds[0].split()[5].endswith(":deployed")


def test_failing_tag_commands_still_exit_zero(tmp_path):
    code, adds = _run_tag_deployed_image(tmp_path, previous="sha256:old", current="sha256:new", fail_tags=True)
    assert code == 0
    assert len(adds) == 2
