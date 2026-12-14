// The stored queries an answer cites: id, tool call and the exact SQL that ran.

import type { QueryRecord } from "../api";

export function Sources({ records }: { records: QueryRecord[] }) {
  if (records.length === 0) return null;
  return (
    <details className="sources">
      <summary>Sources ({records.length} queries)</summary>
      {records.map((r) => (
        <div key={r.query_id} className="source">
          <div>
            <code className="cite">q:{r.query_id}</code> {r.tool}({JSON.stringify(r.args)})
          </div>
          <pre>{r.sql.join("\n\n")}</pre>
        </div>
      ))}
    </details>
  );
}
