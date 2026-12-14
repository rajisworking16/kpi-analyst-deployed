// Stakeholder "My questions" screen: ask, see pending/approved/refused/rejected states.

import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type MyQuestion } from "../api";
import { MyQuestions } from "./MyQuestions";

vi.mock("../api", async (importOriginal) => {
  const real = await importOriginal<typeof import("../api")>();
  return { ...real, api: { ...real.api, myQuestions: vi.fn(), askAsStakeholder: vi.fn() } };
});

const sam = { user: "sam", role: "stakeholder" as const };
const mocked = vi.mocked(api);

function q(id: number, over: Partial<MyQuestion>): MyQuestion {
  return {
    id,
    question: `Question ${id}`,
    status: "pending",
    refused: false,
    asked_at: "2026-12-14T00:00:00+00:00",
    answer: null,
    sources: [],
    ...over,
  };
}

const APPROVED = q(1, {
  status: "approved",
  answer: "Revenue in 2018-05 was R$ 10.50 [q:3fa9c2d1].",
  approved_by: "rev",
  sources: [
    {
      query_id: "3fa9c2d1",
      tool: "get_metric",
      args: { metric: "revenue" },
      sql: ["SELECT 1"],
      result: { value: 10.5 },
    },
  ],
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("My questions (stakeholder)", () => {
  it("shows an approved answer with its citation and sources", async () => {
    mocked.myQuestions.mockResolvedValue([APPROVED]);
    render(<MyQuestions who={sam} />);
    const card = await screen.findByRole("article", { name: "Question 1" });
    expect(within(card).getByText(/Approved/)).toBeTruthy();
    expect(within(card).getAllByText(/3fa9c2d1/).length).toBeGreaterThanOrEqual(2); // marker + source
    expect(within(card).getByText(/R\$ 10.50/)).toBeTruthy();
  });

  it("shows no answer text while pending or after rejection", async () => {
    mocked.myQuestions.mockResolvedValue([q(2, {}), q(3, { status: "rejected" })]);
    render(<MyQuestions who={sam} />);
    const pending = await screen.findByRole("article", { name: "Question 2" });
    expect(within(pending).getByText(/Waiting for a reviewer/)).toBeTruthy();
    const rejected = screen.getByRole("article", { name: "Question 3" });
    expect(within(rejected).getByText(/did not approve/)).toBeTruthy();
    expect(screen.queryByText(/q:/)).toBeNull();
  });

  it("asks a question and shows a refusal at once", async () => {
    mocked.myQuestions.mockResolvedValue([]);
    mocked.askAsStakeholder.mockResolvedValue(
      q(4, {
        question: "What was profit?",
        refused: true,
        answer: "I can't answer that from the approved metric catalogue.",
      }),
    );
    render(<MyQuestions who={sam} />);
    await screen.findByText(/haven't asked anything/);
    await userEvent.type(screen.getByLabelText("Question"), "What was profit?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    const card = await screen.findByRole("article", { name: "Question 4" });
    expect(within(card).getByText(/Not answerable/)).toBeTruthy();
    expect(within(card).getByText(/can't answer that/)).toBeTruthy();
    expect(mocked.askAsStakeholder).toHaveBeenCalledWith(sam, "What was profit?", "2018-05");
  });
});
