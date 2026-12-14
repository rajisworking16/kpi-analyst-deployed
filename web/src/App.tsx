// App shell: a role switch (stand-in for login) and the screens that role may use.

import { useState } from "react";
import type { Identity, Role } from "./api";
import { Approved } from "./screens/Approved";
import { Ask } from "./screens/Ask";
import { MyQuestions } from "./screens/MyQuestions";
import { Review } from "./screens/Review";

type Screen = "ask" | "mine" | "review" | "approved";

const SCREENS: Record<Role, Screen[]> = {
  analyst: ["ask", "approved"],
  reviewer: ["review", "ask", "approved"],
  stakeholder: ["mine", "approved"],
};
const LABELS: Record<Screen, string> = {
  ask: "Ask",
  mine: "My questions",
  review: "Review queue",
  approved: "Approved answers",
};
const DEFAULT_USER: Record<Role, string> = {
  analyst: "ana",
  reviewer: "rev",
  stakeholder: "sam",
};

export function App() {
  const [role, setRole] = useState<Role>("analyst");
  const [screen, setScreen] = useState<Screen>("ask");
  const who: Identity = { user: DEFAULT_USER[role], role };
  const allowed = SCREENS[role];
  const current = allowed.includes(screen) ? screen : allowed[0];

  return (
    <main>
      <header>
        <h1>KPI analyst</h1>
        <label>
          Role{" "}
          <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
            <option value="analyst">Analyst</option>
            <option value="reviewer">Reviewer</option>
            <option value="stakeholder">Stakeholder</option>
          </select>
        </label>
      </header>
      <nav>
        {allowed.map((s) => (
          <button
            key={s}
            className={s === current ? "tab active" : "tab"}
            onClick={() => setScreen(s)}
          >
            {LABELS[s]}
          </button>
        ))}
      </nav>
      {current === "ask" && <Ask who={who} />}
      {current === "mine" && <MyQuestions who={who} />}
      {current === "review" && <Review who={who} />}
      {current === "approved" && <Approved who={who} />}
    </main>
  );
}
