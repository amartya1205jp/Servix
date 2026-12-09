"""Trackaroo mock tool server. All state is in memory.

Env: FAILURE_RATE (0.15), MIN_DELAY_MS (1000), MAX_DELAY_MS (3000), SEED (optional), PORT (8081).
"""
import asyncio
import copy
import json
import os
import random
import re
from datetime import date as _date, datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Header, Query
from fastapi.responses import JSONResponse

DATA_DIR = Path(__file__).parent / "data"


class Config:
    def __init__(self):
        self.failure_rate = float(os.getenv("FAILURE_RATE", "0.15"))
        self.min_delay_ms = float(os.getenv("MIN_DELAY_MS", "1000"))
        self.max_delay_ms = float(os.getenv("MAX_DELAY_MS", "3000"))
        seed = os.getenv("SEED")
        self.rng = random.Random(int(seed)) if seed not in (None, "") else random.Random()


cfg = Config()
app = FastAPI(title="Trackaroo mock tools")

CUSTOMERS: list = []
SLOTS: dict = {}
TICKETS: list = []
IDEM: dict = {}  # idempotency key -> ticket dict
_counter = {"n": 0}


def load_state():
    global CUSTOMERS
    CUSTOMERS = json.loads((DATA_DIR / "customers.json").read_text(encoding="utf-8"))
    SLOTS.clear()
    for s in json.loads((DATA_DIR / "slots.json").read_text(encoding="utf-8")):
        SLOTS[s["slot_id"]] = s
    TICKETS.clear()
    IDEM.clear()
    _counter["n"] = 0


load_state()


def norm_reg(s: str) -> str:
    return re.sub(r"[\s\-]", "", s).upper()


def norm_phone(s: str) -> str:
    # '+' often arrives as a space after URL decoding
    s = re.sub(r"[\s\-]", "", s)
    return s if s.startswith("+") else "+" + s


async def delay_and_roll() -> bool:
    """Sleep, then return True if a failure should be injected."""
    lo, hi = cfg.min_delay_ms, max(cfg.max_delay_ms, cfg.min_delay_ms)
    d = cfg.rng.uniform(lo, hi) if hi > 0 else 0
    if d > 0:
        await asyncio.sleep(d / 1000.0)
    return cfg.rng.random() < cfg.failure_rate


def fail_503(reason="injected_failure"):
    return JSONResponse({"error": "service_unavailable", "reason": reason}, status_code=503)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/customer_lookup")
async def customer_lookup(phone: Optional[str] = None, reg_number: Optional[str] = None,
                          name: Optional[str] = None):
    if await delay_and_roll():
        return fail_503()
    if phone:
        p = norm_phone(phone)
        for c in CUSTOMERS:
            if p in c["phones"]:
                return c
        return JSONResponse({"error": "not_found"}, status_code=404)
    if reg_number:
        r = norm_reg(reg_number)
        for c in CUSTOMERS:
            if any(norm_reg(v["reg_number"]) == r for v in c["vehicles"]):
                return c
        return JSONResponse({"error": "not_found"}, status_code=404)
    if name:
        q = name.strip().lower()
        m = [c for c in CUSTOMERS if q and q in c["name"].lower()][:5]
        return {"matches": m}
    return JSONResponse({"error": "bad_request", "reason": "provide phone, reg_number or name"},
                        status_code=400)


def _slot_view(s):
    return {"slot_id": s["slot_id"], "date": s["date"], "window": s["window"],
            "available": s["booked"] < s["capacity"], "remaining": max(0, s["capacity"] - s["booked"])}


@app.get("/slot_availability")
async def slot_availability(date: str = Query(...), window: Optional[str] = None):
    if await delay_and_roll():
        return fail_503()
    try:
        d = _date.fromisoformat(date)
    except ValueError:
        return JSONResponse({"error": "bad_request", "reason": "date must be YYYY-MM-DD"}, status_code=400)
    if window is not None and window not in ("morning", "afternoon", "evening"):
        return JSONResponse({"error": "bad_request", "reason": "invalid window"}, status_code=400)
    matches = [s for s in SLOTS.values() if s["date"] == d.isoformat()
               and (window is None or s["window"] == window)]
    if not matches:
        if d.weekday() == 6:
            reason = "closed_sunday"
        else:
            reason = "out_of_range"
        return JSONResponse({"error": "no_slots", "reason": reason}, status_code=404)
    order = {"morning": 0, "afternoon": 1, "evening": 2}
    matches.sort(key=lambda s: order[s["window"]])
    views = [_slot_view(s) for s in matches]
    return views[0] if window else views


@app.post("/create_ticket")
async def create_ticket(body: dict, idempotency_key: Optional[str] = Header(None),
                        x_test_force_fail: Optional[str] = Header(None)):
    """x_test_force_fail: 'before' | 'after' forces an injected failure (test hook)."""
    inject = await delay_and_roll()
    mode = None
    if x_test_force_fail in ("before", "after"):
        inject, mode = True, x_test_force_fail
    elif inject:
        mode = "after" if cfg.rng.random() < 0.5 else "before"
    if inject and mode == "before":
        return fail_503("failed_before_commit")

    # --- commit section (no awaits: atomic) ---
    if idempotency_key and idempotency_key in IDEM:
        if inject:
            return fail_503("failed_after_commit")
        return {**IDEM[idempotency_key], "idempotent_replay": True}
    slot_id = body.get("slot_id")
    if slot_id:
        s = SLOTS.get(slot_id)
        if s is None:
            return JSONResponse({"error": "unknown_slot"}, status_code=404)
        if s["booked"] >= s["capacity"]:
            return JSONResponse({"error": "slot_full"}, status_code=409)
        s["booked"] += 1
    _counter["n"] += 1
    t = {"ticket_id": f"T{_counter['n']:05d}", "slot_id": slot_id, "status": "booked" if slot_id else "open"}
    TICKETS.append({**t, "thread_id": body.get("thread_id"), "customer_id": body.get("customer_id"),
                    "intent": body.get("intent"), "summary": body.get("summary"),
                    "escalate": body.get("escalate", False), "idempotency_key": idempotency_key,
                    "created_at": datetime.now(timezone.utc).isoformat()})
    if idempotency_key:
        IDEM[idempotency_key] = t
    if inject and mode == "after":
        return fail_503("failed_after_commit")
    return t


@app.get("/admin/tickets")
async def admin_tickets():
    return {"count": len(TICKETS), "tickets": copy.deepcopy(TICKETS)}


@app.post("/admin/reset")
async def admin_reset():
    load_state()
    return {"status": "reset", "slots": len(SLOTS)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8081")))
