# Created by hand on 2025-12-29 and imported here; the block mirrors the live config so the
# import plans with no changes. vulnerability_scanning_config, docker_config and labels are left
# out on purpose: they are computed or API defaults, and setting them would show up as a diff.
import {
  to = google_artifact_registry_repository.images
  id = "projects/ai-subs-poc/locations/us-central1/repositories/ai-subs-repo"
}

resource "google_artifact_registry_repository" "images" {
  repository_id = var.artifact_registry_repository
  location      = var.region
  format        = "DOCKER"
  description   = "AI Subs Docker repository"

  # Storage is billed per GB and images share most layers, so extra versions are cheap; the
  # keep count is what bounds rollback reach (infra/scripts/rollback.sh).
  cleanup_policy_dry_run = false

  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      tag_state  = "ANY"
      older_than = "86400s"
    }
  }

  cleanup_policies {
    # The id must match the live policy for the import to plan clean, even if the count changes.
    id     = "keep-5-most-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = var.image_keep_count
    }
  }

  # Only guards while this block exists: to stop managing the repo, run `terraform state rm`
  # (or, on Terraform >= 1.7, a `removed` block with `destroy = false`) first, never just
  # delete this file and apply.
  lifecycle {
    prevent_destroy = true
  }
}
