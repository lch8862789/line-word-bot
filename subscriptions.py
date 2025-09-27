# subscriptions.py
# Simple JSON-based subscriber store (thread-safe) for LINE IDs (user/group/room).
import json
import threading
from pathlib import Path

_lock = threading.Lock()
_DB_PATH = Path(__file__).parent / "subscriptions.json"

def _load():
    if not _DB_PATH.exists():
        return {"ids": []}
    try:
        data = json.loads(_DB_PATH.read_text(encoding="utf-8"))
        if "ids" not in data or not isinstance(data["ids"], list):
            return {"ids": []}
        return data
    except Exception:
        return {"ids": []}

def _save(data):
    _DB_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def add(sub_id: str) -> bool:
    """Add an ID. Return True if newly added, False if already present."""
    if not sub_id:
        return False
    with _lock:
        data = _load()
        if sub_id in data["ids"]:
            return False
        data["ids"].append(sub_id)
        _save(data)
        return True

def remove(sub_id: str) -> bool:
    """Remove an ID. Return True if removed, False if not present."""
    with _lock:
        data = _load()
        try:
            data["ids"].remove(sub_id)
            _save(data)
            return True
        except ValueError:
            return False

def all_ids():
    with _lock:
        return list(_load().get("ids", []))

def is_subscribed(sub_id: str) -> bool:
    return sub_id in all_ids()

def handle_command(text: str, sub_id: str):
    """Return (handled: bool, reply_text: str|None) based on command.
    Commands:
      訂閱 -> add id
      退訂 -> remove id
    """
    if text is None:
        return False, None
    t = text.strip()
    if t == "訂閱":
        created = add(sub_id)
        if created:
            return True, "✅ 已訂閱：每天早上 9 點會推播給你"
        else:
            return True, "你已經訂閱過囉～"
    if t == "退訂":
        removed = remove(sub_id)
        if removed:
            return True, "🧹 已退訂：不再推播每日訊息"
        else:
            return True, "你目前沒有訂閱喔"
    return False, None
