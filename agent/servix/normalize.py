"""Normalisation and validation of identifiers (phones, registration numbers) plus log masking."""
from __future__ import annotations

import re

_PHONE_STRIP = re.compile(r"[\s\-().]")
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")

# Indian RTO state / UT codes. Restricting the first two letters keeps the free-text extractor from
# matching arbitrary letter+digit runs.
STATE_CODES = frozenset(
    "AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY "
    "RJ SK TN TR TS UK UP WB".split())

_REG_CANONICAL = re.compile(r"^([A-Z]{2})(\d{1,2})([A-Z]{0,3})(\d{1,4})$")
_REG_BH = re.compile(r"^\d{2}BH\d{4}[A-Z]{1,2}$")  # Bharat-series plates
# Free-text form: "KA05MH1234", "KA 05 MH 1234", "ka-05-mh-1234", "MH12 FZ 2674".
_REG_IN_TEXT = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]{2})[\s\-]?(\d{1,2})[\s\-]?([A-Za-z]{0,3})[\s\-]?(\d{4})(?![A-Za-z0-9])")


def normalize_phone(raw: str) -> str | None:
    """Return E.164 form or None if the value is not a plausible phone number."""
    if not raw:
        return None
    s = _PHONE_STRIP.sub("", raw.strip())
    if s.startswith("00"):
        s = "+" + s[2:]
    if not s.startswith("+"):
        s = "+" + s
    return s if _E164.match(s) else None


def normalize_reg(raw: str | None) -> str | None:
    """Uppercase, no spaces or dashes. Returns None if the result is not a plausible plate."""
    if not raw:
        return None
    s = re.sub(r"[\s\-]", "", raw).upper()
    if _REG_BH.match(s):
        return s
    m = _REG_CANONICAL.match(s)
    if not m or m.group(1) not in STATE_CODES:
        return None
    return s


def extract_regs(text: str) -> list[str]:
    """All plausible registration numbers mentioned in free text, normalised, in order, de-duplicated."""
    found: list[str] = []
    for m in _REG_IN_TEXT.finditer(text):
        state = m.group(1).upper()
        if state not in STATE_CODES:
            continue
        reg = normalize_reg("".join(m.groups()))
        if reg and reg not in found:
            found.append(reg)
    return found


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "-"
    return "•" * max(0, len(phone) - 4) + phone[-4:]


def mask_reg(reg: str | None) -> str:
    if not reg:
        return "-"
    return reg[:4] + "•" * max(0, len(reg) - 6) + reg[-2:]
