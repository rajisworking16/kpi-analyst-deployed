// Typed calls to the FastAPI backend (app/api/routes.py).
// Identity is the X-User / X-Role headers (a stand-in for real auth; see README).

export type Role = "analyst" | "reviewer" | "stakeholder";

export interface Identity {
  user: string;
  role: Role;
}

export interface QueryRecord {
  query_id: string;
  tool: string;
  args: Record<string, unknown>;
  sql: string[];
  result: Record<string, unknown>;
}

export interface CheckedNumber {
  text: string;
  supported: boolean;
  cited: string[];
}

export interface CitationReport {
  passed: boolean;
  total_numbers: number;
  unsupported_numbers: number;
  invalid_citations: string[];
  numbers: CheckedNumber[];
}

export interface AnswerPayload {
  question: string;
  month: string;
  draft: string;
  citation: CitationReport;
  refusal: { category: string; reason: string } | null;
  records: QueryRecord[];
  // Sentences removed by post-generation verification (unverified number or bad
  // citation). Older answers stored before verification existed don't have it.
  removed_sentences?: string[];
}

export interface PendingAnswer {
  id: number;
  question: string;
  asked_by: string;
  status: "pending" | "approved" | "rejected";
  citation_passed: boolean;
  created_at: string;
  payload: AnswerPayload;
}

export interface ApprovedAnswer {
  id: number;
  question: string;
  answer: string;
  month: string;
  approved_by: string;
  approved_at: string;
  sources: QueryRecord[];
}

// A question as its asker sees it (GET /api/my/questions, and /api/ask for a
// stakeholder). `answer` and `sources` are filled only once a reviewer approved it;
// a refusal's fixed text (no numbers, no data) is shown at once.
export interface MyQuestion {
  id: number;
  question: string;
  status: "pending" | "approved" | "rejected";
  refused: boolean;
  asked_at: string;
  answer: string | null;
  sources: QueryRecord[];
  approved_by?: string | null;
  approved_at?: string | null;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(who: Identity, path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-User": who.user,
      "X-Role": who.role,
      ...(init.headers ?? {}),
    },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof body.detail === "string" ? body.detail : res.statusText;
    throw new ApiError(res.status, detail);
  }
  return body as T;
}

export const api = {
  ask: (who: Identity, question: string, month?: string) =>
    call<{ id: number; status: string; answer: AnswerPayload }>(who, "/ask", {
      method: "POST",
      body: JSON.stringify({ question, month: month || null }),
    }),
  askAsStakeholder: (who: Identity, question: string, month?: string) =>
    call<MyQuestion>(who, "/ask", {
      method: "POST",
      body: JSON.stringify({ question, month: month || null }),
    }),
  myQuestions: (who: Identity) => call<MyQuestion[]>(who, "/my/questions"),
  reviewQueue: (who: Identity) => call<PendingAnswer[]>(who, "/review/queue"),
  approve: (who: Identity, id: number, note: string) =>
    call<PendingAnswer>(who, `/review/answers/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  reject: (who: Identity, id: number, note: string) =>
    call<PendingAnswer>(who, `/review/answers/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  approved: (who: Identity) => call<ApprovedAnswer[]>(who, "/answers/approved"),
};
