#!/usr/bin/env python3
"""Accuracy evaluation against the golden set.

    python tests/evaluate.py
    python tests/evaluate.py --ablate     show which component each test needs

Two numbers are reported and they answer different questions:

  EXACT OUTPUT MATCH   did the engine produce the right string, character for
                       character? This is the one that matters to a user.

  PER-CATEGORY P/R     when it was wrong, was it over- or under-redacting?
                       A single accuracy figure cannot tell those apart, and
                       they have opposite fixes.

RECALL IS WEIGHTED ABOVE PRECISION, on purpose:

    a missed identifier  -> personal data leaks            (severe)
    a false redaction    -> a word becomes [TAG]           (cosmetic)

That is the correct asymmetry for a redaction tool. It is the opposite of a
matching or search tool, where a false positive is the expensive error. The
negative cases in the golden set exist to stop that preference sliding into
"redact everything".
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.pipeline import redact          # noqa: E402

GOLDEN = ROOT / "tests" / "golden.jsonl"


def load():
    return [json.loads(line) for line in
            GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(cases):
    rows, tp, fp, fn = [], Counter(), Counter(), Counter()
    for case in cases:
        result = redact(case["text"])
        exact = result.redacted == case["expected"]

        got = Counter(s.category for s in result.spans)
        want = Counter(case["categories"])
        for cat in set(got) | set(want):
            hit = min(got[cat], want[cat])
            tp[cat] += hit
            fp[cat] += max(0, got[cat] - want[cat])
            fn[cat] += max(0, want[cat] - got[cat])

        rows.append({"id": case["id"], "group": case["group"], "exact": exact,
                     "got": result.redacted, "want": case["expected"],
                     "ms": result.elapsed_ms})
    return rows, tp, fp, fn


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ablate", action="store_true")
    args = parser.parse_args()

    cases = load()
    rows, tp, fp, fn = evaluate(cases)

    print(f"\nGolden set: {len(cases)} cases\n")

    by_group: dict[str, list] = {}
    for row in rows:
        by_group.setdefault(row["group"], []).append(row)

    print("exact output match, by group")
    for group, group_rows in by_group.items():
        ok = sum(r["exact"] for r in group_rows)
        print(f"  {group:<12} {ok:>2}/{len(group_rows)}")
    exact_total = sum(r["exact"] for r in rows)
    print(f"  {'TOTAL':<12} {exact_total:>2}/{len(rows)}")

    failures = [r for r in rows if not r["exact"]]
    if failures:
        print("\nfailures")
        for row in failures:
            print(f"  {row['id']}")
            print(f"    want {row['want']!r}")
            print(f"    got  {row['got']!r}")

    print("\nper-category precision / recall")
    print(f"  {'category':<14}{'P':>7}{'R':>8}{'TP':>6}{'FP':>5}{'FN':>5}")
    cats = sorted(set(tp) | set(fp) | set(fn))
    for cat in cats:
        precision = tp[cat] / (tp[cat] + fp[cat]) if (tp[cat] + fp[cat]) else 1.0
        recall = tp[cat] / (tp[cat] + fn[cat]) if (tp[cat] + fn[cat]) else 1.0
        flag = "  <- missed detections" if fn[cat] else ""
        print(f"  {cat:<14}{precision:>6.0%}{recall:>8.0%}"
              f"{tp[cat]:>6}{fp[cat]:>5}{fn[cat]:>5}{flag}")

    total_tp, total_fp, total_fn = sum(tp.values()), sum(fp.values()), sum(fn.values())
    precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) else 1.0
    recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) else 1.0
    print(f"  {'ALL':<14}{precision:>6.0%}{recall:>8.0%}"
          f"{total_tp:>6}{total_fp:>5}{total_fn:>5}")

    negatives = by_group.get("negative", [])
    clean = sum(r["exact"] for r in negatives)
    print(f"\nfalse-positive suite: {clean}/{len(negatives)} benign inputs "
          f"returned unchanged")

    if args.ablate:
        ablate(cases)

    passed = exact_total == len(rows) and total_fn == 0
    print(f"\n{'PASS' if passed else 'FAIL'}: {exact_total}/{len(rows)} exact, "
          f"{total_fp} false positives, {total_fn} missed\n")
    return 0 if passed else 1


def ablate(cases) -> None:
    """Which component is each passing test actually relying on?

    A test that still passes with a component disabled is not testing that
    component. Here the two components with their own switches are the
    profanity pass and strict validation, so those are the two we can remove
    and re-measure.
    """
    print("\nablation — disable a component, count the cases that change")
    from engine.profanity import DEFAULT_TIERS

    variants = {
        "profanity pass off": dict(mask_profanity=False),
        "strict validation on": dict(strict=True),
        "mild tier on": dict(tiers=frozenset(set(DEFAULT_TIERS) | {"mild"})),
    }
    for label, kwargs in variants.items():
        changed = [c["id"] for c in cases
                   if redact(c["text"], **kwargs).redacted != c["expected"]]
        print(f"  {label:<24} {len(changed):>2} case(s) now differ"
              + (f"  {', '.join(changed[:8])}" if changed else "  <- component is inert!"))
    print("\n  A row reading 'component is inert' means no golden case exercises it.")


if __name__ == "__main__":
    sys.exit(main())