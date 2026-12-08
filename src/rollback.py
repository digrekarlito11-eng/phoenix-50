"""Signed-by-hash local rollback for DRY_RUN state snapshots."""
from __future__ import annotations
import hashlib, json, copy
from pathlib import Path

def _digest(state, trades):
    raw=json.dumps({"state":state,"trades":trades},sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()

def save_snapshot(path: Path, state: dict, trades: list) -> str:
    payload={"version":1,"mode":"DRY_RUN","state":copy.deepcopy(state),"trades":copy.deepcopy(trades)}
    payload["sha256"]=_digest(payload["state"],payload["trades"])
    path.write_text(json.dumps(payload,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    return payload["sha256"]

def restore_snapshot(path: Path) -> tuple[dict,list]:
    payload=json.loads(path.read_text(encoding="utf-8"))
    if payload.get("version") != 1 or payload.get("mode") != "DRY_RUN": raise RuntimeError("Snapshot rollback invalide.")
    if payload.get("sha256") != _digest(payload.get("state"),payload.get("trades")): raise RuntimeError("Empreinte rollback invalide.")
    if not isinstance(payload.get("state"),dict) or not isinstance(payload.get("trades"),list): raise RuntimeError("Snapshot rollback incomplet.")
    return copy.deepcopy(payload["state"]), copy.deepcopy(payload["trades"])
