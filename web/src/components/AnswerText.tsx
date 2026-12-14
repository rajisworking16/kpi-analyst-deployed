// Shows an answer with its [q:<id>] citation markers turned into small labels,
// so a reader can match each number to the query it came from.

const MARKER = /\[q:([0-9a-f]{8})\]/g;

export function AnswerText({ text }: { text: string }) {
  const parts: (string | { id: string })[] = [];
  let last = 0;
  for (const m of text.matchAll(MARKER)) {
    parts.push(text.slice(last, m.index));
    parts.push({ id: m[1] });
    last = (m.index ?? 0) + m[0].length;
  }
  parts.push(text.slice(last));
  return (
    <p className="answer">
      {parts.map((p, i) =>
        typeof p === "string" ? (
          <span key={i}>{p}</span>
        ) : (
          <code key={i} className="cite" title={`query ${p.id}`}>
            q:{p.id}
          </code>
        ),
      )}
    </p>
  );
}
