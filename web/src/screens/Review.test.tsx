// Review screen: approve and reject flows, with the API module mocked.

import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, type PendingAnswer } from "../api";
import { Review } from "./Review";

vi.mock("../api", async (importOriginal) => {
  const real = await importOriginal<typeof import("../api")>();
  return {
    ...real,
    api: { ...real.api, reviewQueue: vi.fn(), approve: vi.fn(), reject: vi.fn() },
  };
});

const reviewer = { user: "rev", role: "reviewer" as const };

function pending(id: number, passed: boolean): PendingAnswer {
  return {
    id,
    question: `Question ${id}`,
    asked_by: "ana",
    status: "pending",
    citation_passed: passed,
    created_at: "2026-12-13T00:00:00+00:00",
    payload: {
      question: `Question ${id}`,
      month: "2018-05",
      draft: passed ? "Revenue was R$ 10.50 [q:3fa9c2d1]." : "Revenue was R$ 99.",
      citation: {
        passed,
        total_numbers: 1,
        unsupported_numbers: passed ? 0 : 1,
        invalid_citations: [],
        numbers: [{ text: passed ? "10.50" : "99", supported: passed, cited: [] }],
      },
      refusal: null,
      records: [],
    },
  };
}

const mocked = vi.mocked(api);

beforeEach(() => {
  mocked.reviewQueue.mockResolvedValue([pending(1, true), pending(2, false)]);
  mocked.approve.mockResolvedValue({ ...pending(1, true), status: "approved" });
  mocked.reject.mockResolvedValue({ ...pending(2, false), status: "rejected" });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Review queue", () => {
  it("lists pending drafts with their citation status and markers", async () => {
    render(<Review who={reviewer} />);
    const first = await screen.findByRole("article", { name: "Draft 1" });
    expect(within(first).getByText(/Citation check passed/)).toBeTruthy();
    expect(within(first).getByText("q:3fa9c2d1")).toBeTruthy();
    const second = screen.getByRole("article", { name: "Draft 2" });
    expect(within(second).getByText(/unsupported 99/)).toBeTruthy();
  });

  it("approves with a note and removes the draft from the queue", async () => {
    const user = userEvent.setup();
    render(<Review who={reviewer} />);
    const card = await screen.findByRole("article", { name: "Draft 1" });
    await user.type(within(card).getByLabelText("Note for draft 1"), "checked");
    await user.click(within(card).getByRole("button", { name: "Approve" }));
    expect(mocked.approve).toHaveBeenCalledWith(reviewer, 1, "checked");
    await waitFor(() => expect(screen.queryByRole("article", { name: "Draft 1" })).toBeNull());
    expect(screen.getByRole("article", { name: "Draft 2" })).toBeTruthy();
  });

  it("disables approve when the citation check failed, but allows reject", async () => {
    const user = userEvent.setup();
    render(<Review who={reviewer} />);
    const card = await screen.findByRole("article", { name: "Draft 2" });
    const approve = within(card).getByRole("button", { name: "Approve" }) as HTMLButtonElement;
    expect(approve.disabled).toBe(true);
    await user.click(within(card).getByRole("button", { name: "Reject" }));
    expect(mocked.reject).toHaveBeenCalledWith(reviewer, 2, "");
    await waitFor(() => expect(screen.queryByRole("article", { name: "Draft 2" })).toBeNull());
  });

  it("shows the server's reason when a decision is refused and keeps the draft", async () => {
    mocked.approve.mockRejectedValue(
      new ApiError(409, "a reviewer cannot approve their own question"),
    );
    const user = userEvent.setup();
    render(<Review who={reviewer} />);
    const card = await screen.findByRole("article", { name: "Draft 1" });
    await user.click(within(card).getByRole("button", { name: "Approve" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/own question/);
    expect(screen.getByRole("article", { name: "Draft 1" })).toBeTruthy();
  });

  it("shows an empty state", async () => {
    mocked.reviewQueue.mockResolvedValue([]);
    render(<Review who={reviewer} />);
    expect(await screen.findByText("Nothing waiting for review.")).toBeTruthy();
  });

  it("shows sentences that verification removed", async () => {
    const item = pending(3, true);
    item.payload.removed_sentences = ["Orders were 12,345 [q:3fa9c2d1]."];
    mocked.reviewQueue.mockResolvedValue([item]);
    render(<Review who={reviewer} />);
    const card = await screen.findByRole("article", { name: "Draft 3" });
    expect(within(card).getByText(/Removed by verification \(1\)/)).toBeTruthy();
    expect(within(card).getByText("Orders were 12,345 [q:3fa9c2d1].")).toBeTruthy();
  });
});
