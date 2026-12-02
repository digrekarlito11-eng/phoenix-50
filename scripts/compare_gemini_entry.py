"""Compare deux tailles de sélection sur un instantané Binance, sans envoyer d'ordre."""

import json
import logging
from dataclasses import replace

from src.binance_client import BinanceSpotClient
from src.brain import PhoenixBrain
from src.config import load_config
from src.intel_gatherer import collect_intel_snapshot
from src.market_data import collect_market_snapshot
from src.market_scanner import scan_binance_spot_market
from src.risk_guard import RiskGuard
from src.state_manager import StateManager


class CandidateFirstBrain(PhoenixBrain):
    def _build_system_prompt(self, state, intellect=None):
        return super()._build_system_prompt(state, intellect) + (
            "\nAvant de décider, identifie la meilleure paire parmi les candidates et évalue sa propre "
            "structure technique (15m, 1h, 4h), son volume et son spread. Traite le Fear & Greed "
            "comme un contexte, jamais comme un veto automatique. Si aucun achat n'est justifié, "
            "nomme la meilleure paire et explique le signal concret qui invalide son entrée. "
            "Un HOLD reste valide et aucun achat n'est imposé. Garde les règles de risque existantes."
        )


def main():
    logging.disable(logging.CRITICAL)
    stage = "configuration"
    try:
        config = replace(
            load_config(),
            trading_mode="DRY_RUN",
            binance_api_key="",
            binance_api_secret="",
            gemini_web_api_key="",
            gemini_web_search_enabled=False,
            scanner_top_n=10,
        )
        if not config.gemini_api_key:
            print("Configuration Gemini manquante.")
            return 1

        stage = "lecture du portefeuille simulé"
        manager = StateManager(config.data_dir, config.initial_capital_usd)
        state = manager.load_state()
        if state.get("trading_mode") != "DRY_RUN":
            print("Le portefeuille de référence doit provenir de la simulation.")
            return 1
        trades = manager.load_trades()
        memory = manager.load_memory()
        intellect = manager.load_intellect()

        stage = "marché Binance"
        client = BinanceSpotClient(config)
        scan = scan_binance_spot_market(client, config, state["positions"])
        symbols = scan["selected_symbols"] or list(config.whitelist_symbols)
        snapshot = collect_market_snapshot(client, config, symbols)
        shortlist = list(dict.fromkeys([*symbols[:6], *state["positions"]]))
        print(json.dumps({
            "mode": config.trading_mode,
            "scan_utc": scan["scanned_at_utc"],
            "total_filtered": scan["stats"]["liquid_filtered"],
            "symbols": symbols,
            "fear_and_greed": snapshot["fear_and_greed"],
        }, ensure_ascii=False), flush=True)

        stage = "contexte des deux décisions"
        intel = collect_intel_snapshot(config, symbols, intellect.get("last_intel_summary"))
        guard = RiskGuard(config)
        failures = 0
        for label, allowed in (("six paires", shortlist), ("dix paires", symbols)):
            stage = f"Gemini ({label})"
            try:
                variant_market = {**snapshot, "assets": {s: snapshot["assets"][s] for s in allowed}}
                positioning = intel.get("trader_positioning") or {}
                variant_intel = {
                    **intel, "trader_positioning": {s: positioning[s] for s in allowed if s in positioning}
                }
                decision, usage = CandidateFirstBrain(config).decide(
                    state, variant_market, memory, variant_intel, intellect
                )
                stage = f"garde-fou et exécution simulée ({label})"
                min_notional = 0.0
                if decision.action != "HOLD" and (
                    decision.symbol in allowed or decision.symbol in state["positions"]
                ):
                    min_notional = client.get_symbol_filters(decision.symbol)["min_notional"]
                verdict = guard.evaluate(
                    decision, state, trades, min_notional,
                    allowed_symbols=allowed, market_snapshot=variant_market,
                )
                result = {
                    "variante": label,
                    "candidats": allowed,
                    "proposition": decision.action,
                    "paire": decision.symbol,
                    "confiance": decision.confidence,
                    "raison": decision.reasoning,
                    "garde_fou": verdict.reason,
                    "tokens": usage.total_tokens,
                }
                if verdict.approved and decision.action == "BUY":
                    order = client.place_market_buy(decision.symbol, verdict.adjusted_usdt_amount)
                    result["achat_simulé"] = {
                        "montant_usdt": order["cost"],
                        "prix": order["price"],
                        "frais_usdt": order["fee_usd"],
                    }
                print(json.dumps(result, ensure_ascii=False), flush=True)
            except Exception as exc:
                code = getattr(exc, "code", None)
                print(json.dumps({
                    "variante": label,
                    "étape": stage,
                    "erreur": type(exc).__name__,
                    "statut_http": code if isinstance(code, int) else None,
                }, ensure_ascii=False), flush=True)
                failures += 1
        return int(bool(failures))
    except Exception as exc:
        print(f"Échec à l'étape {stage} ({type(exc).__name__}).", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
