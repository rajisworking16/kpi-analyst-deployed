// Ask screen (analyst, reviewer): submit a question; the draft goes to the review queue.

import { useState } from "react";
import { api, type AnswerPayload, type Identity } from "../api";
import { AnswerText } from "../components/AnswerText";
import { Sources } from "../components/Sources";

export function Ask({ who }: { who: Identity }) {
  const [question, setQuestion] = useState("");
  const [month, setMonth] = useState("2018-05");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ id: number; answer: AnswerPayload } | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api.ask(who, question, month));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h2>Ask</h2>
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
      {error && <p className="error">{error}</p>}
      {result && (
        <article className="card">
          <p className="meta">
            Draft #{result.id} is pending review.{" "}
            {result.answer.citation.passed ? (
              <span className="ok">Citation check passed</span>
            ) : (
              <span className="bad">Citation check failed</span>
            )}
          </p>
          <AnswerText text={result.answer.draft} />
          <Sources records={result.answer.records} />
        </article>
      )}
    </section>
  );
}
