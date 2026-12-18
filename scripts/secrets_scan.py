"""Fail if a tracked file contains something shaped like a credential.

Prints only ``path:line  kind`` and never the matched text, so CI logs cannot leak a value.
Usage: python scripts/secrets_scan.py [--history]
"""

from __future__ import annotations

import re
import subprocess
import sys

PATTERNS: dict[str, re.Pattern[str]] = {
    "google-api-key": re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    "google-ai-studio-key": re.compile(r"\bAQ\.[A-Za-z0-9_-]{20,}"),
    "github-token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    "openai-style-key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "private-key-block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "assigned-secret": re.compile(
        r"(?i)\b[A-Z_]*(?:API_KEY|PASSWORD|TOKEN|SECRET)\s*[=:]\s*['\"]?(?!your|<|\$|\{|changeme|placeholder|example|x{3,})[A-Za-z0-9/+_.-]{16,}"
    ),
}


def scan_text(text: str) -> list[tuple[int, str]]:
    """Return (line number, kind) for every suspicious line; never the matched value."""
    hits: list[tuple[int, str]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        for kind, pattern in PATTERNS.items():
            if pattern.search(line):
                hits.append((number, kind))
    return hits


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def scan_tracked() -> list[str]:
    findings: list[str] = []
    for name in _git("ls-files", "-z").decode().split("\0"):
        if not name or name == "uv.lock":
            continue
        try:
            raw = _git("show", f":{name}")
        except subprocess.CalledProcessError:
            continue
        if b"\0" in raw[:4096]:  # binary
            continue
        for number, kind in scan_text(raw.decode("utf-8", errors="ignore")):
            findings.append(f"{name}:{number}  {kind}")
    return findings


def scan_history() -> list[str]:
    findings: list[str] = []
    patch = _git("log", "--all", "-p", "--no-color").decode("utf-8", errors="ignore")
    for kind, pattern in PATTERNS.items():
        count = sum(1 for line in patch.splitlines() if line.startswith("+") and pattern.search(line))
        if count:
            findings.append(f"history  {kind}  ({count} added line(s))")
    return findings


def main(argv: list[str]) -> int:
    findings = scan_tracked() + (scan_history() if "--history" in argv else [])
    for finding in findings:
        print(finding)
    print(f"{len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
