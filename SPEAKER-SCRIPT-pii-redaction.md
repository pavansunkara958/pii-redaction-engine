# Speaker script — slide by slide

Written the way you'd actually say it out loud. Read it twice, then present
from the slides, not from this. The exact words matter less than hitting the
one point each slide is carrying.

**Total: about 16 minutes.** If you have 10, skip slides 4, 9 and 12 — they're
marked. If you have 5, do slides 1, 6, 10, 11, 15.

---

## Slide 1 — Title · 30 sec

*On screen: title, three badges — no model · no network, 3.5 ms, zero dependencies*

> "So this is an offline redaction engine. You give it a block of text and it
> masks two different kinds of sensitive content — swearing, including
> deliberately disguised swearing, and structured identifiers like PAN,
> Aadhaar, SSN, credit cards, emails, phone numbers.
>
> The three things on the badges are the constraints that shaped the whole
> thing. No language model at runtime. No network. Under a second.
>
> And I'll be honest up front — the interesting part of this project wasn't
> the detection. It was something I found in the first hour that changed how I
> built the rest of it. I'll get to that on slide six."

**Why it works:** you've promised them something. They'll stay awake for five
slides waiting for it.

---

## Slide 2 — What the project required · 1 min

*On screen: three category cards A/B/C, four constraint cards below*

> "Quickly, what was asked for. Three categories, and each one has a different
> redaction rule, which matters more than it sounds.
>
> Profanity gets partially masked — you keep the first and last character and
> asterisk the middle, so 'fuck' becomes f-star-star-k. You can still tell what
> was said, which is the point in content moderation.
>
> Identifiers get replaced wholesale with a type tag. But notice the word
> 'validate' in the middle one — you have to check the format first, not just
> match the shape. That turns out to be the whole project.
>
> And contact details just get swapped for a label.
>
> Four constraints underneath. The fourth one is the one I appreciated —
> anything that isn't an LLM was allowed. So the approach was genuinely mine to
> pick, which means I had to actually justify it."

---

## Slide 3 — Where the difficulty is · 1 min

*On screen: two quotes from the brief, then a dark banner*

> "Here's the thing I noticed reading the brief carefully. Two sentences in it
> carry most of the marks, and neither one is about detection.
>
> The first says validate the format to avoid false positives on random
> numbers. Think about what that means — a twelve-digit order reference looks
> *exactly* like an Aadhaar number. There's no difference in the shape.
>
> The second says make sure benign words containing profane substrings aren't
> masked. That's the Scunthorpe problem. Class, bass, assassin, cockpit,
> analysis, therapist — all of them contain a swear word as a substring.
>
> So —" *(point at the banner)* "— detecting 'fuck' is trivial. Any regex does
> that in one line. Not detecting 'Scunthorpe' is the actual engineering. Every
> project that fails this brief fails by over-redacting, not by missing things."

**Pause after the banner line.** It's the framing for everything after.

---

## Slide 4 — Research · 1 min · *skippable*

*On screen: four options, two rejected, two chosen*

> "I looked at four approaches. Two I rejected, and I want to say why because
> the obvious question is 'why not just use a model'.
>
> A spaCy NER model would be offline and fast enough. But a PAN number is a
> regular language with a checksum — I can state exactly what a valid one looks
> like. A regex plus a validator is *correct*; a model is an approximation of
> something I already know precisely. And when it wrongly redacts an order
> number, a model can't tell you why. A validator can.
>
> Fuzzy matching — edit distance — I rejected for a sharper reason. It's
> unsafe. 'Duck' is one edit away from 'fuck'. 'Shot' and 'shut' are one edit
> from 'shit'. There's no threshold that catches evasions without destroying
> ordinary English, because the two overlap.
>
> So: regex and checksums for identifiers, normalised dictionary matching for
> profanity."

---

## Slide 5 — Build order · 45 sec · *skippable*

*On screen: ten numbered steps in two columns*

> "I built it in dependency order, with a check after every step, so nothing
> was ever broken for more than one step at a time.
>
> Validators first — they depend on nothing. Then normalisation, the word
> lists, the span model. Then the two matchers, then the pipeline, which is
> where it ran end to end for the first time. Then the CLI, the UI, the tests,
> and finally profiling.
>
> Validators being first turned out to matter for a reason I didn't plan."

**Transition straight into slide 6.** Don't pause.

---

## Slide 6 — THE FINDING · 1.5 min · **the slide that matters**

*On screen: terminal output, red card reading "2 of the 3"*

> "So. Before I wrote a single detector, I took the sample data out of the
> brief itself and ran it through the validators I'd just written. Just to see.
>
> Look at this." *(point at the Verhoeff line)*
>
> "The Aadhaar number in the brief — four-five-six-seven, eight-nine-oh-one,
> two-three-four-five — fails its checksum. Aadhaar uses something called the
> Verhoeff algorithm, and only about one in ten random twelve-digit numbers
> passes it. This one doesn't.
>
> The PAN fails too. The fourth character of a PAN encodes what kind of holder
> it is — P for an individual, C for a company. The brief's example has a D
> there, and D isn't one of the issued types.
>
> And the SSN is in the nine-hundred block, which the Social Security
> Administration has never issued. It's a reserved range.
>
> So two of the three sample identifiers in the brief fail strict validation."
>
> *(pause)*
>
> "Now — if I'd made validation a hard gate, which is the obvious reading of
> 'validate the format', my engine would not produce the output the brief
> itself says it should. And that doesn't look like a design decision. It looks
> like a bug.
>
> I only found this because I tested the brief instead of implementing it.
> Twenty minutes, before writing code that depended on the assumption."

**This is your best slide. Slow down. Let the pause land.**

---

## Slide 7 — Decision 1 · 1.5 min

*On screen: cost asymmetry, then a before/after terminal block*

> "So what do you do about it? Here's how I reasoned.
>
> There's an asymmetry in the costs." *(point)* "If I miss an identifier,
> personal data leaks — that's severe and you can't undo it. If I falsely
> redact something, a word turns into a bracketed tag. That's cosmetic and
> anybody can see it happened.
>
> Those are not the same size of mistake. So for a redaction tool, you should
> lean towards catching too much.
>
> Which is the *opposite* of what you'd do in, say, an invoice matcher, where a
> false match moves money. The trade isn't a property of the technique — it's a
> property of what happens when you're wrong.
>
> So validation doesn't gate. It sets a confidence level, and context can make
> up for it. The brief's Aadhaar gets redacted because the author *wrote the
> word Aadhaar in front of it*. The label is evidence of intent, and intent is
> what you're protecting.
>
> And because that's a judgement call, I made the other policy available." *(point
> at the --strict column)* "Strict mode requires the checksum and leaves those
> two alone. Both behaviours are asserted in the test suite, so neither one is
> an accident."

---

## Slide 8 — Decisions 2 and 3 · 1.5 min

*On screen: two cards side by side*

> "Two more decisions, both about not over-redacting.
>
> The first is structural. My matcher never looks at substrings. A whole token
> matches or it doesn't. That's it — that's the fix for the Scunthorpe problem.
> Class, bass, assassin, cockpit, Scunthorpe, therapist, shiitake — none of
> them can ever be masked, not because I listed them somewhere but because the
> code can't see inside a word.
>
> That's the difference between impossible and unlikely. I do ship an
> allowlist, but it's a safety net — most of its entries are there so the
> tests can *prove* those words are safe rather than me just claiming it.
>
> The second is context gating, and this is my favourite bit." *(point right)*
> "A letter followed by seven digits is the Indian passport format. It's also
> every order reference and SKU ever issued. So I only tag it if a cue word
> like 'passport' appears nearby.
>
> Same string. Opposite outcomes. Decided entirely by what's around it. I lose
> a little recall — an unlabelled passport number gets missed — and I took that
> trade because the brief penalises false positives."

---

## Slide 9 — Architecture · 1 min · *skippable*

*On screen: five-box pipeline, three ordering notes*

> "Briefly, how it fits together. Quality gate, detectors, profanity pass,
> resolve the overlaps, apply the changes.
>
> Three ordering things that only showed up when I ran it end to end.
>
> The identifier detectors run first, and the regions they claim are protected
> from the profanity pass. Without that, an email address containing a
> lexicon word gets a mask applied *inside* it — and then the whole address was
> going to be replaced anyway, so you've corrupted the output.
>
> Replacements apply right to left. If you go left to right, every later
> offset shifts by the length difference — and the bug is silent. You get
> plausible-looking output with the mask in the wrong place.
>
> And detectors are allowed to overlap. One resolver decides who wins, so each
> detector stays simple instead of knowing about all the others."

---

## Slide 10 — The working system · 1 min

*On screen: your screenshot, input and output panes*

> "This is it running. Local UI, bound to loopback, no network. A hundred and
> three words, thirteen detections, three point six nine milliseconds against a
> budget of a thousand.
>
> Left is what went in, right is what came out. First paragraph is the brief's
> own sample, matched character for character.
>
> Second paragraph is the obfuscation — s-h-exclamation-t became s-star-star-t,
> f space u space c space k became f-star-star-star-star-star-k, and
> b-star-l-l-s-h-star-t, which is already partly masked, came out fully masked.
>
> And the third paragraph is a control group I put in deliberately. Class,
> bass, assassin, cockpit, Scunthorpe, analysis, shiitake — all untouched,
> sitting in the same document as the things that *were* redacted."

---

## Slide 11 — Every decision carries its reason · 1.5 min

*On screen: the detections table, three explanation cards*

> "And this table is the part I'd point you at if you only looked at one
> screen.
>
> Every detection shows what matched, what replaced it, a confidence, and
> *why*. That last column is the false-positive evidence the brief asks for —
> not described in a document, just there.
>
> Look at the confidence values. Email, phone, credit card, IP — all one point
> zero, because a checksum or the syntax is conclusive. The card passed Luhn
> *and* matched a real Visa range.
>
> Then PAN, Aadhaar, SSN — nought point seven, and the reason column says
> 'checksum failed, explicit aadhaar cue'. That's the decision from slide seven,
> visible on screen. Validation failed, context compensated, and the system
> wrote down that that's what happened.
>
> And the best single line is the ID one." *(point)* "Passport J-eight-three-six-nine-eight-five-four
> became bracket-ID. Three lines further down in the same document, 'order ref
> J8369854' is left completely alone. Identical string. The only difference is
> the word in front of it."

---

## Slide 12 — How I verified it · 1 min · *skippable*

*On screen: four stat cards, then two lines of test code*

> "On testing. A hundred and twenty-two component checks, forty-eight
> end-to-end cases, a hundred percent precision and recall, zero dependencies.
>
> But the number that matters is this one —" *(point at 48)* "— sixteen of those
> forty-eight cases are *negatives*. Inputs that have to come back completely
> unchanged.
>
> Because here's the habit." *(point at the code)* "Every 'detects X' test is
> paired with 'allows the benign near-miss'. I check that a Luhn-valid card is
> caught — and that sixteen digits which *fail* Luhn are left alone.
>
> A detector that fires on everything passes every one-sided test you write.
> You only find out when a document comes back as nothing but asterisks."

---

## Slide 13 — Profiling · 1 min

*On screen: bar chart, 28.4 → 14.0 → 3.5 ms*

> "One more thing, because I nearly didn't do it.
>
> My first working version ran at twenty-eight milliseconds for a page. The
> budget is a thousand. I was thirty-five times inside it. I almost stopped.
>
> I profiled anyway, and found that forty percent of the runtime was a unicode
> normalisation call — running on every single token in the document, including
> 'the' and 'and', words that could never possibly match a swear word.
>
> Two changes. An ASCII fast path, because an ASCII string can't contain
> accents or lookalike characters by definition, so a much cheaper function
> gives an identical answer. And a cache on the word lookup, because language
> is Zipfian — common words repeat constantly, so you resolve them once per
> process instead of once per occurrence.
>
> Twenty-eight milliseconds to three and a half. Eight times faster, with
> byte-identical output — and I know it's identical because I re-ran all a
> hundred and seventy tests.
>
> The lesson being: passing the budget isn't the same as knowing where your
> time goes."

---

## Slide 14 — Results · 45 sec

*On screen: ten result rows, then a banner*

> "Results against the brief. Sample output matches exactly. Three and a half
> milliseconds, a hundred and eighty-five times under budget. Worst case —
> a page of nothing but obfuscated text — fifteen milliseconds. All tests
> green. No model, no network.
>
> And those last two aren't claims. The import scan proves no model library is
> loaded anywhere, and the offline test literally patches the socket function
> to throw an exception and then runs the whole pipeline. If it touched the
> network it would crash.
>
> There's a submission checker that walks the brief requirement by requirement
> — thirty-four automated checks, plus four it flags as needing a human,
> because no script can confirm that your repo is actually public."

---

## Slide 15 — What I learned · 1.5 min

*On screen: four numbered lessons*

> "Four things I'd take to the next one.
>
> One — test the brief, don't just implement it. Running the sample data
> through my own validators in the first hour produced the central decision of
> the project. The examples were data to check, not facts to assume.
>
> Two — the negative cases are the valuable half. Any matcher finds a swear
> word. The test is what it leaves alone.
>
> Three, and this one stung — sometimes the label is wrong, not the code. Two
> of my test expectations were wrong. I'd written six asterisks where there
> should be five. And I invented an Aadhaar number for a test without running
> it through the checksum, so my own test data was invalid. Both times the
> instinct was to go fix the code.
>
> Four — passing the budget isn't understanding the cost. Twenty-eight
> milliseconds already passed. Profiling anyway made it eight times faster and
> taught me something about my own code I didn't know."

---

## Slide 16 — What it doesn't do · 45 sec

*On screen: two cards, closing band*

> "And what it doesn't do, because I'd rather tell you than have you find it.
>
> It doesn't detect names, addresses or dates of birth. Those are real personal
> data and they genuinely need a statistical model — you can't find 'Rahul
> Sharma' with rules unless you have a list of every name, and every surname is
> also an ordinary word somewhere.
>
> Which means the honest answer is that a production system wants *both*. Rules
> for the structured stuff, where a regex and a checksum are exactly right. A
> model for free-form entities, sitting behind the same interface.
>
> So the thing I'd keep from this isn't the engine. It's the habit of checking
> the brief's own data before trusting it."

> "Happy to take questions."

---

## The questions you'll get, and short answers

**"Why not just use a model?"**
> "For this half of the problem it would be worse. A PAN is a regular language
> with a checksum — a regex plus a validator is exactly correct, where a model
> approximates something I can state precisely. And it couldn't explain a
> wrong redaction. Where I *would* use one is names and addresses, which is
> exactly what slide sixteen says I don't cover."

**"Why redact an Aadhaar that fails its own checksum?"**
> "Because the author labelled it. In a redaction tool a missed identifier
> leaks personal data and a false redaction is cosmetic, so I lean towards
> recall when the two conflict. And strict mode does the opposite, with tests
> for both."

**"How do you know the benign words are safe?"**
> "Not by argument — sixteen of the forty-eight golden cases are inputs that
> must come back byte-identical, plus nineteen more in the component suite. And
> structurally, whole-token matching makes substring false positives impossible
> rather than just unlikely."

**"What about obfuscation you haven't seen?"**
> "I invert transformations rather than list variants. Leet substitution,
> lookalike characters, repeated letters, inserted separators, bounded wildcard
> expansion — that's a family, not a list. Listing variants is a losing game:
> the attacker has infinitely many and I have a text file."

**"Is 3.5 ms real?"**
> "Percentiles over two hundred runs, cold start measured separately, and an
> adversarial case built from nothing but obfuscated tokens to force the worst
> path. There's a script that regenerates all of it on your machine."

**"What would you do next?"**
> "Add a NER model for names and addresses behind the same span interface, so
> the rule engine keeps owning what it's exactly correct about. And a much
> bigger golden set — forty-eight cases proves the mechanism works, not that
> the coverage is complete."

---

## Delivery notes

- **Don't read the slides.** They're the evidence; you're the argument.
- **The pause on slide 6** after "two of the three fail" is the single most
  effective second in the talk. Count to two.
- **Point at things.** The confidence column on slide 11, the asymmetry on
  slide 7, the first bar on slide 13. Pointing makes a dense slide readable.
- **Say the numbers as words** — "three and a half milliseconds", not "3.5 ms".
  Figures read aloud as figures sound like you're reading.
- **If something is unclear, say "the short version is…"** and give one
  sentence. Don't re-explain the whole mechanism.
- **Volunteer slide 16.** Nobody ever lost marks for naming their own limits;
  plenty have for being caught not knowing them.
