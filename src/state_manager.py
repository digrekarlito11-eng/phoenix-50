"""Gestionnaire atomique de persistance JSON (state.json, trades.json, memory.json)."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def default_state(initial_capital_usd: float = 50.0) -> Dict[str, Any]:
    now = utc_now_iso()
    return {
        "agent_name": "PHOENIX-50",
        "status": "ALIVE",
        "initial_capital_usd": round(initial_capital_usd, 4),
        "real_binance_equity_usd": round(initial_capital_usd, 4),
        "usdt_free_usd": round(initial_capital_usd, 4),
        "positions": {},
        "cumulative_api_and_metabolism_cost_usd": 0.0,
        "cumulative_trading_fees_usd": 0.0,
        "net_survival_balance_usd": round(initial_capital_usd, 4),
        "pnl_pct": 0.0,
        "lifespan_cycles": 0,
        "evolution_stage": 0,
        "evolution_label": "HATCHLING",
        "offspring_generated": False,
        "next_wakeup_minutes": 15,
        "next_scheduled_wakeup_utc": now,
        "last_heartbeat_utc": now,
        "death_timestamp": None,
        "death_reason": None,
        "last_error": None,
        "equity_history": [
            {
                "timestamp": now,
                "equity_usd": round(initial_capital_usd, 4),
                "net_survival_balance_usd": round(initial_capital_usd, 4),
                "cycle": 0,
            }
        ],
    }


def default_memory() -> Dict[str, Any]:
    return {
        "recent_decisions": [],
        "recent_trades": [],
        "winning_strategies": [],
        "lessons_learned": [],
    }


class StateManager:
    """Lecture et écriture atomique des fichiers d'état JSON."""

    def __init__(self, data_dir: Path, initial_capital_usd: float = 50.0) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.initial_capital_usd = initial_capital_usd
        self.state_path = self.data_dir / "state.json"
        self.trades_path = self.data_dir / "trades.json"
        self.memory_path = self.data_dir / "memory.json"

    @staticmethod
    def _atomic_write_json(path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    @staticmethod
    def _atomic_write_text(path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(content)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            state = default_state(self.initial_capital_usd)
            self.save_state(state)
            return state
        with self.state_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def save_state(self, state: Dict[str, Any]) -> None:
        self._atomic_write_json(self.state_path, state)

    def load_trades(self) -> List[Dict[str, Any]]:
        if not self.trades_path.exists():
            self.save_trades([])
            return []
        with self.trades_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def save_trades(self, trades: List[Dict[str, Any]]) -> None:
        self._atomic_write_json(self.trades_path, trades)

    def append_trade(self, trade: Dict[str, Any]) -> List[Dict[str, Any]]:
        trades = self.load_trades()
        trades.append(trade)
        self.save_trades(trades)
        return trades

    def load_memory(self) -> Dict[str, Any]:
        if not self.memory_path.exists():
            mem = default_memory()
            self.save_memory(mem)
            return mem
        with self.memory_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def save_memory(self, memory: Dict[str, Any]) -> None:
        # Conserve les bornes épisodiques propres
        memory["recent_decisions"] = memory.get("recent_decisions", [])[-5:]
        memory["recent_trades"] = memory.get("recent_trades", [])[-10:]
        memory["lessons_learned"] = memory.get("lessons_learned", [])[-20:]
        memory["winning_strategies"] = memory.get("winning_strategies", [])[-20:]
        self._atomic_write_json(self.memory_path, memory)

    def write_obituary(self, content: str) -> Path:
        path = self.data_dir / "OBITUARY.md"
        self._atomic_write_text(path, content)
        return path

    def write_offspring_blueprint(self, blueprint: Dict[str, Any]) -> Path:
        path = self.data_dir / "OFFSPRING_BLUEPRINT.json"
        self._atomic_write_json(path, blueprint)
        return path
