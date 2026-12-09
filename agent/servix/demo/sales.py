"""Sales opportunities for the cockpit: turns a detected lead into a structured follow-up card.

Cockpit metadata only (POST /process and the ticket schema are untouched). Rules:

* An opportunity exists only when the ticket itself carries a verified lead (the pipeline already
  requires an exact customer quote). The service request is never changed by it.
* Everything shown is traceable: preferences are EXACT phrases from the customer's own messages,
  each with its message id and time; vehicle and customer come from the ticket (dealership records
  or the customer's words). Nothing is translated, guessed or filled in.
* Category-specific next steps never state stock, prices, offers, discounts, exchange values or
  warranty terms: the starter kit has no such data.
* The follow-up status is set only by advisors through the cockpit API. Message text can never
  change it (customer messages are untrusted input).
* Status lives in the bounded in-memory workspace: lost when the server restarts. Nobody is notified.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

IST = timezone(timedelta(hours=5, minutes=30))

CATEGORY = {"new_car": "New car", "exchange": "Vehicle exchange", "accessories": "Accessories",
            "extended_warranty": "Extended warranty"}
STATUS = {"new": "New", "reviewed": "Reviewed", "follow_up": "Follow-up requested", "qualified": "Qualified",
          "not_qualified": "Not qualified"}
NOTICE = {
    "new": "Moved back to New in this Servix workspace.",
    "reviewed": "Marked as reviewed in this Servix workspace.",
    "follow_up": "Follow-up requested in this Servix workspace. No external salesperson was notified.",
    "qualified": "Marked as qualified in this Servix workspace. This records your assessment only, not a sale.",
    "not_qualified": "Marked as not qualified in this Servix workspace.",
}
KEPT = "Kept until the Servix server restarts."

MODELS = ("glanza", "innova", "crysta", "fortuner", "hyryder", "urban cruiser", "nexon", "punch", "harrier", "safari",
          "tiago", "tigor", "altroz", "curvv", "creta", "venue", "verna", "i20", "i10", "exter", "alcazar", "tucson",
          "seltos", "sonet", "carens", "swift", "dzire", "baleno", "brezza", "ertiga", "xl6", "fronx", "grand vitara",
          "wagon r", "alto", "xuv700", "xuv 700", "xuv300", "xuv 3xo", "scorpio", "thar", "bolero", "honda city", "amaze",
          "elevate", "hector", "astor", "zs ev", "kushaq", "slavia", "virtus", "taigun", "magnite", "kiger")
MODEL_RE = re.compile(r"\b(" + "|".join(re.escape(m) for m in MODELS) + r")\b(?:\s+(ev|amt|cng|at|hybrid|electric))?",
                      re.IGNORECASE)

# (label, pattern). Matches are shown exactly as the customer wrote them.
NEW_CAR = [
    ("Transmission", re.compile(r"\b(automatic|amt|manual|cvt|dct)\b", re.IGNORECASE)),
    ("Fuel", re.compile(r"\b(ev|electric|cng|hybrid)\b", re.IGNORECASE)),
    ("Body type", re.compile(r"\b(\d\s?-?\s?seater|suv|sedan|hatchback|mpv)\b", re.IGNORECASE)),
    ("Size", re.compile(r"\b(chhoti|choti|small|compact|badi|bigger|big)\b", re.IGNORECASE)),
    ("Usage", re.compile(r"\b(city|highway|office|commute|daily use|long drives?)\b", re.IGNORECASE)),
    # Only an explicit "for my X" / "X ke liye": a relative merely mentioned ("husband se puch ke") is not who it is for.
    ("For", re.compile(r"\bfor (?:my )?(?:wife|husband|mother|mom|father|dad|parents|family|daughter|son)\b|"
                       r"\b(?:wife|husband|mummy|mom|papa|beti|beta|bhai|family)\s+(?:ke|ki)\s+liye\b", re.IGNORECASE)),
    ("Budget", re.compile(r"(?:₹|\brs\.?|\binr)\s?\d[\d,.]*\s?(?:lakh|lac|l|k)?\b|\b\d+(?:\.\d+)?\s?(?:lakh|lac)\b",
                          re.IGNORECASE)),
    ("Asked about", re.compile(r"\b(test drive|on-road|on road|price|scheme|offers?|discount|options|quote)\b", re.IGNORECASE)),
]
EXCHANGE = [("Asked about", re.compile(r"kitna mil(?:ega| jata(?: hai)?)|kitna doge|\bexchange(?: value| price| offer)?\b|"
                                       r"\btrade[- ]?in\b|\bresale\b|\bvaluation\b|\bbadal(?: du| dena| lena)?\b", re.IGNORECASE))]
ACCESSORY_RE = re.compile(r"\b(dash ?cams?|seat covers?|reverse camera|rear camera|parking sensors?|music system|infotainment|"
                          r"alloy wheels|alloys|floor mats?|mud ?flaps?|roof rails?|body cover|car cover|fog lamps?|spoiler|"
                          r"android auto|carplay|ambient light\w*|sun ?film|wiper blades?)\b|रिवर्स कैमरा|म्यूज़िक सिस्टम|"
                          r"म्यूजिक सिस्टम|सीट कवर|डैशकैम", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(199\d|20[0-2]\d)\b")
ODO_RE = re.compile(r"\b\d{1,3}(?:[.,]\d{1,3})?\s?k\b(?:\s?kms?)?|\b\d{1,3}(?:[.,]\d{1,3})?\s?(?:lakh|lac)\b(?=\s*(?:km|kms|chal|cross|run|done|driven))|"
                    r"\b\d{2,3},?\d{3}\s?(?:km|kms|kilomet\w*)\b", re.IGNORECASE)


def _fmt(ts: str) -> str:
    d = datetime.fromisoformat(ts).astimezone(IST)
    return f"{d.day} {d.strftime('%b %Y')}, {d.strftime('%I:%M %p').lstrip('0').lower()} IST"


def _find(patterns: list[tuple[str, re.Pattern]], msgs: list[dict]) -> list[dict]:
    out, seen = [], set()
    for m in msgs:
        for label, rx in patterns:
            for hit in rx.finditer(m["text"]):
                value = hit.group(0).strip()
                key = (label, value.lower())
                if key not in seen:
                    seen.add(key)
                    out.append({"label": label, "value": value, "message_id": m["id"], "ts": m["ts"]})
    return out


def _vehicle_facts(customer_msgs: list[dict]) -> list[dict]:
    return _find([("Model year", YEAR_RE), ("Kilometres", ODO_RE)], customer_msgs)


def _join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _clean_model(value: str) -> str:
    return " ".join(w.upper() if w.lower() in ("ev", "amt", "cng", "at") else w for w in value.split())


def build_opportunity(record: dict, thread: dict, state: dict) -> Optional[dict[str, Any]]:
    t = record["ticket"]
    lead = t["sales_lead"]
    if not lead["is_lead"] or lead["interest"] not in CATEGORY:
        return None
    cat = lead["interest"]
    msgs = sorted(thread["messages"], key=lambda m: m["ts"])
    by_id = {m["id"]: m for m in msgs}
    customer_msgs = [m for m in msgs if m["sender"] == "customer"]
    ev = next((e for e in record.get("evidence", []) if e["key"] == "sales_lead"), None)
    quotes = [s for s in (ev or {}).get("sources", []) if s["sender"] == "customer" and s["message_id"] in by_id
              and s["quote"] in by_id[s["message_id"]]["text"]]
    if not quotes:  # verified quotes only; the ticket's evidence strings are the fallback (already verified upstream)
        quotes = [{"message_id": None, "ts": None, "sender": "customer", "quote": q} for q in lead.get("evidence", [])]
    lead_msgs = [by_id[q["message_id"]] for q in quotes if q.get("message_id") in by_id]

    vev = next((e for e in record.get("evidence", []) if e["key"] == "vehicle"), None)
    model = t["vehicle"].get("model")
    vehicle = {"value": model, "reg": t["vehicle"].get("reg_number"),
               "basis": (vev or {}).get("basis", "stated")} if model else None
    facts = _vehicle_facts(customer_msgs)
    contact = sorted({m["number"].split(" · ")[-1] for m in customer_msgs if " · " in m.get("number", "")})

    prefs: list[dict] = []
    missing: list[str] = []
    if cat == "new_car":
        own = (model or "").lower().split()[-1:] if model else []
        models = [{"label": "Model mentioned", "value": _clean_model(h.group(0)), "message_id": m["id"], "ts": m["ts"]}
                  for m in lead_msgs for h in MODEL_RE.finditer(m["text"])
                  if not (own and h.group(1).lower() == own[0] and not h.group(2))]
        prefs = models + _find(NEW_CAR, lead_msgs)
        have = {p["label"] for p in prefs}
        missing = [n for lbl, n in (("Budget", "budget"), ("Transmission", "transmission"), ("Fuel", "fuel type"),
                                    ("Body type", "body type"), ("Usage", "how the car will be used"))
                   if lbl not in have and not (lbl == "Body type" and "Size" in have)]
        if not models:
            missing.append("models they have in mind")
        step = ("Ask a sales representative to call the customer, understand what they need and discuss suitable "
                "models the dealership actually has.")
        caution = "Servix has no stock, price or offer information. Do not promise a model, price or discount from this card."
    elif cat == "exchange":
        prefs = _find(EXCHANGE, lead_msgs)
        have = {f["label"] for f in facts}
        missing = (["the car's model"] if not model else []) + [n for lbl, n in (("Model year", "model year"),
                                                                              ("Kilometres", "kilometres driven")) if lbl not in have]
        missing.append("condition (needs an inspection)")
        step = f"Arrange a valuation of the customer's {model or 'current car'} before discussing any exchange price."
        caution = "Servix does not estimate exchange values."
    elif cat == "accessories":
        items = _find([("Item", ACCESSORY_RE)], lead_msgs)
        prefs = items
        names = _join([i["value"] for i in items]) or "the requested accessories"
        missing = (["the car's model"] if not model else []) + ([] if any(f["label"] == "Model year" for f in facts)
                                                                 else ["model year (for compatibility)"])
        step = (f"Check that {names} fit the customer's {model or 'car'}, then share price and availability.")
        caution = "Servix has no accessory catalogue, prices or stock. Verify compatibility before quoting."
    else:  # extended_warranty
        have = {f["label"] for f in facts}
        missing = (["the car's model"] if not model else []) + [n for lbl, n in (("Model year", "model year or purchase date"),
                                                                              ("Kilometres", "kilometres driven")) if lbl not in have]
        step = (f"Check whether the customer's {model or 'car'} is eligible for an extended warranty and what it would "
                "cover, then share the official terms.")
        caution = "Servix does not quote warranty prices, duration or benefits."

    status = state.get("status", "new")
    primary = quotes[0]
    opp = {
        "category": cat, "category_label": CATEGORY[cat],
        "status": status, "status_label": STATUS[status], "status_at": state.get("at"),
        "history": list(state.get("history", [])),
        "customer_id": t.get("customer_id"), "contact": contact,
        "vehicle": vehicle, "vehicle_facts": facts,
        "preferences": prefs, "missing": missing,
        "quote": primary, "quotes": quotes,
        "next_step": step, "caution": caution,
        "source": {"thread_id": record["thread_id"], "label": "Assignment sample conversation"},
        "service_request": t["intent"],
        "notice": f"{NOTICE[status]} {KEPT}" if status != "new" else None,
    }
    opp["summary"] = summary_text(opp)
    return opp


def summary_text(o: dict) -> str:
    """Plain-text handover for an advisor to paste into the dealership's own channels."""
    lines = [f"Sales follow-up: {o['category_label']}"]
    who = o["customer_id"] or "Not in dealership records"
    lines.append(f"Customer: {who}" + (f" (contact {', '.join(o['contact'])})" if o["contact"] else ""))
    if o["vehicle"]:
        basis = {"records": "dealership records", "stated": "customer's words"}.get(o["vehicle"]["basis"], "worked out by Servix")
        reg = f", {o['vehicle']['reg']}" if o["vehicle"].get("reg") else ""
        lines.append(f"Current vehicle: {o['vehicle']['value']}{reg} (from {basis})")
    else:
        lines.append("Current vehicle: not established")
    stated = o["preferences"] + o["vehicle_facts"]
    if stated:
        lines.append("What the customer said (exact words):")
        lines += [f'- {p["label"]}: "{p["value"]}"' for p in stated]
    q = o["quote"]
    when = f", {_fmt(q['ts'])}" if q.get("ts") else ""
    lines.append(f'Customer quote: "{q["quote"]}"{when}')
    if o["missing"]:
        lines.append("Not stated yet: " + ", ".join(o["missing"]))
    lines.append(f"Recommended follow-up: {o['next_step']}")
    lines.append(f"Note: {o['caution']}")
    lines.append(f"Source: Servix conversation {o['source']['thread_id']} (assignment sample). "
                 f"Status in Servix: {o['status_label']}. Servix has not contacted anyone.")
    return "\n".join(lines)
