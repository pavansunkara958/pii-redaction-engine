from __future__ import annotations

import bisect
from dataclasses import dataclass, field

# Resolution priority. Higher wins an overlap.
#
# The ordering is not arbitrary. A 16-digit Luhn-valid string is far more
# likely a card than a phone number, so CREDIT_CARD outranks PHONE. A 12-digit
# Aadhaar and an international phone number are genuinely ambiguous, which is
# why the phone detector requires a leading '+' or a separator pattern that
# Aadhaar does not have.
PRIORITY = {
    "EMAIL": 100,
    "CREDIT_CARD": 90,
    "AADHAAR": 85,
    "SSN": 84,
    "PAN": 83,
    "ID": 80,          # passport / generic government id
    "IP_ADDRESS": 70,
    "PHONE": 60,
    "PROFANITY": 10,
}

# Confidence tiers.
CERTAIN = 1.0      # checksum passed, or an unambiguous syntactic form
LIKELY = 0.7       # shape is right, validation inconclusive, context supports
WEAK = 0.4         # shape only


@dataclass
class Span:
    start: int
    end: int
    category: str
    text: str
    confidence: float = LIKELY
    note: str = ""
    replacement: str | None = None   # None => derive from category

    @property
    def length(self) -> int:
        return self.end - self.start

    @property
    def priority(self) -> int:
        return PRIORITY.get(self.category, 0)

    def overlaps(self, other: "Span") -> bool:
        return self.start < other.end and other.start < self.end


@dataclass
class Result:
    original: str
    redacted: str
    spans: list[Span] = field(default_factory=list)
    elapsed_ms: float = 0.0

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for span in self.spans:
            out[span.category] = out.get(span.category, 0) + 1
        return out


def resolve(spans: list[Span]) -> list[Span]:
    """Drop overlapping spans, keeping the strongest claim.

    Order of tie-breaks:
      1. higher priority category
      2. longer span   — 'rahul.s@acme.com' beats the 'acme.com' inside it
      3. higher confidence
      4. earlier start — stable output, so the test suite is deterministic
    """
    ordered = sorted(
        spans,
        key=lambda s: (-s.priority, -s.length, -s.confidence, s.start),
    )
    kept: list[Span] = []
    for span in ordered:
        if not any(span.overlaps(k) for k in kept):
            kept.append(span)
    kept.sort(key=lambda s: s.start)
    return kept


def apply(text: str, spans: list[Span]) -> str:
    """Rewrite the text.

    Applied right-to-left so that every span's offsets stay valid: replacing
    left-to-right shifts everything after the first substitution, and the
    resulting off-by-N bug is silent — it produces plausible-looking output
    with the mask in the wrong place.
    """
    out = text
    for span in sorted(spans, key=lambda s: s.start, reverse=True):
        replacement = span.replacement
        if replacement is None:
            replacement = f"[{span.category}]"
        out = out[:span.start] + replacement + out[span.end:]
    return out


def protected_ranges(spans: list[Span]) -> list[tuple[int, int]]:
    """Regions already claimed by a structured detector.

    The profanity pass skips these. Without it, the local part of an email
    address or the body of a URL becomes a hunting ground for false
    positives — `scunthorpe@example.com` being the obvious case, but also any
    address that happens to contain a lexicon word.
    """
    return sorted((s.start, s.end) for s in spans)


def in_protected(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    """Overlap test against already-claimed regions.

    Binary search rather than a linear scan: this is called once per token,
    so a linear version makes the profanity pass O(tokens x spans). On a page
    with many identifiers that term starts to dominate.

    `ranges` must be sorted by start — protected_ranges() guarantees it.
    """
    if not ranges:
        return False
    i = bisect.bisect_right(ranges, (start, float("inf")))
    # the only candidates are the range starting at or before `start`
    # and the one immediately after it
    for j in (i - 1, i):
        if 0 <= j < len(ranges):
            r_start, r_end = ranges[j]
            if start < r_end and r_start < end:
                return True
    return False