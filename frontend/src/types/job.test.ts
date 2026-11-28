import { describe, expect, it } from "vitest";
import { isCancellableJobStatus, type JobStatus } from "./job";

const ALL_STATUSES: Record<JobStatus, true> = {
  pending: true,
  processing: true,
  finalizing: true,
  completed: true,
  failed: true,
  cancelled: true,
};

describe("isCancellableJobStatus", () => {
  // The backend's cancel route accepts exactly these two; see
  // backend/tests/test_media_deletion_outbox.py::test_cancel_endpoint_*.
  it("offers cancel for exactly the statuses the backend cancels", () => {
    const cancellable = (Object.keys(ALL_STATUSES) as JobStatus[]).filter(isCancellableJobStatus);

    expect(cancellable).toEqual(["pending", "processing"]);
  });
});
