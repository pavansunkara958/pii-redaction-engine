#!/usr/bin/env python3
"""Check the project against every requirement in the brief.

    python3 tools_submission_check.py

This is not a test suite — the test suites are tests/. This walks the brief
line by line and asks, for each stated requirement, whether there is evidence
the project meets it. Run it immediately before submitting.

Where a requirement cannot be checked mechanically (the quality of your
research write-up, for instance) it is reported as MANUAL with the question
you should ask yourself.
"""
from __future__ import annotations

import io
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

PASS, FAIL, MANUAL = [], [], []
W = 74


def ok(req: str, detail: str = "") -> None:
    PASS.append(req)
    print(f"  \033[32mPASS\033[0m  {req}" + (f"\n        {detail}" if detail else ""))


def bad(req: str, detail: str = "") -> None:
    FAIL.append(req)
    print(f"  \033[31mFAIL\033[0m  {req}" + (f"\n        {detail}" if detail else ""))


def manual(req: str, question: str) -> None:
    MANUAL.append(req)
    print(f"  \033[33mCHECK\033[0m {req}\n        {question}")


def head(title: str) -> None:
    print(f"\n\033[1m{title}\033[0m\n" + "-" * W)


def run(*args) -> tuple[int, str]:
    p = subprocess.run([sys.executable, *args], cwd=ROOT,
                       capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr)


print("=" * W)
print("SUBMISSION CHECK — Automated Content Redaction & PII Masking Engine")
print("=" * W)

# ---------------------------------------------------------------------------
head("2 · Core technical constraints")

# -- no LLM at runtime
LLM_HINTS = re.compile(
    r"\b(openai|anthropic|transformers|torch|tensorflow|llama_cpp|ollama|"
    r"sentence_transformers|cohere|google\.generativeai|litellm|langchain)\b", re.I)
offenders = []
for py in sorted(ROOT.rglob("*.py")):
    if "__pycache__" in str(py) or py.name.startswith("tools_"):
        continue
    for n, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
        if re.match(r"\s*(import|from)\s", line) and LLM_HINTS.search(line):
            offenders.append(f"{py.relative_to(ROOT)}:{n}: {line.strip()}")
if offenders:
    bad("No LLM used for inference at runtime", "\n        ".join(offenders))
else:
    ok("No LLM used for inference at runtime", "no model library imported anywhere")

# -- third-party dependencies
STDLIB_OK = {
    "__future__", "argparse", "bisect", "collections", "contextlib", "dataclasses",
    "datetime", "functools", "hashlib", "http", "io", "itertools", "json", "math",
    "pathlib", "platform", "random", "re", "socket", "socketserver", "statistics",
    "string", "subprocess", "sys", "time", "typing", "unicodedata", "uuid", "os",
    "engine", "tests", "cProfile", "pstats", "textwrap",
}
third_party = set()
for py in sorted(ROOT.rglob("*.py")):
    if "__pycache__" in str(py):
        continue
    for line in py.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(?:from|import)\s+([A-Za-z_][\w.]*)", line)
        if m:
            root_mod = m.group(1).split(".")[0]
            if root_mod not in STDLIB_OK:
                third_party.add(root_mod)
if third_party:
    bad("Standard library only", f"third-party imports: {', '.join(sorted(third_party))}")
else:
    ok("Standard library only", "nothing to pip install")

# -- offline: block sockets and redact
real_socket = socket.socket
try:
    class Blocked(socket.socket):
        def __init__(self, *a, **k):
            raise OSError("network access attempted")
    socket.socket = Blocked
    from engine.pipeline import redact
    probe = redact("PAN: ABCPE1234F mail a@b.com call +1-555-867-5309 what a fuck up")
    ok("100% offline execution",
       "full pipeline ran with sockets disabled -> " + probe.redacted[:46] + "...")
except OSError as exc:
    bad("100% offline execution", f"the engine tried to open a socket: {exc}")
finally:
    socket.socket = real_socket

from engine.pipeline import redact  # noqa: E402  (re-import, sockets restored)

# ---------------------------------------------------------------------------
head("3 · Input specifications")

short = redact("Call me on +1-555-867-5309.\nThat is bullshit.")
ok("2-line input handled", repr(short.redacted[:60]))

page = (("The support team reviewed the billing portal and escalated the ticket "
         "to the platform group for further investigation before closing. ") * 24
        + "Contact rahul.s@acmecorp.com or +1-555-867-5309. What utter bullshit!")
words = len(page.split())
full = redact(page)
if words >= 450:
    ok(f"One-page input handled ({words} words)", f"{full.elapsed_ms:.2f} ms")
else:
    bad(f"One-page probe too short ({words} words)")

mixed = redact("PAN ABCPE1234F, mail a@b.com, call +1-555-867-5309, sh!t.")
cats = set(mixed.counts())
if {"PAN", "EMAIL", "PHONE", "PROFANITY"} <= cats:
    ok("Mixed identifiers in one sentence", ", ".join(sorted(cats)))
else:
    bad("Mixed identifiers in one sentence", f"only found {sorted(cats)}")

# ---------------------------------------------------------------------------
head("4 · Target detection categories and redaction rules")

# A — profanity, partial masking
A_CASES = {"fuck": "f**k", "bullshit": "b******t", "sh!t": "s**t"}
A_bad = {k: redact(k).redacted for k, v in A_CASES.items() if redact(k).redacted != v}
if A_bad:
    bad("A · profanity partial masking (brief's 3 examples)", str(A_bad))
else:
    ok("A · profanity partial masking", "fuck->f**k  bullshit->b******t  sh!t->s**t")

OBFUSCATED = ["f*ck", "fuuuck", "a$$hole", "sh1t", "f.u.c.k", "b!tch", "F U C K"]
missed = [t for t in OBFUSCATED if "*" not in redact(t).redacted]
if missed:
    bad("A · obfuscated variations caught", f"missed: {missed}")
else:
    ok("A · obfuscated variations caught", " ".join(OBFUSCATED))

BENIGN = ["a class of bass players", "the assassin in the cockpit",
          "Scunthorpe analysis", "the therapist assumed", "shiitake mushrooms",
          "assess the assets", "Cockburn from Essex", "pass the compass"]
fp = [t for t in BENIGN if redact(t).redacted != t]
if fp:
    bad("A · benign words NOT falsely masked", f"false positives: {fp}")
else:
    ok("A · benign words NOT falsely masked", f"{len(BENIGN)} Scunthorpe-class inputs clean")

# B — government / tax / financial, with validation
B = {"PAN ABCPE1234F": "[PAN]",
     "Aadhaar 2234 5678 9002": "[AADHAAR]",
     "SSN 123-45-6789": "[SSN]",
     "card 4111 1111 1111 1111": "[CREDIT_CARD]",
     "passport J8369854": "[ID]"}
B_bad = {k: redact(k).redacted for k, v in B.items() if v not in redact(k).redacted}
if B_bad:
    bad("B · government/financial IDs -> correct uppercase tag", str(B_bad))
else:
    ok("B · government/financial IDs -> correct uppercase tag",
       "[PAN] [AADHAAR] [SSN] [CREDIT_CARD] [ID]")

RANDOM_NUMBERS = ["order reference 1234 5678 9012 shipped",
                  "invoice 1234567812345678 paid",
                  "SSN 000-12-3456 is not issued",
                  "ref J8369854 was dispatched",
                  "product code ABCDE1234F in the catalogue"]
leaks = [t for t in RANDOM_NUMBERS if redact(t).redacted != t]
if leaks:
    bad("B · validated, so random numbers are NOT redacted", f"over-redacted: {leaks}")
else:
    ok("B · validated, so random numbers are NOT redacted",
       f"{len(RANDOM_NUMBERS)} look-alike inputs left alone")

# C — contact identifiers
C = {"mail rahul.s@acmecorp.com": "[EMAIL]",
     "call +1 (555) 234-5678": "[PHONE]",
     "server 192.168.1.14": "[IP_ADDRESS]"}
C_bad = {k: redact(k).redacted for k, v in C.items() if v not in redact(k).redacted}
if C_bad:
    bad("C · contact identifiers -> whole span replaced", str(C_bad))
else:
    ok("C · contact identifiers -> whole span replaced", "[EMAIL] [PHONE] [IP_ADDRESS]")

# ---------------------------------------------------------------------------
head("5 · The brief's sample input and expected output")

SRC = ("On Tuesday, a user (PAN: ABCDE1234F, Aadhaar: 4567 8901 2345) emailed support "
       "from rahul.s@acmecorp.com or called +1-555-867-5309 regarding a massive fuck up "
       "in the billing portal. They also pasted a US SSN 987-65-4321 by mistake. "
       "What utter bullshit!")
WANT = ("On Tuesday, a user (PAN: [PAN], Aadhaar: [AADHAAR]) emailed support from [EMAIL] "
        "or called [PHONE] regarding a massive f**k up in the billing portal. They also "
        "pasted a US SSN [SSN] by mistake. What utter b******t!")
got = redact(SRC)
if got.redacted == WANT:
    ok("Exact character-for-character match with the brief", f"{got.elapsed_ms:.2f} ms")
else:
    bad("Exact match with the brief")
    for i, (a, b) in enumerate(zip(got.redacted, WANT)):
        if a != b:
            print(f"        first difference at char {i}:")
            print(f"        got  ...{got.redacted[max(0,i-30):i+30]!r}")
            print(f"        want ...{WANT[max(0,i-30):i+30]!r}")
            break
    else:
        print(f"        length differs: got {len(got.redacted)}, want {len(WANT)}")

# ---------------------------------------------------------------------------
head("2 · Latency budget (< 1 second for ~500 words)")

timings = []
for _ in range(200):
    t0 = time.perf_counter()
    redact(page)
    timings.append((time.perf_counter() - t0) * 1000)
timings.sort()
p50, p99, worst = timings[len(timings)//2], timings[int(len(timings)*0.99)-1], timings[-1]
if worst < 1000:
    ok(f"Under 1 s for a {words}-word page",
       f"p50 {p50:.2f} ms · p99 {p99:.2f} ms · worst {worst:.2f} ms "
       f"({1000/worst:.0f}x headroom)")
else:
    bad(f"Over budget on a {words}-word page", f"worst {worst:.1f} ms")

# ---------------------------------------------------------------------------
head("6 · Deliverables")

for path, label in [("redact.py", "CLI entry point"),
                    ("ui/index.html", "offline UI"),
                    ("README.md", "README"),
                    ("docs/METHODOLOGY.md", "methodology document"),
                    ("docs/BENCHMARKS.md", "benchmark results"),
                    ("tests/self_test.py", "component tests"),
                    ("tests/golden.jsonl", "golden dataset"),
                    ("tests/evaluate.py", "accuracy harness"),
                    ("tests/benchmark.py", "latency harness"),
                    ("data/profanity.txt", "lexicon"),
                    ("data/allowlist.txt", "allowlist")]:
    p = ROOT / path
    if p.exists() and p.stat().st_size > 50:
        ok(f"{label} present", f"{path} ({p.stat().st_size:,} bytes)")
    elif p.exists():
        bad(f"{label} is empty or near-empty", f"{path} ({p.stat().st_size} bytes)")
    else:
        bad(f"{label} missing", path)

# documentation must cover the four things the brief names
meth = ROOT / "docs" / "METHODOLOGY.md"
if meth.exists():
    text = meth.read_text(encoding="utf-8").lower()
    for topic, needle in [("independent research", "research"),
                          ("chosen methodology", "methodolog"),
                          ("false-positive prevention", "false-positive"),
                          ("latency benchmarks", "benchmark")]:
        if needle in text:
            ok(f"Documentation covers: {topic}")
        else:
            bad(f"Documentation does not mention: {topic}")

# ---------------------------------------------------------------------------
head("Test suites")

for script, expect in [("tests/self_test.py", "0 failed"),
                       ("tests/evaluate.py", "PASS:"),
                       ("tests/benchmark.py", "ALL WITHIN BUDGET")]:
    if not (ROOT / script).exists():
        bad(f"{script} missing")
        continue
    rc, out = run(script)
    summary = next((l for l in reversed(out.splitlines()) if l.strip()), "")
    if rc == 0 and expect in out:
        ok(f"{script}", summary.strip())
    else:
        bad(f"{script} (exit {rc})", summary.strip())

# ---------------------------------------------------------------------------
head("Repository hygiene")

gi = ROOT / ".gitignore"
if gi.exists() and "__pycache__" in gi.read_text():
    ok(".gitignore excludes __pycache__")
else:
    bad(".gitignore missing or does not exclude __pycache__")

if (ROOT / ".git").exists():
    rc, out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                             capture_output=True, text=True).returncode, \
              subprocess.run(["git", "ls-files"], cwd=ROOT,
                             capture_output=True, text=True).stdout
    tracked = out.splitlines()
    junk = [f for f in tracked if "__pycache__" in f or f.endswith(".pyc")
            or ".DS_Store" in f]
    if junk:
        bad("No build artefacts committed", f"{len(junk)} tracked: {junk[:4]}")
    else:
        ok("No build artefacts committed", f"{len(tracked)} files tracked")
else:
    manual("Git repository", "not initialised yet — run git init before submitting")

# README links
readme = ROOT / "README.md"
if readme.exists():
    broken = [l for l in re.findall(r"\]\((?!https?:)([^)#]+)\)", readme.read_text())
              if not (ROOT / l).exists()]
    if broken:
        bad("README relative links resolve", f"broken: {broken}")
    else:
        ok("README relative links resolve")

# ---------------------------------------------------------------------------
head("Needs your eyes — cannot be checked mechanically")

manual("README numbers match docs/BENCHMARKS.md",
       "Does the README quote YOUR latency, or the figures you were given?")
manual("Benchmark History table",
       "Those before/after figures — did you measure them on this machine?")
manual("Repository is PUBLIC",
       "Open the GitHub URL in a private window. A private repo scores zero.")
manual("Clean clone runs",
       "git clone to /tmp and run the tests — catches uncommitted files.")

# ---------------------------------------------------------------------------
print("\n" + "=" * W)
print(f"  {len(PASS)} passed   {len(FAIL)} failed   {len(MANUAL)} need your eyes")
if FAIL:
    print("\n  must fix before submitting:")
    for f in FAIL:
        print(f"    - {f}")
else:
    print("\n  Every mechanical check against the brief passes.")
    print("  Work through the four manual items above, then submit.")
print("=" * W + "\n")

sys.exit(1 if FAIL else 0)
