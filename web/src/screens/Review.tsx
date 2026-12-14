// Review queue (reviewer): every pending draft with its citation check.
// Approve is disabled when the check failed; the server enforces the same rule.

import { useCallback, useEffect, useState } from "react";
import { api, type Identity, type PendingAnswer } from "../api";
import { AnswerText } from "../components/AnswerText";
import { Sources } from "../components/Sources";

function CitationStatus({ item }: { item: PendingAnswer }) {
  const c = item.payload.citation;
  if (c.passed) {
    return <span className="ok">Citation check passed ({c.total_numbers} numbers)</span>;
  }
  const bad = c.numbers.filter((n) => !n.supported).map((n) => n.text);
  return (
    <span className="bad">
      Citation check failed: {bad.length ? `unsupported ${bad.join(", ")}` : ""}
      {c.invalid_citations.length ? ` invalid ${c.invalid_citations.join(", ")}` : ""}
    </span>
  );
}

// Sentences verification removed before this draft was shown: a reviewer should
// know the writer stated something the query results don't support.
function RemovedSentences({ sentences }: { sentences: string[] }) {
  if (!sentences.length) return null;
  return (
    <details className="bad" open>
      <summary>Removed by verification ({sentences.length}): not supported by the results</summary>
      <ul>
        {sentences.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ul>
    </details>
  );
}

function ReviewItem({
  item,
  onDecide,
}: {
  item: PendingAnswer;
  onDecide: (id: number, action: "approve" | "reject", note: string) => Promise<void>;
}) {
  const [note, setNote] = useState("");
  return (
    <article className="card" aria-label={`Draft ${item.id}`}>
      <h3>{item.question}</h3>
      <p className="meta">
        #{item.id} asked by {item.asked_by} · <CitationStatus item={item} />
      </p>
      <AnswerText text={item.payload.draft} />
      <RemovedSentences sentences={item.payload.removed_sentences ?? []} />
      <Sources records={item.payload.records} />
      <div className="actions">
        <input
          aria-label={`Note for draft ${item.id}`}
          placeholder="Note (optional)"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <button
          disabled={!item.citation_passed}
          title={item.citation_passed ? "" : "Failed the citation check: reject only"}
          onClick={() => onDecide(item.id, "approve", note)}
        >
          Approve
        </button>
        <button className="secondary" onClick={() => onDecide(item.id, "reject", note)}>
          Reject
        </button>
      </div>
    </article>
  );
}

export function Review({ who }: { who: Identity }) {
  const [items, setItems] = useState<PendingAnswer[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await api.reviewQueue(who));
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }, [who]);

  useEffect(() => {
    void load();
  }, [load]);

  async function decide(id: number, action: "approve" | "reject", note: string) {
    try {
      await (action === "approve" ? api.approve(who, id, note) : api.reject(who, id, note));
      setItems((prev) => (prev ?? []).filter((i) => i.id !== id));
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <section>
      <h2>Review queue</h2>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {items === null && !error && <p>Loading…</p>}
      {items?.length === 0 && <p>Nothing waiting for review.</p>}
      {items?.map((item) => <ReviewItem key={item.id} item={item} onDecide={decide} />)}
    </section>
  );
}
