from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from engine.normalize import candidates, fold, mask_middle
from engine.spans import CERTAIN, LIKELY, Span, in_protected

DATA = Path(__file__).resolve().parent.parent / "data"

TIERS = ("mild", "strong", "slur")
DEFAULT_TIERS = frozenset({"strong", "slur"})

# A token is a run of letters, digits and leet/filler characters. Whitespace
# and sentence punctuation are NOT included, so "fuck.They" splits correctly
# while "sh!t" and "f*ck" stay whole.
TOKEN_RE = re.compile(r"[A-Za-z0-9@$!*|+¡€£'’_\-]+")

MAX_GLUE_TOKENS = 12        # 'f u c k' is 4; cap bounds the worst case
MAX_GLUE_PIECE = 2          # only glue tokens of 1-2 characters


def _load_lexicon() -> dict[str, str]:
    lexicon: dict[str, str] = {}
    for line in (DATA / "profanity.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t") if "\t" in line else line.split()
        word = parts[0].strip().lower()
        tier = parts[1].strip().lower() if len(parts) > 1 else "strong"
        if tier not in TIERS:
            tier = "strong"
        lexicon[word] = tier
    return lexicon


def _load_allowlist() -> frozenset[str]:
    words = set()
    for line in (DATA / "allowlist.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip().lower()
        if line and not line.startswith("#"):
            words.add(line)
    return frozenset(words)


LEXICON = _load_lexicon()
ALLOWLIST = _load_allowlist()


def _trim(start: int, end: int, token: str) -> tuple[int, int, str]:
    """Strip leading/trailing non-alphanumerics, adjusting the span.

    The same character means different things depending on where it sits.
    Inside a word, '!' is leetspeak for 'i' — `sh!t`. At the end of a word it
    is sentence punctuation — `bullshit!`, which folds to `bullshiti` and
    matches nothing.

    So each token is tested twice: as written, and edge-trimmed. The trimmed
    form carries the narrower span, so `bullshit!` masks to `b******t!` and
    the exclamation mark survives, while `$hit` still matches on the full
    token because its leading `$` is genuinely a letter substitute.
    """
    left, right = 0, len(token)
    while left < right and not token[left].isalnum():
        left += 1
    while right > left and not token[right - 1].isalnum():
        right -= 1
    return start + left, start + right, token[left:right]


@lru_cache(maxsize=65536)
def lookup(token: str) -> tuple[str, str] | None:
    """Resolve one token to (matched_word, tier), or None.

    Cached, and the cache is the second half of the performance story.
    Natural language is Zipfian: in a 500-word page, "the", "and", "to" and
    friends recur dozens of times, and each repeat previously paid the full
    fold + candidate-generation cost again. The lexicon is immutable at
    runtime, so the mapping token -> match is a pure function and safe to
    memoise.

    Tier filtering happens at the CALL SITE, not here, so one cache serves
    every tier configuration rather than being invalidated by a CLI flag.
    """
    if token.lower() in ALLOWLIST:
        return None
    cands = candidates(token)
    if not cands:
        return None
    plain = "".join(c for c in fold(token) if c.isalnum())
    if plain in ALLOWLIST:
        return None
    # Sorted so that a token matching two lexicon entries always resolves
    # the same way — set iteration order is not guaranteed across runs, and
    # a non-deterministic redaction is impossible to write a test for.
    for cand in sorted(cands):
        tier = LEXICON.get(cand)
        if tier is not None:
            return cand, tier
    return None


def detect_profanity(text: str, tiers: frozenset[str] = DEFAULT_TIERS,
                     protected: list[tuple[int, int]] | None = None) -> list[Span]:
    protected = protected or []
    tokens = [(m.start(), m.end(), m.group(0)) for m in TOKEN_RE.finditer(text)]
    spans: list[Span] = []
    consumed: set[int] = set()

    # ---- pass 1: token level 
    for index, (start, end, token) in enumerate(tokens):
        if in_protected(start, end, protected):
            continue

        # Try the token as written first, then edge-trimmed. Whichever
        # matches supplies the span, so the mask covers exactly the word.
        hit = None
        for cand_start, cand_end, cand_token in (
                (start, end, token), _trim(start, end, token)):
            if not cand_token:
                continue
            found = lookup(cand_token)
            if found is not None and found[1] in tiers:
                hit = (cand_start, cand_end, cand_token, found)
                break

        if hit is None:
            continue
        m_start, m_end, m_token, (word, tier) = hit
        # Confidence is informational here — profanity is always masked when
        # it matches an active tier. It is recorded so the evaluation harness
        # can report which matches came from an exact hit versus an
        # obfuscation expansion.
        exact = "".join(c for c in fold(m_token) if c.isalnum()) == word
        spans.append(Span(m_start, m_end, "PROFANITY", m_token,
                          CERTAIN if exact else LIKELY,
                          f"{tier}: {word}" + ("" if exact else " (obfuscated)"),
                          replacement=mask_middle(m_token)))
        consumed.add(index)

    # ---- pass 2: glue 
    # Look for runs of short tokens: 'f u c k', 'f.u.c.k', 's-h-i-t'.
    i = 0
    while i < len(tokens):
        if i in consumed:
            i += 1
            continue
        run_end = i
        while (run_end < len(tokens)
               and run_end - i < MAX_GLUE_TOKENS
               and run_end not in consumed
               and len(tokens[run_end][2]) <= MAX_GLUE_PIECE):
            # only glue across a SHORT gap, i.e. one separator or space
            if run_end > i and tokens[run_end][0] - tokens[run_end - 1][1] > 1:
                break
            run_end += 1
        if run_end - i >= 3:
            # Try every sub-window inside the run, longest first.
            #
            # Testing only the maximal run is not enough: in "that is f u c k
            # ing bad" the run is [is][f][u][c][k], which joins to "isfuck"
            # and matches nothing. The word is in there, just not at the
            # start of the run. Windows are capped at MAX_GLUE_TOKENS so this
            # stays bounded — at most ~66 hash lookups per run.
            matched = False
            for width in range(run_end - i, 2, -1):
                for begin in range(i, run_end - width + 1):
                    stop = begin + width
                    start, end = tokens[begin][0], tokens[stop - 1][1]
                    if in_protected(start, end, protected):
                        continue
                    joined = "".join(t[2] for t in tokens[begin:stop])
                    found = lookup(joined)
                    if found is None or found[1] not in tiers:
                        continue
                    word, tier = found
                    original = text[start:end]
                    spans.append(Span(start, end, "PROFANITY", original,
                                      LIKELY, f"{tier}: {word} (spaced)",
                                      replacement=mask_middle(original)))
                    for k in range(begin, stop):
                        consumed.add(k)
                    matched = True
                    break
                if matched:
                    break
            i = run_end
        else:
            i += 1

    return spans