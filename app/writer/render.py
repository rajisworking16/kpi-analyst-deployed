"""Turn the writer's JSON sentences into prose with [q:<id>] markers. Deterministic.

    {"sentences": [{"text": "Revenue was R$ 10.50.", "cite": ["3fa9c2d1"]}]}
    ->  "Revenue was R$ 10.50 [q:3fa9c2d1]."

Each marker goes just before the sentence's final punctuation, so the citation checker
(which reads citations per sentence) sees it with the right numbers. If the output is
not valid JSON in that shape, the raw text is used as the draft unchanged; the checker
then judges it like any other draft (uncited numbers fail).
"""

from __future__ import annotations

import json
import re

CITE_ID_RE = re.compile(r"^(?:\[?q[:_])?([0-9a-f]{8})\]?$")  # tolerate "q:id" / "[q:id]"


def _marker_ids(cite) -> list[str]:
    if not isinstance(cite, list):
        return []
    ids = []
    for c in cite:
        m = CITE_ID_RE.match(str(c).strip())
        ids.append(m.group(1) if m else str(c).strip())
    return list(dict.fromkeys(i for i in ids if i))


def render_sentence(text: str, cite) -> str:
    text = text.strip()
    ids = _marker_ids(cite)
    if not ids:
        return text
    markers = " ".join(f"[q:{i}]" for i in ids)
    m = re.search(r"[.!?]+$", text)
    if m:
        return f"{text[:m.start()].rstrip()} {markers}{m.group(0)}"
    return f"{text} {markers}."


def render_draft(raw: str) -> str:
    """Prose draft from the writer's raw output (JSON if possible, else raw text)."""
    try:
        data = json.loads(raw)
        sentences = data["sentences"]
        parts = [render_sentence(s["text"], s.get("cite", [])) for s in sentences]
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return raw.strip()
    return " ".join(p for p in parts if p)
