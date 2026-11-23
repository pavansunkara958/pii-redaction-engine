from __future__ import annotations

import time

from engine.detectors import detect_structured
from engine.profanity import DEFAULT_TIERS, detect_profanity
from engine.spans import Result, apply, protected_ranges, resolve


def redact(text: str, *, tiers=DEFAULT_TIERS, strict: bool = False,
           mask_profanity: bool = True) -> Result:
    """Redact a block of text.

    tiers            which profanity tiers are active (mild/strong/slur)
    strict           require checksums to pass; drop context-only matches
    mask_profanity   turn the profanity pass off entirely
    """
    started = time.perf_counter()

    structured = resolve(detect_structured(text, strict=strict))

    spans = list(structured)
    if mask_profanity:
        spans += detect_profanity(text, tiers=tiers,
                                  protected=protected_ranges(structured))

    final = resolve(spans)
    redacted = apply(text, final)
    elapsed = (time.perf_counter() - started) * 1000.0

    return Result(original=text, redacted=redacted, spans=final,
                  elapsed_ms=elapsed)