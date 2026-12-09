"""Masking for everything the public cockpit API returns.

Masking happens on the server, so raw phone numbers never reach a browser. Registration numbers
are partially masked (state + district + last two characters stay readable for the advisor).
The SAME masking is applied to message text, ticket fields and evidence quotes, so an evidence
quote still appears verbatim inside the (masked) message it came from.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from ..normalize import STATE_CODES

_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s\-]{8,14}\d(?!\w)")
_PLATE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2})[\s\-]?(\d{1,2})[\s\-]?([A-Za-z]{0,3})[\s\-]?(\d{4})(?![A-Za-z0-9])")


def mask_phone(phone: Optional[str]) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return f"••••••{digits[-4:]}" if len(digits) >= 4 else "••••"


def mask_reg(reg: Optional[str]) -> Optional[str]:
    if not reg:
        return reg
    r = re.sub(r"[\s\-]", "", reg).upper()
    return f"{r[:4]}••{r[-2:]}" if len(r) > 6 else "••••"


def mask_text(text: str) -> str:
    def plate(m: re.Match) -> str:
        if m.group(1).upper() not in STATE_CODES:
            return m.group(0)
        return mask_reg("".join(m.groups())) or m.group(0)

    def phone(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return mask_phone(digits) if len(digits) >= 10 else m.group(0)

    return _PHONE.sub(phone, _PLATE.sub(plate, text))


def mask_ticket(ticket: dict[str, Any]) -> dict[str, Any]:
    t = {**ticket, "vehicle": {**ticket["vehicle"], "reg_number": mask_reg(ticket["vehicle"]["reg_number"])}}
    t["sales_lead"] = {**ticket["sales_lead"], "evidence": [mask_text(q) for q in ticket["sales_lead"]["evidence"]]}
    return t
