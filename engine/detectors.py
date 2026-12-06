from __future__ import annotations

import re

from engine.spans import CERTAIN, LIKELY, WEAK, Span
from engine.validators import (aadhaar_structural, card_issuer, ipv4_valid,
                               luhn_valid, pan_valid, ssn_assessment,
                               verhoeff_valid)

CONTEXT_WINDOW = 40     # characters before a match to search for a cue word


def _has_cue(text: str, start: int, cues: tuple[str, ...]) -> bool:
    window = text[max(0, start - CONTEXT_WINDOW):start].lower()
    return any(cue in window for cue in cues)


# email
# Not RFC 5322 — that regex is famously several kilobytes and matches things
# no mail server accepts. This covers the addresses that appear in prose.
EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9](?:[A-Za-z0-9._%+\-]{0,62}[A-Za-z0-9])?"
    r"@[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)*"
    r"\.[A-Za-z]{2,24}\b"
)


def detect_email(text: str) -> list[Span]:
    return [Span(m.start(), m.end(), "EMAIL", m.group(0), CERTAIN,
                 "syntactic match")
            for m in EMAIL_RE.finditer(text)]


# IP address
IPV4_RE = re.compile(r"(?<![\w.])((?:\d{1,3}\.){3}\d{1,3})(?![\w.])")
IPV6_RE = re.compile(
    r"(?<![\w:])(?:[A-Fa-f0-9]{1,4}:){2,7}[A-Fa-f0-9]{1,4}(?:/\d{1,3})?(?![\w:])")
_VERSION_CUE = re.compile(r"(?:\bv|version|release|build|spec|rev)\s*\.?\s*$", re.I)


def detect_ip(text: str) -> list[Span]:
    spans = []
    for m in IPV4_RE.finditer(text):
        value = m.group(1)
        if not ipv4_valid(value):
            continue
        # "upgraded to 10.0.0.1" is an address; "upgraded to v1.2.3.4" is a
        # version string. Both are valid IPv4 by octet rules, so the only
        # thing separating them is the word in front.
        if _VERSION_CUE.search(text[max(0, m.start() - 12):m.start()]):
            continue
        spans.append(Span(m.start(1), m.end(1), "IP_ADDRESS", value,
                          CERTAIN, "octet-range valid"))
    for m in IPV6_RE.finditer(text):
        if m.group(0).count(":") >= 2:
            spans.append(Span(m.start(), m.end(), "IP_ADDRESS", m.group(0),
                              LIKELY, "ipv6 shape"))
    return spans


# credit card
CARD_RE = re.compile(r"(?<!\d)(?:\d[ \-]?){12,19}(?<![\s\-])(?!\d)")


def detect_card(text: str) -> list[Span]:
    spans = []
    for m in CARD_RE.finditer(text):
        raw = m.group(0)
        digits = re.sub(r"\D", "", raw)
        if not 12 <= len(digits) <= 19:
            continue
        if not luhn_valid(digits):
            continue
        issuer = card_issuer(digits)
        if issuer is None:
            # Luhn alone is a 1-in-10 filter. Without a known issuer range,
            # a 16-digit Luhn-valid string is as likely to be a coincidence
            # as a card, so it needs a cue word to be redacted.
            if not _has_cue(text, m.start(), ("card", "visa", "mastercard",
                                              "amex", "payment", "cc")):
                continue
            spans.append(Span(m.start(), m.end(), "CREDIT_CARD", raw,
                              LIKELY, "luhn ok, unknown issuer, cue present"))
        else:
            spans.append(Span(m.start(), m.end(), "CREDIT_CARD", raw,
                              CERTAIN, f"luhn ok, {issuer}"))
    return spans


# Aadhaar
AADHAAR_RE = re.compile(r"(?<!\d)([2-9]\d{3})[ \-]?(\d{4})[ \-]?(\d{4})(?!\d)")
AADHAAR_CUES = ("aadhaar", "aadhar", "adhaar", "uid", "uidai")


def detect_aadhaar(text: str, strict: bool = False) -> list[Span]:
    spans = []
    for m in AADHAAR_RE.finditer(text):
        digits = m.group(1) + m.group(2) + m.group(3)
        if not aadhaar_structural(digits):
            continue
        checksum_ok = verhoeff_valid(digits)
        cue = _has_cue(text, m.start(), AADHAAR_CUES)

        if checksum_ok:
            conf, note = CERTAIN, "verhoeff checksum valid"
        elif cue:
            # The checksum failed but the author labelled it. In a redaction
            # tool the label is the stronger evidence of INTENT, and intent is
            # what we are protecting. See docs/METHODOLOGY.md §3.
            conf, note = LIKELY, "checksum failed, explicit aadhaar cue"
        else:
            conf, note = WEAK, "12-digit shape only"

        if strict and not checksum_ok:
            continue
        if conf is WEAK:
            continue        # a bare 12-digit number is an order number
        spans.append(Span(m.start(), m.end(), "AADHAAR", m.group(0), conf, note))
    return spans


# US SSN
SSN_RE = re.compile(r"(?<!\d)(\d{3})[\- ](\d{2})[\- ](\d{4})(?!\d)")
SSN_COMPACT_RE = re.compile(r"(?<!\d)(\d{3})(\d{2})(\d{4})(?!\d)")
SSN_CUES = ("ssn", "social security", "soc sec", "ss#", "tin")


def detect_ssn(text: str, strict: bool = False) -> list[Span]:
    spans = []
    for m in SSN_RE.finditer(text):
        area, group, serial = m.group(1), m.group(2), m.group(3)
        plausible, note = ssn_assessment(area, group, serial)
        if not plausible:
            continue
        reserved = area >= "900"
        if strict and reserved:
            continue
        spans.append(Span(m.start(), m.end(), "SSN", m.group(0),
                          LIKELY if reserved else CERTAIN, note))

    # An unseparated 9-digit run is too weak on its own — it is also a phone
    # number, an order id and a part number. Cue word required.
    for m in SSN_COMPACT_RE.finditer(text):
        if not _has_cue(text, m.start(), SSN_CUES):
            continue
        plausible, note = ssn_assessment(m.group(1), m.group(2), m.group(3))
        if plausible:
            spans.append(Span(m.start(), m.end(), "SSN", m.group(0),
                              LIKELY, note + ", cue present"))
    return spans


# Indian PAN
PAN_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{5}[0-9]{4}[A-Za-z])(?![A-Za-z0-9])")
PAN_CUES = ("pan", "permanent account", "income tax", "itr")


def detect_pan(text: str, strict: bool = False) -> list[Span]:
    spans = []
    for m in PAN_RE.finditer(text):
        value = m.group(1)
        ok, note = pan_valid(value)
        cue = _has_cue(text, m.start(), PAN_CUES)

        if ok:
            conf = CERTAIN
        elif cue:
            # Holder-type character outside the issued set, but explicitly
            # labelled "PAN:". Same reasoning as Aadhaar above.
            conf, note = LIKELY, note + ", explicit pan cue"
        else:
            continue        # shape alone matches product codes; drop it

        if strict and not ok:
            continue
        spans.append(Span(m.start(1), m.end(1), "PAN", value, conf, note))
    return spans


# passport / generic government id  — CONTEXT REQUIRED
# A letter followed by seven digits is the Indian passport shape. It is also
# the shape of a very large number of order references, SKUs and ticket ids.
# Detecting it bare would redact them, so a cue word is mandatory. This is a
# deliberate recall sacrifice, taken because the brief penalises false
# positives and an unlabelled passport number is rare in prose.
PASSPORT_RE = re.compile(
    r"(?<![A-Za-z0-9])("
    r"[A-Za-z][0-9]{7}"                # India and many others: letter + 7
    r"|[A-Za-z]{2}[0-9]{7}"            # several EU formats
    r"|[0-9]{9}"                       # US book number
    r")(?![A-Za-z0-9])"
)
PASSPORT_CUES = ("passport", "travel document", "mrz", "ppt no", "passport no")


def detect_passport(text: str) -> list[Span]:
    spans = []
    for m in PASSPORT_RE.finditer(text):
        if not _has_cue(text, m.start(), PASSPORT_CUES):
            continue
        spans.append(Span(m.start(1), m.end(1), "ID", m.group(1),
                          LIKELY, "passport shape with explicit cue"))
    return spans


# phone
# Ordered most-specific first. The international form carries a '+', which is
# the single most reliable phone signal in free text and the thing that keeps
# phone numbers from colliding with Aadhaar.
PHONE_PATTERNS = (
    re.compile(r"(?<![\w+])\+\d{1,3}[ \-.]?\(?\d{1,4}\)?(?:[ \-.]?\d{2,5}){1,4}(?!\d)"),
    re.compile(r"(?<![\w+])\(\d{3}\)[ \-.]?\d{3}[ \-.]?\d{4}(?!\d)"),
    re.compile(r"(?<![\w+])\d{3}[\-.]\d{3}[\-.]\d{4}(?!\d)"),
    re.compile(r"(?<![\w+])\d{5}[ \-]\d{5,6}(?!\d)"),          # Indian local
    re.compile(r"(?<![\w+])0\d{2,4}[ \-]\d{6,8}(?!\d)"),       # UK / trunk
)
PHONE_CUES = ("phone", "mobile", "tel", "call", "called", "contact", "cell",
              "whatsapp", "ring", "dial", "reach")


def detect_phone(text: str) -> list[Span]:
    spans = []
    for pattern in PHONE_PATTERNS:
        for m in pattern.finditer(text):
            raw = m.group(0)
            digits = re.sub(r"\D", "", raw)
            if not 7 <= len(digits) <= 15:
                continue
            has_plus = raw.lstrip().startswith("+")
            cue = _has_cue(text, m.start(), PHONE_CUES)
            if has_plus or cue:
                spans.append(Span(m.start(), m.end(), "PHONE", raw, CERTAIN,
                                  "international form" if has_plus else "cue present"))
            else:
                spans.append(Span(m.start(), m.end(), "PHONE", raw, LIKELY,
                                  "separated phone shape"))
    return spans


# orchestration
def detect_structured(text: str, strict: bool = False) -> list[Span]:
    """Run every structured detector. Order does not matter — conflicts are
    resolved afterwards in spans.resolve()."""
    spans: list[Span] = []
    spans += detect_email(text)
    spans += detect_ip(text)
    spans += detect_card(text)
    spans += detect_aadhaar(text, strict)
    spans += detect_ssn(text, strict)
    spans += detect_pan(text, strict)
    spans += detect_passport(text)
    spans += detect_phone(text)
    return spans