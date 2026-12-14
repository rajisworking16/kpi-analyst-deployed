// Stakeholder screen: ask a question, then follow it. An answer (with its citations
// and sources) appears only after a reviewer approves it; a refusal appears at once.

import { useCallback, useEffect, useState } from "react";
import { api, type Identity, type MyQuestion } from "../api";
import { AnswerText } from "../components/AnswerText";
import { Sources } from "../components/Sources";

const STATUS_TEXT: Record<MyQuestion["status"], string> = {
  pending: "Waiting for a reviewer to check the answer.",
  approved: "Approved",
  rejected: "A reviewer did not approve this answer, so it is not shown.",
};

export function MyQuestions({ who }: { who: Identity }) {
  const [question, setQuestion] = useState("");
  const [month, setMonth] = useState("2018-05");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<MyQuestion[] | null>(null);

  const refresh = useCallback(() => {
    api.myQuestions(who).then(setItems, (err: Error) => setError(err.message));
  }, [who]);

  useEffect(refresh, [refresh]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const asked = await api.askAsStakeholder(who, question, month);
      setItems((prev) => [asked, ...(prev ?? []).filter((q) => q.id !== asked.id)]);
      setQuestion("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h2>My questions</h2>
      <form onSubmit={submit} className="ask">
        <input
          aria-label="Question"
          placeholder="e.g. Why did revenue drop?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <input aria-label="Month" value={month} onChange={(e) => setMonth(e.target.value)} />
        <button disabled={busy || !question.trim()}>{busy ? "Working…" : "Ask"}</button>
      </form>
      <button className="tab" onClick={refresh}>
        Refresh
      </button>
      {error && <p className="error">{error}</p>}
      {items?.length === 0 && <p>You haven't asked anything yet.</p>}
      {items?.map((q) => (
        <article className="card" key={q.id} aria-label={`Question ${q.id}`}>
          <h3>{q.question}</h3>
          {q.refused ? (
            <p className="meta">Not answerable from the approved metric catalogue.</p>
          ) : (
            <p className="meta">
              {STATUS_TEXT[q.status]}
              {q.status === "approved" && q.approved_by && ` by ${q.approved_by}`}
            </p>
          )}
          {q.answer && <AnswerText text={q.answer} />}
          {q.sources.length > 0 && <Sources records={q.sources} />}
        </article>
      ))}
    </section>
  );
}
