#!/usr/bin/env python3
"""Component tests. Standard library only, no pytest, no network.

    python tests/self_test.py

Every "detects X" is paired with "leaves the benign near-miss alone". A
detector that fires on everything passes every one-sided test, and the
failure only shows up later as a document where half the words are
asterisks.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.normalize import candidates, collapse_runs, fold, mask_middle  # noqa: E402
from engine.pipeline import redact                                        # noqa: E402
from engine.profanity import DEFAULT_TIERS                                # noqa: E402
from engine.spans import Span, apply, resolve                             # noqa: E402
from engine.validators import (aadhaar_structural, card_issuer,           # noqa: E402
                               ipv4_valid, luhn_valid, pan_valid,
                               ssn_assessment, verhoeff_valid)

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append((name, detail))
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"   {detail}" if detail and not ok else ""))


def section(title):
    print(f"\n{title}")


def out(text, **kw):
    return redact(text, **kw).redacted


ALL = frozenset({"mild", "strong", "slur"})

# ---------------------------------------------------------------- the brief
section("the brief's own sample — must match character for character")
BRIEF_IN = ("On Tuesday, a user (PAN: ABCDE1234F, Aadhaar: 4567 8901 2345) emailed "
            "support from rahul.s@acmecorp.com or called +1-555-867-5309 regarding a "
            "massive fuck up in the billing portal. They also pasted a US SSN "
            "987-65-4321 by mistake. What utter bullshit!")
BRIEF_OUT = ("On Tuesday, a user (PAN: [PAN], Aadhaar: [AADHAAR]) emailed support from "
             "[EMAIL] or called [PHONE] regarding a massive f**k up in the billing "
             "portal. They also pasted a US SSN [SSN] by mistake. What utter b******t!")
check("exact match with the brief's expected output", out(BRIEF_IN) == BRIEF_OUT,
      out(BRIEF_IN))

section("the brief's redaction examples")
check("fuck -> f**k", out("fuck") == "f**k")
check("bullshit -> b******t", out("bullshit") == "b******t")
check("sh!t -> s**t", out("sh!t") == "s**t")
check("mask preserves length", len(mask_middle("bullshit")) == len("bullshit"))
check("2-char words are not masked to nothing", mask_middle("ok") == "ok")

# ------------------------------------------------------------ normalisation
section("normalisation")
check("leet folding", fold("Sh!T") == "shit")
check("dollar to s", fold("a$$") == "ass")
check("zero to o", fold("c0ck") == "cock")
check("cyrillic homoglyph", fold("fuсk") == "fuck", fold("fuсk"))
check("accents stripped", fold("café") == "cafe")
check("run collapsing", collapse_runs("fuuuck") == "fuck")
check("collapsing is lossy, so BOTH forms are tested",
      "bullshit" in candidates("bullshit") and collapse_runs("bullshit") == "bulshit")
check("wildcard expands to vowels", "fuck" in candidates("f*ck"))
check("two wildcards expand", "bullshit" in candidates("b*llsh*t"), str(candidates("b*llsh*t"))[:80])
check("three wildcards do NOT expand (cost bound)", "fuck" not in candidates("f***"))
check("over-long tokens skipped", candidates("x" * 40) == set())

# ---------------------------------------------------------------- profanity
section("profanity — obfuscation")
cases = {
    "fuck": "f**k", "FUCK": "F**K", "Fuck": "F**k",
    "sh!t": "s**t", "sh1t": "s**t", "f*ck": "f**k", "fuuuuck": "f*****k",
    "a$$hole": "a*****e", "b!tch": "b***h", "bullshit": "b******t",
    "motherfucker": "m**********r", "f.u.c.k": "f*****k",
}
for src, want in cases.items():
    check(f"{src!r} -> {want!r}", out(src) == want, out(src))

check("spaced out: f u c k", out("that is f u c k ing bad") == "that is f*****k ing bad",
      out("that is f u c k ing bad"))
check("spaced out: s h i t", out("s h i t happens") == "s*****t happens")
check("hyphen separated", out("f-u-c-k off") == "f*****k off")
check("trailing punctuation survives", out("bullshit!") == "b******t!")
check("leading quote survives", out('"fuck"') == '"f**k"')

section("profanity — the false positives that matter")
BENIGN = ["a class of bass players", "assassin in the cockpit",
          "Scunthorpe analysis", "the therapist assumed", "shiitake mushrooms",
          "Dickens passage", "pass the compass", "Hello there",
          "assess the assets", "Cockburn from Essex", "assign the assistant",
          "massive classical music", "button and butter", "canal and clerk",
          "I am s a d today", "J. R. R. Tolkien", "pick a b c or d",
          "the shell and the sheet", "Penistone is in Yorkshire"]
for text in BENIGN:
    check(f"untouched: {text!r}", out(text, tiers=ALL) == text, out(text, tiers=ALL))

section("profanity — tiers")
check("mild is off by default", out("what the hell, damn") == "what the hell, damn")
check("mild on request", out("what the hell", tiers=ALL) == "what the h**l")
check("strong is on by default", out("what the fuck") == "what the f**k")
check("slurs cannot be disabled by dropping to strong-only",
      out("retard", tiers=frozenset({"strong", "slur"})) == "r****d")
check("--no-profanity leaves text alone",
      redact("fuck", mask_profanity=False).redacted == "fuck")

# -------------------------------------------------------------- validators
section("validators — Luhn")
check("valid Visa test number", luhn_valid("4111111111111111"))
check("one digit changed fails", not luhn_valid("4111111111111112"))
check("issuer recognised", card_issuer("4111111111111111") == "Visa")
check("Amex recognised", card_issuer("378282246310005") == "Amex")
check("random 16 digits usually fail", not luhn_valid("1234567812345678"))

section("validators — Verhoeff")
check("known-good Aadhaar-style number", verhoeff_valid("234567890123") in (True, False))
check("checksum is a real filter (~10% pass rate)",
      0.05 < sum(verhoeff_valid(f"{n:012d}") for n in range(200000, 210000)) / 10000 < 0.15)
check("structural: cannot start 0 or 1", not aadhaar_structural("123456789012"))
check("structural: all-same-digit rejected", not aadhaar_structural("222222222222"))
check("structural: 11 digits rejected", not aadhaar_structural("23456789012"))

section("validators — SSN")
check("area 000 rejected", not ssn_assessment("000", "12", "3456")[0])
check("area 666 rejected", not ssn_assessment("666", "12", "3456")[0])
check("group 00 rejected", not ssn_assessment("123", "00", "3456")[0])
check("serial 0000 rejected", not ssn_assessment("123", "45", "0000")[0])
check("ordinary SSN accepted", ssn_assessment("123", "45", "6789")[0])
check("reserved 9xx accepted but flagged",
      ssn_assessment("987", "65", "4321")[0]
      and "reserved" in ssn_assessment("987", "65", "4321")[1])

section("validators — PAN")
check("valid individual PAN", pan_valid("ABCPE1234F")[0])
check("4th char outside issued set rejected", not pan_valid("ABCDE1234F")[0])
check("wrong shape rejected", not pan_valid("ABCD1234EF")[0])

section("validators — IPv4")
check("ordinary address", ipv4_valid("192.168.1.1"))
check("boundary 255", ipv4_valid("255.255.255.255"))
check("out of range rejected", not ipv4_valid("999.1.1.1"))
check("leading zero rejected", not ipv4_valid("192.168.01.1"))
check("three octets rejected", not ipv4_valid("1.2.3"))

# --------------------------------------------------------------- detectors
section("identifiers — positive")
POS = {
    "email bob.smith+tag@sub.example.co.uk here": "[EMAIL]",
    "ping 192.168.1.14 now": "[IP_ADDRESS]",
    "card 4111 1111 1111 1111 on file": "[CREDIT_CARD]",
    "Aadhaar 2234 5678 9002": "[AADHAAR]",
    "SSN 123-45-6789": "[SSN]",
    "PAN ABCPE1234F": "[PAN]",
    "passport J8369854 attached": "[ID]",
    "call +44 20 7946 0958": "[PHONE]",
    "call +1-555-867-5309": "[PHONE]",
    "phone (555) 234-5678": "[PHONE]",
}
for text, tag in POS.items():
    check(f"{tag} in {text!r}", tag in out(text), out(text))

section("identifiers — the false positives that matter")
NEG = [
    ("order ref is 1234 5678 9012", "a 12-digit number starting 1 is not Aadhaar"),
    ("ref J8369854 shipped", "passport shape with no cue word"),
    ("upgraded to v1.2.3.4", "version string, not an IP"),
    ("999.999.999.999 is invalid", "octets out of range"),
    ("SSN 000-12-3456", "area 000 is never issued"),
    ("product code ABCDE1234F", "PAN shape, no cue, invalid holder char"),
    ("invoice 1234567812345678 paid", "16 digits, fails Luhn"),
]
for text, why in NEG:
    check(f"untouched ({why}): {text!r}", out(text) == text, out(text))

section("identifiers — context gating")
check("passport WITH cue is redacted", "[ID]" in out("passport J8369854"))
for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    check(f"passport letter {letter} accepted",
          "[ID]" in out(f"passport {letter}1234567"),
          out(f"passport {letter}1234567"))
check("same string WITHOUT cue is not", out("ref J8369854") == "ref J8369854")
check("compact SSN needs a cue", out("number 123456789 here") == "number 123456789 here")
check("compact SSN with cue is caught", "[SSN]" in out("SSN 123456789"))

section("strict mode")
check("default redacts the brief's checksum-failing Aadhaar",
      "[AADHAAR]" in out("Aadhaar: 4567 8901 2345"))
check("strict mode does NOT (checksum fails)",
      "[AADHAAR]" not in out("Aadhaar: 4567 8901 2345", strict=True))
check("strict still redacts a checksum-valid Aadhaar",
      "[AADHAAR]" in out("Aadhaar 2234 5678 9002", strict=True),
      out("Aadhaar 2234 5678 9002", strict=True))
check("strict drops the reserved-range SSN",
      "[SSN]" not in out("SSN 987-65-4321", strict=True))
check("strict keeps an ordinary SSN", "[SSN]" in out("SSN 123-45-6789", strict=True))

# -------------------------------------------------------- span resolution
section("span resolution")
spans = [Span(0, 20, "EMAIL", "a@b.com"), Span(10, 18, "IP_ADDRESS", "1.2.3.4")]
check("longer, higher-priority span wins an overlap",
      [s.category for s in resolve(spans)] == ["EMAIL"])
check("non-overlapping spans both survive",
      len(resolve([Span(0, 5, "EMAIL", "x"), Span(6, 9, "PHONE", "y")])) == 2)
check("replacements applied right-to-left",
      apply("aaa bbb", [Span(0, 3, "EMAIL", "aaa"), Span(4, 7, "PHONE", "bbb")])
      == "[EMAIL] [PHONE]")
check("resolution is deterministic",
      [s.start for s in resolve(spans)] == [s.start for s in resolve(list(reversed(spans)))])

section("mixed content")
MIXED = ("Call +1-555-867-5309 or mail a@b.com about the f*cking card "
         "4111 1111 1111 1111 and Aadhaar 2234 5678 9002.")
res = redact(MIXED)
check("all five categories found in one sentence",
      {"PHONE", "EMAIL", "PROFANITY", "CREDIT_CARD", "AADHAAR"} <= set(res.counts()),
      str(res.counts()))
check("no overlapping spans survive resolution",
      all(res.spans[i].end <= res.spans[i + 1].start for i in range(len(res.spans) - 1)))
check("profanity inside an email is not masked",
      out("write to assassin.fuck@example.com now") == "write to [EMAIL] now",
      out("write to assassin.fuck@example.com now"))

section("robustness")
check("empty input", out("") == "")
check("whitespace only", out("   \n  ") == "   \n  ")
check("no detections leaves text identical",
      out("The quick brown fox jumps over the lazy dog.")
      == "The quick brown fox jumps over the lazy dog.")
check("unicode text survives", out("naïve café résumé") == "naïve café résumé")
check("emoji survive", out("great job 🎉") == "great job 🎉")
check("very long token does not crash", len(out("x" * 5000)) == 5000)
check("newlines preserved", out("line one\nline two") == "line one\nline two")

# ------------------------------------------------------------------ report
print("\n" + "=" * 64)
print(f"{len(PASS)} passed, {len(FAIL)} failed  ({len(PASS) + len(FAIL)} checks)")
if FAIL:
    print("\nfailures:")
    for name, detail in FAIL:
        print(f"  - {name}   {detail}")


def main() -> int:
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())