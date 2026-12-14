"""Secret and data scan for CI: fails if the repo holds keys, .env files or data files.

    python -m scripts.check_secrets             # tracked files
    python -m scripts.check_secrets --history   # also every committed diff (needs full clone)

Checks (hard rules 7 and 8 in CLAUDE.md):
  * no tracked file under data/, no tracked .env (only .env.example)
  * no tracked *.duckdb / *.sqlite / *.db outside tests/fixtures/
  * no text that looks like an API key or private key (Groq, OpenAI, Anthropic,
    Hugging Face, GitHub, AWS, Slack, PEM private keys), in tracked files and, with
    --history, in any line ever added in git history

Plain Python and git, no account or service needed. A key that is found must be
revoked, not just deleted: deleting it leaves it in history.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

KEY_PATTERNS = {
    "Groq key": r"gsk_[A-Za-z0-9]{20,}",
    "Anthropic key": r"sk-ant-[A-Za-z0-9_\-]{20,}",
    "OpenAI-style key": r"sk-(?:proj-)?[A-Za-z0-9]{32,}",
    "Hugging Face token": r"hf_[A-Za-z0-9]{30,}",
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{30,}",
    "AWS access key": r"AKIA[0-9A-Z]{16}",
    "Slack token": r"xox[abpr]-[A-Za-z0-9\-]{10,}",
    "private key": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
}
KEY_RE = re.compile("|".join(f"(?P<k{i}>{p})" for i, p in enumerate(KEY_PATTERNS.values())))
KEY_NAMES = list(KEY_PATTERNS)
DATA_SUFFIXES = {".duckdb", ".sqlite", ".sqlite3", ".db"}
# The scanner and its own test hold the patterns and fake examples of them, not keys.
SELF = ("scripts/check_secrets.py", "tests/test_check_secrets.py")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout


def _key_hits(text: str) -> list[str]:
    return [KEY_NAMES[int(m.lastgroup[1:])] for m in KEY_RE.finditer(text)
            if m.lastgroup]


def path_problems(paths: list[str]) -> list[str]:
    problems = []
    for p in paths:
        name = Path(p).name
        if p.startswith("data/"):
            problems.append(f"{p}: data files are never committed (data/ is gitignored)")
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            problems.append(f"{p}: secrets live in .env, which is never committed")
        if Path(p).suffix in DATA_SUFFIXES and not p.startswith("tests/fixtures/"):
            problems.append(f"{p}: database file outside tests/fixtures/")
    return problems


def tracked_key_problems(paths: list[str]) -> list[str]:
    problems = []
    for p in paths:
        if p in SELF or not (ROOT / p).is_file():
            continue
        try:
            text = (ROOT / p).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # binary files
        problems += [f"{p}: looks like a {kind}" for kind in _key_hits(text)]
    return problems


def history_key_problems() -> list[str]:
    log = _git("log", "--all", "-p", "--no-color", "--format=commit %H", "--",
               ".", *(f":(exclude){p}" for p in SELF))
    problems, commit = [], "?"
    for line in log.splitlines():
        if line.startswith("commit "):
            commit = line.split()[1][:8]
        elif line.startswith("+") and not line.startswith("+++"):
            problems += [f"commit {commit}: added a line that looks like a {kind}"
                         for kind in _key_hits(line)]
    return problems


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--history", action="store_true", help="also scan git history")
    args = ap.parse_args()
    paths = _git("ls-files").splitlines()
    problems = path_problems(paths) + tracked_key_problems(paths)
    if args.history:
        problems += history_key_problems()
    for p in problems:
        print(f"::error::{p}")
    scope = "tracked files and git history" if args.history else "tracked files"
    if problems:
        sys.exit(f"secret scan failed: {len(problems)} problem(s) in {scope}")
    print(f"secret scan passed: {len(paths)} tracked files" +
          (", full history" if args.history else ""))


if __name__ == "__main__":
    main()
