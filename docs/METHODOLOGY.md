# Methodology

Research, design decisions, false-positive prevention, and the reasoning
behind each. Benchmarks are in [BENCHMARKS.md](BENCHMARKS.md).

---

## 1 · Research: what the options actually were

The brief forbids LLMs at runtime and requires full offline execution under
1 second. That rules out most of the modern toolbox and leaves four families.

| Approach | How it works | Verdict |
|---|---|---|
| **Regex + validators** | pattern match, then verify with checksums and structural rules | **chosen for identifiers** |
| **Dictionary / automaton** | normalise text, look words up in a set or an Aho-Corasick trie | **chosen for profanity** |
| Statistical NER (spaCy, CRF, BiLSTM) | a trained model tags entity spans | rejected — see below |
| Fuzzy / edit-distance matching | compare each token to each lexicon entry | rejected — see below |

### Why not a statistical NER model

A small spaCy NER model is offline, fast enough (~15 ms/page), and is the
obvious "proper" answer. Four reasons it is the wrong one here:

1. **Structured identifiers are not a learning problem.** A PAN is a regular
   language with a checksum-like structure. A regex plus a validator is
   *exactly correct*; a model is an approximation of something we can state
   precisely. You do not learn what a credit card number looks like — you
   look it up.
2. **It cannot explain itself.** The brief asks for false-positive
   prevention. `ssn_assessment()` returns a reason string. A model returns a
   score, and when it redacts a product code you can only retrain.
3. **Statistical models do not handle deliberate obfuscation.** `sh!t` and
   `f u c k` are out-of-distribution by construction — the attacker is
   actively trying to leave the training distribution.
4. **Dependency weight.** A model is 15–500 MB and needs a framework.
   This engine is the Python standard library and two text files.

The honest limit of this decision is in §7.

### Why not fuzzy matching

Edit distance against every lexicon entry is O(tokens × lexicon × length) and,
worse, it is *unsafe*: `duck` is one edit from `fuck`, `shot` and `shut` are
one edit from `shit`, `class` is close to several. Tuning a threshold that
catches evasions without destroying ordinary English is not possible, because
the two populations overlap.

**Obfuscation is not noise — it is a deliberate, structured transformation.**
Inverting the specific transformations (leet substitution, character
insertion, run repetition) is both more accurate and far cheaper than
treating them as random corruption.

---

## 2 · Architecture

text
├─ structured detectors ──► resolve ──► protected spans
│ regex → validator → confidence
│
└─ profanity pass (skips protected spans)
tokenise → candidates → lexicon lookup
│
resolve ──► apply right-to-left ──► output


Three ordering decisions carry weight:

**Structured detectors run first, and their spans protect those regions from
the profanity pass.** Without this, `assassin.fuck@example.com` gets a mask
applied *inside* an address that was about to be replaced wholesale, and the
output is corrupted. Test `G44` asserts it.

**Redactions are applied right-to-left.** Applying left-to-right shifts every
later offset by the length delta. The resulting bug is silent — plausible
output with the mask in the wrong place.

**Detectors are allowed to overlap, and one resolver arbitrates.** Each
detector gets to be simple and confident about its own category. The
alternative, detectors that know about each other, becomes a web of special
cases the first time a category is added.

---

## 3 · The central decision: validation sets confidence, it does not gate

The first thing I did was run the brief's own sample data through strict
validators. Two of the three identifiers fail:

| Sample from the brief | Strict result |
|---|---|
| Aadhaar `4567 8901 2345` | **fails the Verhoeff checksum** |
| PAN `ABCDE1234F` | **4th char `D` is not an issued holder type** |
| SSN `987-65-4321` | area 987 is in the reserved 900–999 block |

Had validation been a hard gate, this engine would not reproduce the output
the brief itself specifies — and it would have looked like a bug rather than
a policy.

**The resolution: validation sets a confidence level, and context can
compensate for it.** `Aadhaar: 4567 8901 2345` is redacted because the author
*labelled it as an Aadhaar number*. The label is strong evidence of intent,
and intent is what a redaction tool protects.

Underneath this is a cost asymmetry that runs opposite to most matching
problems:

a MISSED identifier → personal data leaks (severe, irreversible)
a FALSE redaction → a word becomes [TAG] (cosmetic, visible)


So where the two conflict, this engine prefers recall. That is the right
trade for redaction and the *wrong* one for, say, an invoice matcher, where a
false match moves money. The trade is a property of the consequences, not of
the technique.

`--strict` exposes the other policy for anyone who wants it:
                              default                strict

Aadhaar: 4567 8901 2345 → [AADHAAR] unchanged (checksum fails)
Aadhaar 2234 5678 9002 → [AADHAAR] [AADHAAR] (checksum passes)
SSN 987-65-4321 → [SSN] unchanged (reserved range)


---

## 4 · False-positive prevention

The brief asks specifically that benign words containing profane substrings
survive. Five mechanisms, in order of how much work they do.

### 4.1 Whole-token matching — the one that matters

Substring matching is the root cause of every classic failure: *class*,
*assassin*, *cockpit*, *Scunthorpe*, *analysis*, *therapist*, *shiitake*,
*Penistone*. This engine never matches a substring. A token matches or it
does not.

This makes those failures **impossible by construction** rather than patched
after the fact — and no allowlist can fully repair substring matching once
you start, because the list of English words containing "ass" is open-ended.

16 benign inputs are asserted unchanged in the golden set, and 19 more in the
component suite.

### 4.2 Checksums and structural rules

| Identifier | Filter | Strength |
|---|---|---|
| Credit card | Luhn + issuer range | rejects ~90% of random digit strings, then most of the rest |
| Aadhaar | Verhoeff + first digit ∈ 2–9 | **measured: 9.7% of random 12-digit strings pass** |
| SSN | area ≠ 000/666, group ≠ 00, serial ≠ 0000 | removes the structurally impossible |
| PAN | 4th char ∈ issued holder types | 14 of 26 letters are invalid, so ~54% of shape-matches drop |
| IPv4 | octets 0–255, no leading zeros | kills `999.999.999.999` |

### 4.3 Context gating for weak patterns

Some shapes are too common to act on alone:

| Pattern | Also matches | Requirement |
|---|---|---|
| letter + 7 digits | order refs, SKUs, ticket ids | cue word: *passport*, *travel document* |
| bare 9 digits | phone, part number, invoice | cue word: *SSN*, *social security* |
| 16-digit Luhn-valid, unknown issuer | coincidence | cue word: *card*, *payment* |
| `1.2.3.4` | **version numbers** | must not follow *v*, *version*, *build* |

`passport J8369854` → `[ID]`. `ref J8369854` → unchanged. Same string, and
the only difference is the evidence around it.

This is a deliberate recall sacrifice: an unlabelled passport number is
missed. It is taken because the brief penalises false positives and an
unlabelled passport number is rare in prose.

### 4.4 Bounded normalisation

Every normalisation rule is a new way for an innocent word to collapse into a
slur, so the aggressive ones are capped:

- wildcard→vowel expansion: **at most 2 wildcards** (`f*ck` yes, `f***` no)
- tokens over 30 characters: no expansion at all
- `6`→`g` is **not** mapped — `6` is overwhelmingly a digit in real text
- run collapsing is tested *alongside* the uncollapsed form, never instead of
  it, because collapsing damages legitimate doubles (`bullshit` → `bulshit`)

### 4.5 Allowlist — the safety net, not the defence

74 entries, and most of them are there so the test suite can **assert**
they're safe rather than argue it. The ones that genuinely earn their place
are proper nouns and words where normalisation could collapse into a lexicon
entry.

---

## 5 · Obfuscation handling

| Evasion | Example | Mechanism |
|---|---|---|
| Leetspeak | `sh1t`, `f4ck` | character folding table |
| Symbol substitution | `sh!t`, `a$$`, `c0ck` | same table |
| Wildcards | `f*ck`, `b*llsh*t` | vowel expansion, ≤2 wildcards |
| Repetition | `fuuuuck` | run collapsing |
| Inserted separators | `f.u.c.k`, `f-u-c-k` | separator removal |
| **Spacing** | `f u c k` | glue pass (§5.1) |
| Casing | `FUCK`, `FuCk` | lowercasing |
| Unicode homoglyphs | `fuсk` (Cyrillic с) | homoglyph table |
| Accents | `fück` | NFKD decomposition |
| Trailing punctuation | `bullshit!` | edge-trim retry (§5.2) |

### 5.1 The glue pass

Separators split tokens, so `f u c k` survives pass 1 as four tokens. The
glue pass finds runs of short adjacent tokens and tests **every sub-window**,
longest first.

Testing only the maximal run is not enough. In `that is f u c k ing bad` the
run is `[is][f][u][c][k]`, which joins to `isfuck` and matches nothing — the
word is in there, just not at the start. Windows are capped at 12 tokens, so
the cost is bounded at ~66 hash lookups per run.

The gap check (`separator must be a single character`) is what keeps this
from firing on ordinary text: `J. R. R. Tolkien` and `pick a b c or d` both
survive, asserted in the golden set.

### 5.2 One character, two meanings

`!` is leetspeak for `i` inside a word — `sh!t`. At the end of a word it is
punctuation — `bullshit!`, which folds to `bullshiti` and matches nothing.

Each token is therefore tested twice: as written, and edge-trimmed. The
trimmed form carries the narrower span, so `bullshit!` → `b******t!` keeps
the exclamation mark, while `$hit` still matches on the full token because
its leading `$` is genuinely a letter substitute.

This was a real defect, found by running the brief's own sample.

---

## 6 · Performance

Full numbers in [BENCHMARKS.md](BENCHMARKS.md). Two design properties matter:

**Lexicon size does not appear in the complexity.** Matching is hash-set
lookup on generated candidates, not a regex per entry. A 90-word lexicon and
a 9,000-word lexicon cost the same per token. A naive "one regex per
profanity" design is O(tokens × lexicon) and is the usual reason these tools
are slow.

**Profiling changed the design.** The first working version ran 28 ms per
500-word page. The profile showed `unicodedata.normalize("NFKD", …)` was ~40%
of runtime, called on every token — including `the` and `and`, which cannot
possibly match. Two changes:

- an **ASCII fast path** using `str.translate` (an ASCII string has no
  combining marks or homoglyphs by definition, so the answer is identical)
- an **LRU cache** on token lookup — natural language is Zipfian, so common
  words are resolved once per process instead of once per occurrence

Result: **28 ms → 9.4 ms**, a 3× improvement, with all 122 tests unchanged.

---

## 7 · Known limits

Stated plainly, because a methodology section listing only solved problems is
a sales document.

| Limit | Impact |
|---|---|
| **Unlabelled passport numbers are missed.** | Deliberate — context gating. §4.3 |
| **Names, addresses and dates of birth are not detected.** | These are genuine PII and genuinely need a statistical model. A rule-based engine cannot find "Rahul Sharma" without a name gazetteer, which has its own false-positive problem (every surname is also a word somewhere). **This is the strongest argument for the NER approach rejected in §1**, and the right answer for a production system is both: rules for structured data, a model for free-form entities. |
| **Lexicon coverage is finite.** | New slang is missed until the file is updated. The *mechanism* generalises; the vocabulary does not. |
| **English-centric.** | Normalisation assumes Latin script. |
| **Context cues are English keywords.** | `पासपोर्ट` is not a cue. |
| **An IP that looks like a version number is skipped.** | `v1.2.3.4` wins; a genuine address written that way is missed. |
| **No structured document awareness.** | Tables and forms are treated as prose. |

The first and second rows are the ones a reviewer should push on. Everything
else is a vocabulary or locale problem; those two are design boundaries.
