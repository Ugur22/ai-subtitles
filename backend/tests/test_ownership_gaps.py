"""Known gaps in the ownership invariants, tracked as open follow-ups.

An open gap gets two tests:
- a strict xfail stating the invariant. It starts passing once the gap is fixed,
  which fails the suite until the marker is removed.
- a companion that pins today's behaviour (no crash, the answer the gap
  describes), so a broken fake or a 500 can't pass for the known gap.

No gap is open. Fixed and protected elsewhere:
- (a) the existence oracle: tests/invariants/test_access_boundaries.py.
- (b) an ownerless job's share token: tests/invariants/test_ownerless_share_token.py.

What remains here are positive controls for the share-token routes. The fakes and
fixtures come from tests/invariants/test_ownership.py, loaded under its own module name.
"""

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_gaps",
    Path(__file__).parent / "invariants" / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world


def _gap(reason):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=reason)


SHOT = f"gcs_path={inv.A_SHOT}"


# Positive controls for the existence-oracle invariant: a valid share token still gets the
# job, so its 404s can't come from a broken fake or an unmatched route. The owner's own
# reads are controlled in invariants/test_ownership.py (test_owner_control_a_reads_own_job).
ALLOWED = [
    pytest.param("/api/jobs/job-a?token=tok-share-a", "tok-user-b", id="get-share-token"),
    pytest.param("/api/jobs/job-a/video_url?token=tok-share-a", None, id="video-url-share-token"),
    pytest.param(f"/api/jobs/job-a/screenshot_url?{SHOT}&token=tok-share-a", None,
                 id="screenshot-url-share-token"),
]


@pytest.mark.parametrize("path,cookie", ALLOWED)
def test_share_token_still_gets_a_job(app, world, path, cookie):
    response = inv.call(app, "GET", path, cookie=cookie)

    assert response.status_code == 200, response.text


@pytest.mark.parametrize("job_id", ["job-a", "job-missing"])
def test_get_job_without_session_is_401_whether_or_not_the_job_exists(app, world, job_id):
    response = inv.call(app, "GET", f"/api/jobs/{job_id}?token=tok-share-a")

    assert response.status_code == 401, response.text
