"""The sample conversation catalog: the 100 threads supplied with the Trackaroo starter kit
(60 in dev/labelled/threads, 40 in dev/unlabelled/threads). Synthetic test data.

Only ``threads/`` directories are read; the ``labels/`` directory (ground truth) is never opened, so
expected outputs cannot reach the cockpit. Everything is served masked. The cockpit can process
only these conversations, never arbitrary text, which also bounds use of the free LLM quota.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

from ..models.thread import Thread
from ..normalize import normalize_phone
from .masking import mask_phone, mask_text

_HERE = Path(__file__).resolve()


def _dirs() -> list[tuple[str, Path]]:
    env = os.getenv("DEMO_THREADS_DIR")
    roots = [Path(env)] if env else [_HERE.parents[2] / "demo_threads", _HERE.parents[3] / "dev"]
    for root in roots:
        lab, unl = root / "labelled" / "threads", root / "unlabelled" / "threads"
        if lab.is_dir() or unl.is_dir():
            return [("development", lab), ("exploratory", unl)]
    return []


@dataclass(frozen=True)
class CatalogEntry:
    thread: Thread
    collection: str  # "development" (labelled set) | "exploratory" (unlabelled set)


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, CatalogEntry]:
    out: dict[str, CatalogEntry] = {}
    for collection, d in _dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.json")):
            t = Thread.model_validate_json(f.read_text(encoding="utf-8"))
            out[t.thread_id] = CatalogEntry(t, collection)
    return out


def get_thread(thread_id: str) -> Optional[CatalogEntry]:
    return load_catalog().get(thread_id)


def masked_view(t: Thread, meta: dict) -> dict:
    labels: dict[str, str] = {}
    msgs = []
    for m in sorted(t.messages, key=lambda m: m.ts):
        p = normalize_phone(m.phone) or ""
        if p and p not in labels:
            labels[p] = chr(ord("A") + len(labels))
        msgs.append({"id": m.id, "channel": m.channel, "sender": m.sender, "type": m.type,
                     "ts": m.ts.isoformat(), "text": mask_text(m.text),
                     "number": f"Number {labels[p]} · {mask_phone(p)}" if p else "Number not given"})
    return {"thread_id": t.thread_id, "now": t.now.isoformat(), "dealership": t.dealership,
            "messages": msgs, **meta}


def masked_thread(entry: CatalogEntry) -> dict:
    return masked_view(entry.thread, {"collection": entry.collection})


def preview_of(t: Thread) -> tuple[str, str]:
    customer = [m for m in sorted(t.messages, key=lambda m: m.ts) if m.sender == "customer"]
    last = customer[-1] if customer else t.messages[-1]
    meaningful = [m for m in customer if len(m.text.strip()) >= 12] or customer or list(t.messages)
    return mask_text(meaningful[0].text)[:140], last.ts.isoformat()
