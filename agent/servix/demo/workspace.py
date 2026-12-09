"""Per-workspace conversation store for the cockpit (prototype; in memory by design).

* A workspace is identified by an opaque id the browser generates and sends as
  ``X-Servix-Workspace``. It isolates one visitor's conversations from another's on the public
  demo. There is no sign-in by design.
* Starts EMPTY. Only sample conversations the person explicitly chooses from the starter kit are
  stored, each labelled as an assignment-provided sample. Nothing is seeded.
* Bounded: at most ``max_workspaces`` workspaces (least recently used evicted) and
  ``max_conversations`` per workspace. Lost on restart; not shared across replicas.
* Handover and sales follow-up status are cockpit-side state only: nothing external is notified,
  and both are lost when the server restarts.
"""
from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Optional

from ..models.thread import Thread
from .views import now_iso

WORKSPACE_ID = re.compile(r"^[A-Za-z0-9\-]{16,64}$")


@dataclass
class Conversation:
    id: str
    thread: Thread
    meta: dict[str, Any]  # source: "sample"; channel_label; created_at
    record: Optional[dict[str, Any]] = None
    handover: dict[str, Any] = field(default_factory=lambda: {"status": "with_ai", "at": None, "note": None})
    sales: dict[str, Any] = field(default_factory=lambda: {"status": "new", "at": None, "history": []})


class Workspace:
    def __init__(self, max_conversations: int) -> None:
        self.max = max_conversations
        self.items: "OrderedDict[str, Conversation]" = OrderedDict()

    def add(self, conv: Conversation) -> Conversation:
        self.items[conv.id] = conv
        while len(self.items) > self.max:
            self.items.popitem(last=False)
        return conv

    def get(self, cid: str) -> Optional[Conversation]:
        return self.items.get(cid)

    def remove(self, cid: str) -> bool:
        return self.items.pop(cid, None) is not None

    def all(self) -> list[Conversation]:
        return list(self.items.values())

    def set_handover(self, cid: str, take: bool, note: Optional[str]) -> Optional[Conversation]:
        conv = self.items.get(cid)
        if conv is None or conv.record is None:
            return None
        conv.handover = ({"status": "with_human", "at": now_iso(), "note": (note or "")[:280] or None}
                         if take else {"status": "with_ai", "at": now_iso(), "note": None})
        return conv

    def set_sales_status(self, cid: str, status: str) -> Optional[Conversation]:
        """Advisor-set follow-up status of a sales opportunity (bounded history). The caller checks a lead exists."""
        conv = self.items.get(cid)
        if conv is None or conv.record is None:
            return None
        at = now_iso()
        history = (conv.sales.get("history", []) + [{"status": status, "at": at}])[-SALES_HISTORY:]
        conv.sales = {"status": status, "at": at, "history": history}
        return conv


SALES_HISTORY = 10


class WorkspaceStore:
    def __init__(self, max_workspaces: int = 200, max_conversations: int = 100) -> None:
        self.max_workspaces = max_workspaces
        self.max_conversations = max_conversations
        self._ws: "OrderedDict[str, Workspace]" = OrderedDict()

    def get(self, ws_id: str) -> Workspace:
        ws = self._ws.pop(ws_id, None) or Workspace(self.max_conversations)
        self._ws[ws_id] = ws  # most recently used last
        while len(self._ws) > self.max_workspaces:
            self._ws.popitem(last=False)
        return ws

    def __len__(self) -> int:
        return len(self._ws)
