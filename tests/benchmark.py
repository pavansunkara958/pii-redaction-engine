#!/usr/bin/env python3
"""Latency benchmark.

    python tests/benchmark.py

The brief sets a hard budget: under 1 second end-to-end for a one-page
document (~500 words).

Three things this measures that a single timing call would not:

  1. PERCENTILES, not a mean. A mean hides the tail, and the budget is a
     ceiling — what matters is the worst request, not the typical one.
  2. COLD START separately. Compiling the regexes and loading the lexicon
     happens once at import. Folding that into the per-document figure makes
     the first document look slow and every later one look impossibly fast.
  3. An ADVERSARIAL case built to break the engine: a page of nothing but
     obfuscated tokens, which forces maximum candidate expansion. If the
     budget holds there, it holds.
"""
from __future__ import annotations

import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORDS = ("the quick brown fox jumps over a lazy dog while support reviews the "
         "billing portal and escalates to the platform team for further "
         "investigation before closing out the ticket this afternoon").split()


def make_document(words: int, seed: int = 7) -> str:
    """A realistic page: prose with identifiers sprinkled through it."""
    rng = random.Random(seed)
    out = []
    injections = [
        "rahul.s@acmecorp.com", "+1-555-867-5309", "PAN: ABCPE1234F",
        "Aadhaar: 2234 5678 9002", "SSN 123-45-6789", "192.168.1.14",
        "card 4111 1111 1111 1111", "fuck", "bullshit", "sh!t",
    ]
    while len(" ".join(out).split()) < words:
        if rng.random() < 0.06:
            out.append(rng.choice(injections))
        else:
            out.append(rng.choice(WORDS))
        if rng.random() < 0.06:
            out[-1] += "."
    return " ".join(out)


def adversarial(words: int) -> str:
    """Worst case: every token triggers candidate expansion.

    Two wildcards per token is the maximum the engine expands (5^2 = 25
    candidates), so this is the most expensive input the design permits.
    """
    pieces = ["f*ck", "b*llsh*t", "sh!t", "a$$h0le", "fuuuuck", "f.u.c.k",
              "d*mn", "c*nt", "b!tch", "m*therf*cker"]
    return " ".join(pieces[i % len(pieces)] for i in range(words))


def time_many(text: str, runs: int, strict: bool = False) -> list[float]:
    from engine.pipeline import redact
    timings = []
    for _ in range(runs):
        t0 = time.perf_counter()
        redact(text, strict=strict)
        timings.append((time.perf_counter() - t0) * 1000.0)
    return sorted(timings)


def report(label: str, words: int, timings: list[float], budget_ms: float = 1000.0):
    p50 = statistics.median(timings)
    p95 = timings[max(0, int(len(timings) * 0.95) - 1)]
    p99 = timings[max(0, int(len(timings) * 0.99) - 1)]
    worst = timings[-1]
    headroom = budget_ms / worst if worst else float("inf")
    status = "PASS" if worst < budget_ms else "FAIL"
    print(f"  [{status}] {label:<34} {words:>5} words   "
          f"p50 {p50:7.3f}  p95 {p95:7.3f}  p99 {p99:7.3f}  max {worst:7.3f} ms"
          f"   {headroom:>7.0f}x headroom")
    return worst < budget_ms


def main() -> int:
    print("\nLatency benchmark — budget 1000 ms for ~500 words\n")

    # 1 — cold start, measured once and reported separately
    t0 = time.perf_counter()
    from engine.pipeline import redact          # noqa: F401
    from engine import profanity                # noqa: F401
    cold = (time.perf_counter() - t0) * 1000.0
    print(f"  cold start (regex compile + lexicon load): {cold:.1f} ms  — once per process\n")

    ok = True
    for words in (20, 100, 250, 500, 1000):
        text = make_document(words)
        actual = len(text.split())
        ok &= report(f"realistic prose", actual, time_many(text, 200))

    print()
    for words in (100, 500):
        text = adversarial(words)
        ok &= report("adversarial (all obfuscated)", len(text.split()),
                     time_many(text, 200))

    print()
    text = make_document(500)
    ok &= report("strict mode", len(text.split()), time_many(text, 200, strict=True))

    # Throughput, which is the number an operator actually plans capacity on.
    page = make_document(500)
    timings = time_many(page, 300)
    per_sec = 1000.0 / statistics.median(timings)
    print(f"\n  throughput: ~{per_sec:,.0f} pages/second/core "
          f"({statistics.median(timings):.3f} ms per 500-word page)")

    print(f"\n  {'ALL WITHIN BUDGET' if ok else 'BUDGET EXCEEDED'}\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())