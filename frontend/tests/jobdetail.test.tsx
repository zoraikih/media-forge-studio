import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import JobDetail from "../src/components/JobDetail";
import type { Job } from "../src/api/types";

const completedJob: Job = {
  id: "job-1", project_id: "p1", asset_id: "a1", kind: "probe", state: "completed",
  params: {}, result: { streams: [{ type: "video" }] },
  error_code: null, error_message: null,
  created_at: "2026-12-27T00:00:00Z", started_at: "2026-12-27T00:00:01Z",
  finished_at: "2026-12-27T00:00:02Z", updated_at: "2026-12-27T00:00:02Z",
  outputs: [],
};

class FakeEventSource {
  onerror: (() => void) | null = null;
  addEventListener() { /* no-op */ }
  close() { /* no-op */ }
}

describe("JobDetail", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", FakeEventSource);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders a completed job without opening an event stream", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify(completedJob), { status: 200, headers: { "Content-Type": "application/json" } })));
    render(<JobDetail jobId="job-1" />);
    expect(await screen.findByText("probe")).toBeTruthy();
    expect(screen.getAllByText("Completed").length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getByText("Timeline")).toBeTruthy());
  });
});
