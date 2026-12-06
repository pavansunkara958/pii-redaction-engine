# Offline Content Redaction & PII Masking Engine

Detects and masks profanity (including deliberate obfuscation) and structured
identifiers — PAN, Aadhaar, SSN, credit cards, passports, email, phone, IP —
in unstructured text.

**No model. No network. No dependencies.** Python standard library only.

```bash
git clone https://github.com/pavansunkara958/pii-redaction-engine.git
cd pii-redaction-engine

echo "call +1-555-867-5309 about this fuck up" | python3 redact.py
# -> call [PHONE] about this f**k up

python3 redact.py --serve          # local UI at http://127.0.0.1:8711
python3 tests/self_test.py         # 122 checks
python3 tests/evaluate.py          # 48 golden cases
python3 tests/benchmark.py         # latency
```

| Constraint from the brief | Status |
|---|---|
| No LLM at runtime | **none** — regex, checksums, hash lookups |
| 100% offline | **no sockets opened**; `--serve` binds loopback only |
| < 1 s for ~500 words | **3.5 ms p50**, 185× under budget |
| Component tests | **148 / 148** |
| Golden set, exact output match | **48 / 48** |
| Precision / recall | **100% / 100%** |
| Benign inputs left unchanged | **16 / 16** |

The brief's own sample is reproduced character for character — test `G01`.

---

## How it works
text
├─ structured detectors ──► resolve ──► protected spans
│ regex → validator → confidence
│
└─ profanity pass (skips protected spans)
tokenise → candidates → lexicon lookup
│
resolve ──► apply right-to-left ──► output


| Module | Job |
|---|---|
| `engine/normalize.py` | obfuscation folding and candidate generation |
| `engine/profanity.py` | whole-token matching, two passes |
| `engine/detectors.py` | regexes and context gating per identifier |
| `engine/validators.py` | Luhn, Verhoeff, SSA rules, PAN holder types |
| `engine/spans.py` | overlap resolution, right-to-left rewriting |
| `engine/pipeline.py` | orchestration |

---

## The three decisions worth reading about

### 1 · Validation sets confidence; it does not gate

The first thing I did was run the brief's own sample through strict
validators. **Two of the three identifiers fail:**

| Sample from the brief | Strict result |
|---|---|
| Aadhaar `4567 8901 2345` | fails the Verhoeff checksum |
| PAN `ABCDE1234F` | `D` is not an issued holder-type character |
| SSN `987-65-4321` | area 987 is in the reserved 900–999 block |

Hard-gating on validation would mean not reproducing the output the brief
itself specifies. So validation sets a **confidence level**, and context can
compensate: `Aadhaar: 4567 8901 2345` is redacted because the author labelled
it, and the label is evidence of intent.

Underneath is a cost asymmetry that runs opposite to most matching problems:

a MISSED identifier → personal data leaks (severe)
a FALSE redaction → a word becomes [TAG] (cosmetic)


Redaction should prefer recall. `--strict` exposes the other policy, and the
test suite asserts both behaviours.

### 2 · Whole-token matching kills the Scunthorpe problem by construction

Substring matching is why these tools mask *class*, *assassin*, *cockpit*,
*analysis*, *therapist* and *Scunthorpe*. This engine never matches a
substring — a token matches or it does not — so those failures are impossible
rather than patched. The allowlist is a safety net, not the defence.

a class of bass players → unchanged
the assassin in the cockpit → unchanged
Scunthorpe analysis → unchanged


### 3 · Context gating for patterns too weak to stand alone

passport J8369854 → passport [ID]
ref J8369854 → unchanged


Same string. The only difference is the evidence around it. A bare
letter-plus-7-digits is also every order reference and SKU in existence, so a
cue word is required — a deliberate recall sacrifice, taken because the brief
penalises false positives.

The same idea keeps `v1.2.3.4` from being read as an IP address.

---

## Usage

```bash
python3 redact.py "text"                 # redact a string
python3 redact.py -f notes.txt           # redact a file
cat notes.txt | python3 redact.py        # stdin
python3 redact.py -f notes.txt --explain # every detection, with reasons
python3 redact.py -f notes.txt --json    # spans + confidence + notes
python3 redact.py --mild                 # also mask damn / hell / crap
python3 redact.py --strict               # require checksums
python3 redact.py --no-profanity         # identifiers only
python3 redact.py --serve                # local UI
```

As a library:

```python
from engine.pipeline import redact
result = redact("call +1-555-867-5309")
result.redacted      # 'call [PHONE]'
result.spans         # [Span(start=5, end=20, category='PHONE', ...)]
result.elapsed_ms    # 0.31
```

### The UI

`--serve` binds `127.0.0.1` — the loopback interface. Nothing leaves the
machine and the port is unreachable from the network, so the offline
constraint holds.

It calls back into the same Python engine rather than reimplementing the
rules in JavaScript: **one engine, one test suite, no chance of the two
drifting apart.** A second implementation in the browser would need its own
122 tests to be trustworthy.

---

## Detection coverage

| Category | Output | Validation |
|---|---|---|
| Profanity / slurs | `f**k` (first + last kept) | whole-token, tiered lexicon |
| Indian PAN | `[PAN]` | shape + holder-type character |
| Aadhaar | `[AADHAAR]` | Verhoeff + first digit 2–9 |
| US SSN | `[SSN]` | SSA area/group/serial rules |
| Credit card | `[CREDIT_CARD]` | Luhn + issuer range |
| Passport | `[ID]` | shape + **context required** |
| Email | `[EMAIL]` | syntactic |
| Phone | `[PHONE]` | international and local forms |
| IP address | `[IP_ADDRESS]` | octet range, version-string guard |

Profanity is tiered **mild / strong / slur**. Strong and slurs are on by
default; mild is opt-in, because masking *damn* and *hell* over-redacts
ordinary writing and that should be a stated policy rather than an accident.

---

## Performance

| Input | p50 | p99 | Headroom |
|---|---|---|---|
| 100 words | 1.7 ms | 2.3 ms | 347× |
| **500 words (the brief's case)** | **3.5 ms** | **4.6 ms** | **185×** |
| 1000 words | 19.1 ms | 21.5 ms | 38× |
| 500 words, all obfuscated (worst case) | 15.1 ms | 15.9 ms | 61× |

~276 pages/second/core. Lexicon size does not appear in the complexity —
matching is hash lookup on generated candidates, not a regex per entry.

The first working version took 28 ms. Profiling showed
`unicodedata.normalize` was ~40% of runtime, running on every token including
`the` and `and`. An ASCII fast path plus an LRU cache took it to 9.4 ms with
identical output. [Details](docs/BENCHMARKS.md).
Regenerate on your own machine: `python3 tools_genbench.py`
---

## Defects this test process caught

Listed because a project with no bug history was not actually tested.

| Defect | How it surfaced |
|---|---|
| `bullshit!` not masked — `!` is leetspeak for `i` inside a word but punctuation at the end | running the brief's own sample |
| `f u c k ing` missed — the glue pass tested only the maximal run (`is f u c k` → `isfuck`) and not the windows inside it | obfuscation test row |
| **Two golden labels were wrong, not the code**: `f*cking` masks to `f*****g` (7 chars, 5 asterisks) and I wrote six; and I invented an "Aadhaar" test number without checking it against Verhoeff | the evaluation failing on cases where the engine was right |

The third row is the one worth noting. The instinct on a failing test is to
change the code; a fair share of the time the label is what's wrong, and a
golden set nobody has corrected has probably never been checked.

---

## Known limits

- **Names, addresses and dates of birth are not detected.** They are real PII and genuinely need a statistical model — a rule engine cannot find "Rahul Sharma" without a gazetteer, and every surname is also a word somewhere. The right production answer is both: rules for structured data, a model for free-form entities.
- Unlabelled passport numbers are missed, by design.
- The lexicon is finite; new slang needs a file update. The *mechanism* generalises, the vocabulary does not.
- English-centric: normalisation assumes Latin script, and context cues are English keywords.

Full discussion in [docs/METHODOLOGY.md](docs/METHODOLOGY.md) §7.
