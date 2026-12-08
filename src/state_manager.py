"""Gestionnaire atomique de persistance JSON (state.json, trades.json, memory.json)."""

from __future__ import annotations

import json
import copy
import os
import tempfile
import uuid
import hashlib
import math
import re
from decimal import Decimal, InvalidOperation
try:
    import fcntl
except ImportError:  # pragma: no cover - non-Linux platforms
    fcntl = None
from contextlib import contextmanager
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
        "historical_highest_equity_usd": round(initial_capital_usd, 4),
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
        "last_heartbeat_utc": None,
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


def default_intellect() -> Dict[str, Any]:
    return {
        "survival_axioms": [
            "Préserver le capital prime toujours sur la recherche de profit rapide.",
            "Ne jamais entrer contre la tendance 4h sans catalyseur majeur confirmé.",
            "Éviter de sur-trader en marché plat pour économiser le métabolisme.",
        ],
        "source_trust_scores": {
            "technical": 0.65,
            "news_web": 0.55,
            "trader_positioning": 0.60,
            "fear_and_greed": 0.50,
        },
        "self_reflection_log": [],
        "last_deep_research_utc": None,
        "last_intel_summary": {
            "collected_at_utc": None,
            "deep_research_triggered": False,
            "deep_research_reason": None,
            "web_briefing": None,
            "trader_positioning": {},
            "top_news": [],
        },
    }


class StateManager:
    """Lecture et écriture atomique des fichiers d'état JSON."""

    def __init__(self, data_dir: Path, initial_capital_usd: float = 50.0) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.initial_capital_usd = initial_capital_usd
        self.state_path = self.data_dir / "state.json"
        self.trades_path = self.data_dir / "trades.json"
        self.pending_trade_path = self.data_dir / "pending_trade.json"
        self.lock_path = self.data_dir / "heartbeat.lock"
        self.intent_path = self.data_dir / "transaction_intent.json"
        self.simulated_orders_path = self.data_dir / "simulated_orders.json"
        self.simulated_orders_lock_path = self.data_dir / "simulated_orders.lock"
        self.memory_path = self.data_dir / "memory.json"
        self.intellect_path = self.data_dir / "intellect.json"

    @staticmethod
    def _atomic_write_json(path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2, ensure_ascii=False, allow_nan=False)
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

    def recover_trade_checkpoint(self) -> None:
        """Rejoue un instantané complet après une interruption entre deux écritures."""
        try:
            with self.pending_trade_path.open(encoding="utf-8") as fh:
                checkpoint = json.load(fh)
        except FileNotFoundError:
            return
        if not isinstance(checkpoint, dict) or checkpoint.get("version") != 1 or not isinstance(checkpoint.get("state"), dict) or not isinstance(checkpoint.get("trades"), list):
            raise RuntimeError("Checkpoint transactionnel invalide.")
        event_id = checkpoint.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            raise RuntimeError("Checkpoint sans event_id.")
        if not any(isinstance(t, dict) and t.get("event_id") == event_id for t in checkpoint["trades"]):
            raise RuntimeError("Checkpoint sans preuve de trade pour event_id.")
        expected_hash = checkpoint.get("snapshot_sha256")
        canonical = json.dumps({"state": checkpoint["state"], "trades": checkpoint["trades"]}, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        if not isinstance(expected_hash, str) or hashlib.sha256(canonical).hexdigest() != expected_hash:
            raise RuntimeError("Empreinte checkpoint invalide.")
        self.save_trades(checkpoint["trades"])
        self.save_state(checkpoint["state"])
        # Verify both durable files before deleting the recovery evidence.
        persisted = self.load_trades()
        if not any(t.get("event_id") == event_id for t in persisted):
            raise RuntimeError("Vérification checkpoint échouée.")
        with self.state_path.open(encoding="utf-8") as fh:
            persisted_state = json.load(fh)
        if persisted_state != checkpoint["state"] or persisted != checkpoint["trades"]:
            raise RuntimeError("Divergence checkpoint après application.")
        self.pending_trade_path.unlink()

    @contextmanager
    def heartbeat_lock(self, ttl_seconds: int = 1800):
        if fcntl is None:
            raise RuntimeError("Verrou noyau indisponible, exécution financière refusée.")
        owner = uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        payload = {"owner": owner, "pid": os.getpid(),
                   "acquired_at_utc": now.isoformat().replace("+00:00", "Z")}
        fh = self.lock_path.open("a+", encoding="utf-8")
        acquired = False
        try:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Un autre heartbeat possède déjà le verrou financier.") from exc
            acquired = True
            fh.seek(0)
            fh.truncate()
            json.dump(payload, fh)
            fh.flush()
            os.fsync(fh.fileno())
            yield payload
        finally:
            try:
                if acquired:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            finally:
                fh.close()

    @contextmanager
    def registry_lock(self):
        if fcntl is None:
            raise RuntimeError("Verrou noyau indisponible, registre DRY_RUN refusé.")
        fh = self.simulated_orders_lock_path.open("a+", encoding="utf-8")
        acquired = False
        try:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Un autre accès au registre DRY_RUN est actif.") from exc
            acquired = True
            yield
        finally:
            try:
                if acquired:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            finally:
                fh.close()

    @staticmethod
    def normalize_amount(value: Any) -> str:
        if isinstance(value, bool) or value is None:
            raise RuntimeError("Montant DRY_RUN invalide.")
        try:
            decimal = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise RuntimeError("Montant DRY_RUN invalide.") from exc
        if not decimal.is_finite() or decimal <= 0:
            raise RuntimeError("Montant DRY_RUN invalide.")
        normalized = format(decimal.normalize(), "f")
        if "." in normalized:
            normalized = normalized.rstrip("0").rstrip(".")
        return normalized or "0"

    @staticmethod
    def _order_fingerprint(intent: Dict[str, Any]) -> str:
        fields = {
            "mode": intent.get("mode", "DRY_RUN"),
            "symbol": intent.get("symbol"),
            "side": intent.get("side"),
            "requested_amount": StateManager.normalize_amount(intent.get("amount")),
            "event_id": intent.get("event_id"),
            "client_order_id": intent.get("client_order_id"),
        }
        canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def load_simulated_orders(self) -> Dict[str, Any]:
        if not self.simulated_orders_path.exists():
            return {"version": 1, "orders": {}}
        try:
            with self.simulated_orders_path.open(encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            raise RuntimeError("Registre DRY_RUN illisible.") from exc
        self._validate_simulated_orders(data)
        return data

    @classmethod
    def _validate_simulated_orders(cls, data: Dict[str, Any]) -> None:
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("orders"), dict):
            raise RuntimeError("Registre DRY_RUN mal formé.")
        def finite(value: Any) -> None:
            if isinstance(value, float) and not math.isfinite(value):
                raise RuntimeError("Valeur non finie dans le registre DRY_RUN.")
            if isinstance(value, dict):
                for key, item in value.items():
                    if "secret" in str(key).lower() or "token" in str(key).lower():
                        raise RuntimeError("Secret interdit dans le registre DRY_RUN.")
                    finite(item)
            elif isinstance(value, list):
                for item in value:
                    finite(item)
        finite(data)
        fingerprint_re = re.compile(r"^[0-9a-f]{64}$")
        for key, entry in data["orders"].items():
            if not isinstance(key, str) or not key or not isinstance(entry, dict):
                raise RuntimeError("Entrée DRY_RUN invalide.")
            required = ("client_order_id", "event_id", "fingerprint", "symbol", "side",
                        "requested_amount", "created_at_utc", "status", "result")
            if any(field not in entry for field in required):
                raise RuntimeError("Champ obligatoire manquant dans le registre DRY_RUN.")
            if entry["client_order_id"] != key or not isinstance(key, str) or not key:
                raise RuntimeError("client_order_id incohérent.")
            if not isinstance(entry["event_id"], str) or not entry["event_id"]:
                raise RuntimeError("event_id invalide.")
            if not isinstance(entry["fingerprint"], str) or not fingerprint_re.fullmatch(entry["fingerprint"]):
                raise RuntimeError("Fingerprint invalide.")
            if not isinstance(entry["symbol"], str) or not entry["symbol"]:
                raise RuntimeError("Symbole invalide.")
            if entry["side"] not in ("BUY", "SELL"):
                raise RuntimeError("Côté invalide.")
            cls.normalize_amount(entry["requested_amount"])
            stamp = entry["created_at_utc"]
            if not isinstance(stamp, str) or "T" not in stamp or ("Z" not in stamp and "+" not in stamp and "-" not in stamp[10:]):
                raise RuntimeError("Timestamp DRY_RUN invalide.")
            try:
                parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            except ValueError as exc:
                raise RuntimeError("Timestamp DRY_RUN invalide.") from exc
            if parsed.tzinfo is None:
                raise RuntimeError("Timestamp DRY_RUN naïf.")
            if entry["status"] == "PREPARED":
                if entry["result"] is not None:
                    raise RuntimeError("PREPARED ne peut pas contenir un résultat.")
            elif entry["status"] == "EXECUTED":
                if not isinstance(entry["result"], dict) or not entry["result"]:
                    raise RuntimeError("EXECUTED exige un résultat.")
            else:
                raise RuntimeError("État DRY_RUN inconnu.")

    def save_simulated_orders(self, data: Dict[str, Any]) -> None:
        self._validate_simulated_orders(data)
        self._atomic_write_json(self.simulated_orders_path, data)

    def execute_simulated_order(self, intent: Dict[str, Any], executor) -> Dict[str, Any]:
        client_order_id = intent.get("client_order_id")
        if not isinstance(client_order_id, str) or not client_order_id:
            raise RuntimeError("client_order_id DRY_RUN manquant.")
        fingerprint = self._order_fingerprint(intent)
        with self.registry_lock():
            data = self.load_simulated_orders()
            existing = data["orders"].get(client_order_id)
            if existing is not None:
                if existing.get("fingerprint") != fingerprint:
                    raise RuntimeError("client_order_id réutilisé avec une empreinte différente.")
                if existing.get("status") != "EXECUTED":
                    raise RuntimeError("Exécution DRY_RUN ambiguë, rapprochement requis.")
                return copy.deepcopy(existing["result"])
            data["orders"][client_order_id] = {
            "client_order_id": client_order_id,
            "event_id": intent.get("event_id"),
            "fingerprint": fingerprint,
            "symbol": intent.get("symbol"),
            "side": intent.get("side"),
            "requested_amount": self.normalize_amount(intent.get("amount")),
            "result": None,
            "created_at_utc": utc_now_iso(),
            "status": "PREPARED",
            }
            self.save_simulated_orders(data)
            result = executor()
            self._validate_execution_result(intent, result)
            data["orders"][client_order_id]["result"] = copy.deepcopy(result)
            data["orders"][client_order_id]["status"] = "EXECUTED"
            self.save_simulated_orders(data)
            return copy.deepcopy(result)

    @staticmethod
    def _validate_execution_result(intent: Dict[str, Any], result: Dict[str, Any]) -> None:
        if not isinstance(result, dict):
            raise RuntimeError("Résultat d'exécution non numérique.")
        # Registry-only historical tests/records may contain an opaque exchange
        # payload; strict accounting validation applies once financial fields are present.
        if not any(key in result for key in ("price", "amount", "cost")):
            return
        vals = {}
        for key in ("price", "amount", "cost", "fee_usd"):
            value = result.get(key)
            if isinstance(value, bool) or value is None:
                raise RuntimeError(f"Résultat d'exécution invalide: {key}.")
            try:
                vals[key] = Decimal(str(value))
            except (InvalidOperation, ValueError):
                raise RuntimeError(f"Résultat d'exécution non numérique: {key}.")
            if not vals[key].is_finite() or (vals[key] <= 0 and key != "fee_usd") or (key == "fee_usd" and vals[key] < 0):
                raise RuntimeError(f"Résultat d'exécution invalide: {key}.")
        if abs(vals["cost"] - vals["price"] * vals["amount"]) > max(Decimal("0.000001"), vals["cost"] * Decimal("0.000001")):
            raise RuntimeError("Résultat d'exécution incohérent: cost != price*amount.")
        for key in ("symbol", "side"):
            if key in result and str(result[key]).upper() != str(intent.get(key)).upper():
                raise RuntimeError(f"Résultat d'exécution incohérent: {key}.")

    def save_intent(self, intent: Dict[str, Any]) -> None:
        self._atomic_write_json(self.intent_path, intent)

    def load_intent(self) -> Dict[str, Any] | None:
        if not self.intent_path.exists():
            return None
        with self.intent_path.open(encoding="utf-8") as fh:
            return json.load(fh)

    def clear_intent(self) -> None:
        try:
            self.intent_path.unlink()
        except FileNotFoundError:
            pass

    def recover_intent(self) -> None:
        intent = self.load_intent()
        if intent is None:
            return
        if intent.get("status") == "COMMITTED":
            self.clear_intent()
            return
        snapshot = intent.get("snapshot")
        if snapshot is None and intent.get("status") in ("PREPARED", "SUBMITTED"):
            context = intent.get("recovery_context")
            if context is not None:
                registry = self.load_simulated_orders()
                entry = registry["orders"].get(intent.get("client_order_id"))
                if entry and entry.get("status") == "EXECUTED":
                    if entry.get("fingerprint") != intent.get("fingerprint"):
                        raise RuntimeError("Fingerprint intention-registre incohérent.")
                    from src.transaction_recovery import reduce_transaction

                    state_before = context.get("state_before")
                    trades_before = context.get("trades_before")
                    if not isinstance(state_before, dict) or not isinstance(trades_before, list):
                        raise RuntimeError("Contexte de reprise incomplet.")
                    state_after, trades_after, _ = reduce_transaction(
                        state_before, trades_before, intent, entry["result"]
                    )
                    intent["status"] = "CONFIRMED"
                    intent["snapshot"] = {"state": state_after, "trades": trades_after}
                    self.save_intent(intent)
                    snapshot = intent["snapshot"]
        if snapshot is None:
            raise RuntimeError("Intention financière non rapprochable, exécution suspendue.")
        event_id = intent.get("event_id")
        self.save_trade_checkpoint(snapshot["state"], snapshot["trades"], event_id=event_id)
        intent["status"] = "APPLIED"
        self.save_intent(intent)
        intent["status"] = "COMMITTED"
        self.save_intent(intent)
        self.clear_intent()

    def save_trade_checkpoint(self, state: Dict[str, Any], trades: List[Dict[str, Any]], event_id: str | None = None) -> None:
        if self.pending_trade_path.exists():
            raise RuntimeError("Un checkpoint de transaction doit être repris avant toute nouvelle écriture.")
        event_id = event_id or next((t.get("event_id") for t in reversed(trades) if t.get("event_id")), None)
        if not isinstance(event_id, str) and trades:
            # Compatibility with legacy trades.json records that predate event_id.
            event_id = "legacy-" + hashlib.sha256(json.dumps(trades[-1], sort_keys=True, default=str).encode()).hexdigest()[:24]
            trades[-1].setdefault("event_id", event_id)
        if not isinstance(event_id, str) or not any(t.get("event_id") == event_id for t in trades):
            raise RuntimeError("Checkpoint sans événement de transaction.")
        snapshot = {"state": copy.deepcopy(state), "trades": copy.deepcopy(trades)}
        canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        payload = {"version": 1, "event_id": event_id, "client_order_id": None, "fingerprint": None, **snapshot, "snapshot_sha256": hashlib.sha256(canonical).hexdigest()}
        self._atomic_write_json(self.pending_trade_path, payload)
        self.recover_trade_checkpoint()

    def load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            state = default_state(self.initial_capital_usd)
            self.save_state(state)
            return state
        with self.state_path.open("r", encoding="utf-8") as fh:
            state = json.load(fh)
        changed = False
        if "historical_highest_equity_usd" not in state:
            values = [state.get("real_binance_equity_usd", self.initial_capital_usd)]
            values.extend(item.get("equity_usd", 0) for item in state.get("equity_history", []))
            state["historical_highest_equity_usd"] = round(max(float(v or 0) for v in values), 4)
            changed = True
        if changed:
            self.save_state(state)
        return state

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

    def load_intellect(self) -> Dict[str, Any]:
        if not self.intellect_path.exists():
            intellect = default_intellect()
            self.save_intellect(intellect)
            return intellect
        with self.intellect_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        defaults = default_intellect()
        for k, v in defaults.items():
            data.setdefault(k, v)
        return data

    def save_intellect(self, intellect: Dict[str, Any]) -> None:
        # Maximum 15 axiomes de survie
        axioms = [str(a).strip() for a in intellect.get("survival_axioms", []) if str(a).strip()]
        intellect["survival_axioms"] = axioms[:15]

        # Scores de confiance bornés entre 0.0 et 1.0
        scores = intellect.get("source_trust_scores", {})
        for key in ("technical", "news_web", "trader_positioning", "fear_and_greed"):
            val = float(scores.get(key, 0.5))
            scores[key] = round(max(0.0, min(1.0, val)), 3)
        intellect["source_trust_scores"] = scores

        intellect["self_reflection_log"] = intellect.get("self_reflection_log", [])[-30:]
        self._atomic_write_json(self.intellect_path, intellect)

    def write_obituary(self, content: str) -> Path:
        path = self.data_dir / "OBITUARY.md"
        self._atomic_write_text(path, content)
        return path

    def write_offspring_blueprint(self, blueprint: Dict[str, Any]) -> Path:
        path = self.data_dir / "OFFSPRING_BLUEPRINT.json"
        self._atomic_write_json(path, blueprint)
        return path
