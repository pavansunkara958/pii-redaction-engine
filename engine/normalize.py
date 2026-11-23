from __future__ import annotations

import unicodedata
from itertools import product

# Visual substitutions. Only mappings that are unambiguous in practice:
# `6` -> `g` is omitted because `6` is far more often a digit in context, and
# every extra mapping widens the false-positive surface.
LEET = {
    "0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t",
    "8": "b", "9": "g", "@": "a", "$": "s", "!": "i", "|": "l",
    "+": "t", "(": "c", "€": "e", "£": "l", "¡": "i",
}

# Cyrillic / Greek homoglyphs — the cheapest evasion there is, and invisible
# to a reader. Normalising these costs nothing in false positives because no
# English word legitimately contains them.
HOMOGLYPH = {
    "а": "a", "е": "e", "о": "o", "с": "c", "р": "p", "х": "x", "у": "y",
    "і": "i", "ѕ": "s", "ԁ": "d", "ο": "o", "ε": "e", "ι": "i", "κ": "k",
    "ν": "v", "ρ": "p", "τ": "t", "υ": "u", "χ": "x",
}

# Characters an author inserts to break a word up. Tested both as "delete"
# and as "this was a vowel".
FILLER = set("*._-'’`^~#%&/\\+")
VOWELS = "aeiou"

MAX_FILLERS_EXPANDED = 2    # 5^2 = 25 candidates worst case
MAX_TOKEN_LENGTH = 30       # beyond this, skip expansion entirely


# Translation table for the ASCII fast path, built once at import.
_ASCII_FOLD = str.maketrans({k: v for k, v in LEET.items() if k.isascii()})


def fold(text: str) -> str:
    """Lowercase, strip accents, map homoglyphs and leet to plain letters.

    The ASCII fast path matters more than it looks. `unicodedata.normalize`
    plus a per-character generator was ~40% of total runtime when profiled,
    and it ran on every token in the document — including "the", "and" and
    every other ordinary word that cannot possibly be a lexicon hit.

    An ASCII string has no combining marks and no homoglyphs by definition,
    so `str.translate` (a single C-level pass) gives an identical answer.
    """
    if text.isascii():
        return text.lower().translate(_ASCII_FOLD)

    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    out = []
    for ch in stripped.lower():
        ch = HOMOGLYPH.get(ch, ch)
        out.append(LEET.get(ch, ch))
    return "".join(out)


def collapse_runs(word: str) -> str:
    """fuuuck -> fuck. Collapses every run to a single character.

    Both the collapsed and uncollapsed forms are tested, because collapsing
    also damages legitimate doubles: `bullshit` -> `bulshit`, which is in no
    lexicon. Testing both costs one extra hash lookup.
    """
    if not word:
        return word
    out = [word[0]]
    for ch in word[1:]:
        if ch != out[-1]:
            out.append(ch)
    return "".join(out)


def candidates(token: str) -> set[str]:
    """Every plausible reading of one token.

    Returns a small set; the caller tests each against the lexicon. Bounded
    by MAX_FILLERS_EXPANDED so a pathological input cannot blow up the
    latency budget — see tests/benchmark.py, which includes an adversarial
    case built specifically to try.
    """
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return set()

    base = fold(token)
    out: set[str] = set()

    squeezed = "".join(c for c in base if c.isalnum())
    if squeezed:
        out.add(squeezed)
        out.add(collapse_runs(squeezed))

    filler_positions = [i for i, c in enumerate(base) if c in FILLER]
    if 1 <= len(filler_positions) <= MAX_FILLERS_EXPANDED:
        for combo in product(VOWELS, repeat=len(filler_positions)):
            chars = list(base)
            for idx, vowel in zip(filler_positions, combo):
                chars[idx] = vowel
            cand = "".join(c for c in chars if c.isalnum())
            if cand:
                out.add(cand)
                out.add(collapse_runs(cand))

    return out


def mask_middle(original: str) -> str:
    """Partial mask: keep the first and last character, asterisk the rest.

        fuck     -> f**k
        bullshit -> b******t
        sh!t     -> s**t

    Applied to the ORIGINAL span, not the normalised form, so the output
    preserves what the author actually typed. One asterisk per masked
    character, so the redaction does not change the length of the text.
    """
    if len(original) <= 2:
        return original
    return original[0] + ("*" * (len(original) - 2)) + original[-1]