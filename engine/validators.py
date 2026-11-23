from __future__ import annotations

import re

# Luhn — credit cards

def luhn_valid(digits: str) -> bool:
    """Standard mod-10 checksum. Catches ~90% of random digit strings."""
    if not digits.isdigit() or not 12 <= len(digits) <= 19:
        return False
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


# Issuer Identification Numbers. A Luhn-valid number that matches no real
# issuer range is far more likely to be a coincidence than a card.
_IIN = (
    (re.compile(r"^4\d{12}(\d{3})?(\d{3})?$"), "Visa"),
    (re.compile(r"^(5[1-5]\d{14}|2(2[2-9]\d{12}|[3-6]\d{13}|7[01]\d{12}|720\d{12}))$"), "Mastercard"),
    (re.compile(r"^3[47]\d{13}$"), "Amex"),
    (re.compile(r"^(6011\d{12}|65\d{14}|64[4-9]\d{13})$"), "Discover"),
    (re.compile(r"^35(2[89]|[3-8]\d)\d{12}$"), "JCB"),
    (re.compile(r"^62\d{14,17}$"), "UnionPay"),
    (re.compile(r"^3(0[0-5]|[68]\d)\d{11}$"), "Diners"),
)


def card_issuer(digits: str) -> str | None:
    for pattern, name in _IIN:
        if pattern.match(digits):
            return name
    return None


# Verhoeff — Aadhaar
# Aadhaar uses the Verhoeff dihedral-group checksum, which catches all single
# digit errors and all adjacent transpositions. Only 1 in 10 random 12-digit
# strings passes, so it is by far the strongest filter available here.
_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def verhoeff_valid(digits: str) -> bool:
    if not digits.isdigit():
        return False
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def aadhaar_structural(digits: str) -> bool:
    """Shape rules that hold regardless of checksum.

    UIDAI never issues a number beginning 0 or 1, which alone eliminates 20%
    of random 12-digit strings — including the very common case of a string
    of digits beginning with a year or a leading zero.
    """
    return (len(digits) == 12 and digits.isdigit()
            and digits[0] not in "01"
            and len(set(digits)) > 1)        # 999999999999 is not a person


# US Social Security Number
def ssn_assessment(area: str, group: str, serial: str) -> tuple[bool, str]:
    """Returns (plausible, note).

    The SSA's published rules: area 000, 666 and 900-999 are never issued;
    group 00 and serial 0000 are never issued.

    900-999 is handled separately from the others. Those numbers are reserved
    (ITINs and the advertising block), so they are not real SSNs — but they
    appear in exactly the places an SSN appears, including the brief's own
    sample, 987-65-4321. Treating them as 'invalid' would mean NOT redacting
    a string the author clearly intended as an SSN, which is the wrong
    outcome for a redaction tool.
    """
    if group == "00" or serial == "0000":
        return False, "group 00 / serial 0000 are never issued"
    if area in ("000", "666"):
        return False, "area 000 / 666 are never issued"
    if area >= "900":
        return True, "reserved range (ITIN / advertising block) — redacted anyway"
    return True, "valid SSA structure"


# Indian PAN
# The 4th character encodes the holder type. Restricting it to the issued set
# removes ~54% of otherwise-matching strings (14 of 26 letters are invalid),
# which matters because a bare [A-Z]{5}[0-9]{4}[A-Z] is a shape that product
# codes and batch references hit by accident.
PAN_HOLDER_TYPES = {
    "A": "Association of Persons", "B": "Body of Individuals",
    "C": "Company", "F": "Firm / LLP", "G": "Government",
    "H": "Hindu Undivided Family", "J": "Artificial Juridical Person",
    "L": "Local Authority", "P": "Individual", "T": "Trust",
    "E": "LLP (legacy)", "K": "Krish (legacy)",
}

_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def pan_valid(value: str) -> tuple[bool, str]:
    value = value.upper()
    if not _PAN_RE.match(value):
        return False, "shape"
    holder = value[3]
    if holder not in PAN_HOLDER_TYPES:
        return False, f"4th char {holder!r} is not an issued holder type"
    return True, PAN_HOLDER_TYPES[holder]


# IPv4
def ipv4_valid(value: str) -> bool:
    """Octet-range check.

    A bare \\d{1,3}(\\.\\d{1,3}){3} happily matches 999.999.999.999 and every
    four-part software version number in existence. The range check removes
    the first problem; the second needs context and is handled in the
    detector, not here.
    """
    parts = value.split(".")
    if len(parts) != 4:
        return False
    for part in parts:
        if not part.isdigit() or (len(part) > 1 and part[0] == "0"):
            return False
        if not 0 <= int(part) <= 255:
            return False
    return True