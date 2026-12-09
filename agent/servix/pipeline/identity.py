"""Customer identification and vehicle selection.

Customer identity and vehicle identity are separate decisions:
* customer: phone lookups first (all distinct customer phones, concurrently), then registration
  numbers the customer typed, only if no phone resolved. Name search is NOT used automatically:
  names are ambiguous and a name match alone is not proof of identity.
* vehicle: must be one of the resolved customer's vehicles; chosen only when the thread makes the
  choice unambiguous. Unknown customers keep the plate they typed, with no invented model.
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Optional

from ..deadline import Deadline
from ..models.tools import Customer, CustomerVehicle
from ..models.trace import Trace
from ..tools.client import MockToolsClient
from ..tools.errors import InvalidToolArgument, ToolError
from .preprocess import PreparedThread

MAX_REG_LOOKUPS = 2


@dataclass
class IdentityResult:
    customer: Optional[Customer] = None
    method: Optional[str] = None  # "phone" | "reg"
    conflict: bool = False  # different phones resolved to different customers
    lookup_failed: bool = False  # at least one lookup exhausted its retries
    unverified: bool = False  # a phone we could not look up is not on the matched customer's record
    unresolved_regs: list[str] = field(default_factory=list)
    tried_regs: list[str] = field(default_factory=list)


async def resolve_identity(prepared: PreparedThread, tools: MockToolsClient, deadline: Deadline,
                           trace: Trace) -> IdentityResult:
    result = IdentityResult()

    phones = list(prepared.customer_phones)
    phone_hits, phone_failed = await _gather_lookups(
        [tools.lookup_by_phone(p, deadline=deadline, trace=trace) for p in phones], result)
    found = [c for c in phone_hits if c is not None]
    if found:
        # customer_phones is most-recent-first, so found[0] belongs to the latest number that resolved.
        result.customer = found[0]
        result.method = "phone"
        result.conflict = len({c.customer_id for c in found}) > 1
        # A number we could not look up might belong to someone else. It is consistent only if the
        # matched customer's own record lists it.
        known = set(result.customer.phones)
        failed_numbers = [p for p, failed in zip(phones, phone_failed) if failed]
        result.unverified = any(p not in known for p in failed_numbers)
        return result

    await lookup_regs(list(prepared.reg_mentions[:MAX_REG_LOOKUPS]), tools, deadline, trace, result)
    return result


async def lookup_regs(regs: list[str], tools: MockToolsClient, deadline: Deadline, trace: Trace,
                      result: IdentityResult) -> None:
    """Resolve the customer from plates the customer mentioned (only called when no phone matched)."""
    regs = [r for r in regs if r not in result.tried_regs][:MAX_REG_LOOKUPS]
    if not regs:
        return
    result.tried_regs.extend(regs)
    reg_hits, _ = await _gather_lookups([tools.lookup_by_reg(r, deadline=deadline, trace=trace) for r in regs], result)
    for reg, cust in zip(regs, reg_hits):
        if cust is not None and result.customer is None:
            result.customer, result.method = cust, "reg"
        elif cust is None:
            result.unresolved_regs.append(reg)
    if len({c.customer_id for c in reg_hits if c is not None}) > 1:
        result.conflict = True


async def _gather_lookups(coros: list, result: IdentityResult) -> tuple[list[Optional[Customer]], list[bool]]:
    if not coros:
        return [], []
    outcomes = await asyncio.gather(*coros, return_exceptions=True)
    hits: list[Optional[Customer]] = []
    failed: list[bool] = []
    for o in outcomes:
        if isinstance(o, InvalidToolArgument):
            hits.append(None)
            failed.append(False)
        elif isinstance(o, ToolError):
            result.lookup_failed = True
            hits.append(None)
            failed.append(True)
        elif isinstance(o, BaseException):
            raise o
        else:
            hits.append(o)
            failed.append(False)
    return hits, failed


@dataclass(frozen=True)
class VehicleChoice:
    model: Optional[str]
    reg_number: Optional[str]
    ambiguous: bool  # customer has several vehicles and the thread did not settle which one
    source: str  # "registry" | "text" | "none"


def model_keyword(model: str) -> str:
    """Distinctive token of a canonical model name: 'Kia Seltos' -> 'seltos',
    'Mahindra Scorpio-N' -> 'scorpio', 'Toyota Innova Crysta' -> 'innova'."""
    parts = model.split()
    token = parts[1] if len(parts) > 1 else parts[0]
    return token.split("-")[0].lower()


def select_vehicle(prepared: PreparedThread, customer: Optional[Customer]) -> VehicleChoice:
    if customer is None:
        reg = prepared.reg_mentions[0] if prepared.reg_mentions else None
        return VehicleChoice(model=None, reg_number=reg, ambiguous=False, source="text" if reg else "none")

    vehicles = customer.vehicles
    if not vehicles:
        return VehicleChoice(None, None, ambiguous=False, source="none")

    by_reg = {_plain(v.reg_number): v for v in vehicles}
    for reg in prepared.reg_mentions:
        if reg in by_reg:
            return _from_registry(by_reg[reg])

    if len(vehicles) == 1:
        return _from_registry(vehicles[0])

    text = " ".join(m.text for m in prepared.own_words).lower()
    mentioned = [v for v in vehicles if re.search(rf"\b{re.escape(model_keyword(v.model))}\b", text)]
    if len(mentioned) == 1:
        return _from_registry(mentioned[0])
    return VehicleChoice(None, None, ambiguous=True, source="none")


def _from_registry(v: CustomerVehicle) -> VehicleChoice:
    return VehicleChoice(model=v.model, reg_number=_plain(v.reg_number), ambiguous=False, source="registry")


def _plain(reg: str) -> str:
    return re.sub(r"[\s\-]", "", reg).upper()
