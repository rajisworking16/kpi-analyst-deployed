"""The secret scan finds what it should and passes this repo."""

from __future__ import annotations

import subprocess
import sys

from scripts.check_secrets import _key_hits, path_problems


def test_path_rules():
    bad = path_problems(["data/raw/orders.csv", ".env", "app.sqlite", "x/.env.prod"])
    assert len(bad) == 4
    assert path_problems([".env.example", "tests/fixtures/f.duckdb", "app/main.py"]) == []


def test_key_patterns():
    fake = "gsk_" + "A" * 40  # built here so this file holds no key-shaped literal
    assert _key_hits(f"GROQ_API_KEY={fake}") == ["Groq key"]
    pem = "-----BEGIN RSA " + "PRIVATE KEY-----"  # split so no line matches by itself
    assert _key_hits(pem) == ["private key"]
    assert _key_hits("GROQ_API_KEY=\nsk-short task-list hf_ok") == []


def test_this_repo_passes_with_history():
    out = subprocess.run([sys.executable, "-m", "scripts.check_secrets", "--history"],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
