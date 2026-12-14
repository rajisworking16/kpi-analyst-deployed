// Approved answers (every role, including stakeholders): only approved answers exist here.

import { useEffect, useState } from "react";
import { api, type ApprovedAnswer, type Identity } from "../api";
import { AnswerText } from "../components/AnswerText";
import { Sources } from "../components/Sources";

export function Approved({ who }: { who: Identity }) {
  const [items, setItems] = useState<ApprovedAnswer[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.approved(who).then(setItems, (err: Error) => setError(err.message));
  }, [who]);

  return (
    <section>
      <h2>Approved answers</h2>
      {error && <p className="error">{error}</p>}
      {items?.length === 0 && <p>No approved answers yet.</p>}
      {items?.map((a) => (
        <article className="card" key={a.id}>
          <h3>{a.question}</h3>
          <p className="meta">
            {a.month} · approved by {a.approved_by} on {a.approved_at}
          </p>
          <AnswerText text={a.answer} />
          <Sources records={a.sources} />
        </article>
      ))}
    </section>
  );
}
