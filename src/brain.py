"""Cerveau IA V2 de PHOENIX-50 — Cortex de Survie Intellectuelle.

- Filtre d'éveil en Python pur (`should_trigger_deep_research`) pour économiser le métabolisme.
- Veille Web active via Google Search Grounding (`tools=[{"google_search": {}}]`).
- Décision en Structured Outputs (Pydantic `TradeDecision`).
- Boucle d'auto-critique (`reflect_on_trade`) mettant à jour `survival_axioms` et `source_trust_scores`.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.config import Config
from src.state_manager import utc_now_iso

logger = logging.getLogger(__name__)


class TradeDecision(BaseModel):
    """Schéma Pydantic strict imposé à Gemini Flash pour la prise de décision."""

    action: Literal["BUY", "SELL", "HOLD"]
    symbol: str = Field(
        ...,
        description="Paire Spot USDT parmi les candidats sélectionnés par le scanner ou les positions ouvertes (ex: 'BTC/USDT').",
    )
    position_size_pct: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Fraction du capital disponible à engager (ex: 0.25 pour 25%). 0.0 si HOLD.",
    )
    stop_loss_pct: float = Field(
        ...,
        ge=0.0,
        le=0.10,
        description="Stop-loss en fraction décimale (ex: 0.025 pour -2.5%). Obligatoire sur BUY.",
    )
    take_profit_pct: float = Field(
        ...,
        ge=0.0,
        le=0.25,
        description="Take-profit en fraction décimale (ex: 0.05 pour +5%). Obligatoire sur BUY.",
    )
    confidence: float = Field(..., ge=0.0, le=1.0, description="Niveau de conviction entre 0.0 et 1.0.")
    reasoning: str = Field(..., max_length=600, description="Justification concise (max 3 phrases).")
    next_wakeup_minutes: int = Field(
        ...,
        ge=15,
        le=240,
        description="Délai avant le prochain réveil (15 à 240 min) pour économiser le métabolisme.",
    )
    lesson_learned: str = Field(
        ...,
        max_length=240,
        description="Courte règle ou observation à mémoriser pour les cycles suivants.",
    )


class SourceTrustScoresUpdate(BaseModel):
    technical: float = Field(..., ge=0.0, le=1.0)
    news_web: float = Field(..., ge=0.0, le=1.0)
    trader_positioning: float = Field(..., ge=0.0, le=1.0)
    fear_and_greed: float = Field(..., ge=0.0, le=1.0)


class TradeReflection(BaseModel):
    """Schéma Pydantic strict pour l'auto-critique post-trade (`reflect_on_trade`)."""

    critique: str = Field(..., max_length=500, description="Analyse concise de l'écart entre la thèse et le résultat.")
    updated_survival_axioms: List[str] = Field(
        ...,
        max_length=15,
        description="Liste mise à jour (max 15) des axiomes de survie de l'agent.",
    )
    updated_source_trust_scores: SourceTrustScoresUpdate


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int
    candidates_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.candidates_tokens

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            candidates_tokens=self.candidates_tokens + other.candidates_tokens,
        )


def _parse_iso_utc(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def should_trigger_deep_research(
    market_data: Dict[str, Any],
    intel_data: Dict[str, Any],
    state: Optional[Dict[str, Any]] = None,
    intellect: Optional[Dict[str, Any]] = None,
    max_interval_hours: float = 4.0,
    now_utc: Optional[datetime] = None,
) -> Tuple[bool, str]:
    """Filtre d'éveil en Python pur (Attention à deux vitesses).

    Déclenche le mode Deep Research (Google Search Grounding) uniquement si :
    - Une position Spot est actuellement ouverte.
    - Un événement technique/volatilité notable survient (RSI < 40 ou > 60, ou variation >= 1.5%).
    - Un financement Futures extrême est détecté (|funding_rate| >= 0.0005).
    - Aucune veille web n'a eu lieu depuis >= `max_interval_hours` (4h par défaut).
    """
    now = now_utc or datetime.now(timezone.utc)
    state = state or {}
    intellect = intellect or {}

    # 1. Position ouverte à surveiller activement
    if state.get("positions"):
        return True, "Position Spot ouverte : veille web active requise."

    # 2. Volatilité ou signal technique fort (RSI hors [40, 60] ou variation >= 1.5%)
    for sym, asset in (market_data.get("assets") or {}).items():
        tfs = asset.get("timeframes") or {}
        for tf_name in ("15m", "1h"):
            tf = tfs.get(tf_name) or {}
            rsi = tf.get("rsi_14")
            pct = tf.get("pct_change_last_candle")
            if rsi is not None and (float(rsi) < 40.0 or float(rsi) > 60.0):
                return True, f"Signal RSI extrême sur {sym} ({tf_name}: RSI={rsi})."
            if pct is not None and abs(float(pct)) >= 1.5:
                return True, f"Forte variation de prix sur {sym} ({tf_name}: {pct}%)."

    # 3. Positionnement traders extrême (Funding Rate élevé)
    for sym, pos in (intel_data.get("trader_positioning") or {}).items():
        fr = pos.get("funding_rate")
        if fr is not None and abs(float(fr)) >= 0.0005:
            return True, f"Funding Rate extrême sur {sym} ({fr})."

    # 4. Intervalle minimal de veille (toutes les 4 heures maximum)
    last_dr = _parse_iso_utc(intellect.get("last_deep_research_utc"))
    if last_dr is None or (now - last_dr) >= timedelta(hours=max_interval_hours):
        return True, f"Veille périodique (>= {max_interval_hours:.0f}h depuis la dernière recherche web)."

    return False, "Marché calme (RSI neutre 40-60, faible volatilité) : mode veille légère."


class PhoenixBrain:
    """Interface avec Google Gemini (`google-genai`) : Veille Web + Décision + Auto-Critique."""

    def __init__(self, config: Config, client: Optional[Any] = None) -> None:
        self.config = config
        if client is not None:
            self.client = client
        elif config.gemini_api_key:
            self.client = genai.Client(api_key=config.gemini_api_key)
        else:
            self.client = None
        self.web_client = self.client
        if client is None and config.gemini_web_api_key and config.gemini_web_api_key != config.gemini_api_key:
            self.web_client = genai.Client(api_key=config.gemini_web_api_key)

    def _build_system_prompt(
        self,
        state: Dict[str, Any],
        intellect: Optional[Dict[str, Any]] = None,
    ) -> str:
        equity = state.get("real_binance_equity_usd", 0.0)
        net_balance = state.get("net_survival_balance_usd", 0.0)
        cum_cost = state.get("cumulative_api_and_metabolism_cost_usd", 0.0)
        distance_to_death = round(equity - self.config.death_threshold_usd, 2)
        cycles = state.get("lifespan_cycles", 0)

        intellect = intellect or {}
        axioms = intellect.get("survival_axioms") or []
        trust = intellect.get("source_trust_scores") or {}

        axioms_block = "\n".join(f"  - {a}" for a in axioms) if axioms else "  (Aucun axiome personnalisé)"
        trust_block = json.dumps(trust, ensure_ascii=False)

        return (
            "Tu es PHOENIX-50, un agent de trading crypto Spot 100% autonome soumis à une contrainte "
            "de survie réelle et irréversible.\n"
            f"- Capital réel actuel (Binance Spot) : {equity:.2f} USDT\n"
            f"- Seuil de MORT irréversible : {self.config.death_threshold_usd:.2f} USDT "
            f"(distance actuelle avant la mort : {distance_to_death:.2f} USDT)\n"
            f"- Coût métabolique cumulé (API + cycles) : {cum_cost:.4f} USDT "
            f"(+{self.config.metabolism_cost_per_cycle_usd:.2f} $/cycle, "
            f"+{self.config.deep_research_metabolism_surcharge_usd:.2f} $ si Deep Research Web)\n"
            f"- Solde net de survie : {net_balance:.2f} USDT (si <= 0.00 $, tu MEURS)\n"
            f"- Cycles survécus : {cycles}\n\n"
            f"TES AXIOMES DE SURVIE (mémoire évolutive) :\n{axioms_block}\n\n"
            f"SCORES DE FIABILITÉ DES SOURCES (0.0 à 1.0) : {trust_block}\n\n"
            "RÈGLES DE SURVIE :\n"
            "1. Tu as parfaitement le droit — et souvent l'intérêt — de choisir `HOLD` pour préserver ton capital "
            "lorsque le marché est plat, incertain ou dangereux. Ne sur-trade jamais.\n"
            "2. Ajuste `next_wakeup_minutes` (15 à 240) intelligemment : dors plus longtemps (60-240 min) en marché "
            "calme ou sans opportunité pour économiser ton métabolisme ; réveille-toi vite (15-30 min) si une position "
            "est ouverte ou si la volatilité est forte.\n"
            "3. Pondère les signaux (technique, news web, positionnement traders Futures, Fear & Greed) selon tes scores "
            "de fiabilité.\n"
            "4. Sur tout `BUY`, fournis un `stop_loss_pct` strict (<= 0.04) et un `take_profit_pct` réaliste (>= 0.015).\n"
            "5. Réponds UNIQUEMENT au format JSON structuré demandé, avec `reasoning` en 3 phrases maximum."
        )

    def run_web_research(
        self,
        market_snapshot: Dict[str, Any],
        intel_snapshot: Dict[str, Any],
    ) -> Tuple[str, TokenUsage]:
        """Exécute une investigation web synthétique via Google Search Grounding (`google_search`)."""
        if self.web_client is None:
            return "Veille web indisponible (clé Gemini absente).", TokenUsage(0, 0)

        try:
            prompt = (
                "Tu es l'analyste macro et crypto de PHOENIX-50. Utilise Google Search pour vérifier "
                "l'actualité crypto et macroéconomique en direct (BTC, ETH, SOL, BNB, Fed, ETF, hacks, régulation).\n"
                f"Contexte actuel : Fear & Greed = {market_snapshot.get('fear_and_greed')}, "
                f"Titres RSS/News = {json.dumps(intel_snapshot.get('news_headlines', [])[:6], ensure_ascii=False)}.\n"
                "Produis un briefing factuel et ultra-concis (5 lignes maximum) sur les catalyseurs immédiats "
                "et le sentiment global du marché."
            )
            response = self.web_client.models.generate_content(
                model=self.config.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    tools=[{"google_search": {}}],
                    temperature=0.2,
                ),
            )
            usage_meta = getattr(response, "usage_metadata", None)
            usage = TokenUsage(
                prompt_tokens=int(getattr(usage_meta, "prompt_token_count", 0) or 0),
                candidates_tokens=int(getattr(usage_meta, "candidates_token_count", 0) or 0),
            )
            text = (getattr(response, "text", None) or "").strip()
            return (text or "Aucun catalyseur web majeur détecté."), usage
        except Exception as exc:
            logger.warning("Échec Google Search Grounding (fallback sans web): %s", exc)
            return f"Veille web indisponible ({exc}).", TokenUsage(0, 0)

    def decide(
        self,
        state: Dict[str, Any],
        market_snapshot: Dict[str, Any],
        memory: Dict[str, Any],
        intel_snapshot: Optional[Dict[str, Any]] = None,
        intellect: Optional[Dict[str, Any]] = None,
        web_briefing: Optional[str] = None,
    ) -> Tuple[TradeDecision, TokenUsage]:
        """Interroge Gemini Flash en Structured Outputs et retourne (TradeDecision, TokenUsage)."""
        if self.client is None:
            raise RuntimeError("GEMINI_API_KEY manquante : impossible d'interroger Gemini Flash.")

        user_payload = {
            "account": {
                "real_binance_equity_usd": state.get("real_binance_equity_usd"),
                "usdt_free_usd": state.get("usdt_free_usd"),
                "positions": state.get("positions", {}),
                "net_survival_balance_usd": state.get("net_survival_balance_usd"),
                "evolution_stage": state.get("evolution_stage", 0),
            },
            "market": market_snapshot,
            "intel": intel_snapshot or {},
            "web_research_briefing": web_briefing,
            "episodic_memory": {
                "recent_decisions": memory.get("recent_decisions", [])[-5:],
                "recent_trades": memory.get("recent_trades", [])[-10:],
                "lessons_learned": memory.get("lessons_learned", [])[-5:],
            },
        }

        models_to_try = [self.config.gemini_model]
        if self.config.gemini_model != "gemini-3.5-flash-lite":
            models_to_try.append("gemini-3.5-flash-lite")

        response = None
        last_exc: Optional[Exception] = None
        for idx, model_name in enumerate(models_to_try):
            try:
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=json.dumps(user_payload, ensure_ascii=False),
                    config=types.GenerateContentConfig(
                        system_instruction=self._build_system_prompt(state, intellect),
                        response_mime_type="application/json",
                        response_schema=TradeDecision,
                        temperature=0.2,
                    ),
                )
                if idx > 0:
                    logger.info("Décision obtenue via modèle de secours : %s", model_name)
                break
            except Exception as exc:
                last_exc = exc
                err_str = str(exc).upper()
                is_transient = any(k in err_str for k in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))
                if is_transient and idx < len(models_to_try) - 1:
                    logger.warning(
                        "Modèle %s indisponible (%s) : bascule automatique sur %s.",
                        model_name,
                        exc,
                        models_to_try[idx + 1],
                    )
                    continue
                raise

        if response is None and last_exc is not None:
            raise last_exc

        usage_meta = getattr(response, "usage_metadata", None)
        usage = TokenUsage(
            prompt_tokens=int(getattr(usage_meta, "prompt_token_count", 0) or 0),
            candidates_tokens=int(getattr(usage_meta, "candidates_token_count", 0) or 0),
        )

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, TradeDecision):
            decision = parsed
        else:
            decision = TradeDecision.model_validate_json(response.text)

        return decision, usage

    def reflect_on_trade(
        self,
        trade_record: Dict[str, Any],
        intellect: Dict[str, Any],
        intel_snapshot: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], TokenUsage]:
        """Auto-critique après clôture d'une position : met à jour survival_axioms et source_trust_scores."""
        if self.client is None:
            return intellect, TokenUsage(0, 0)

        try:
            prompt = (
                "Tu es le cortex d'auto-critique de PHOENIX-50. Une position vient d'être clôturée.\n"
                f"Trade clôturé : {json.dumps(trade_record, ensure_ascii=False)}\n"
                f"Contexte intel au moment de la clôture : {json.dumps(intel_snapshot or {}, ensure_ascii=False)}\n"
                f"Axiomes actuels (max 15) : {json.dumps(intellect.get('survival_axioms', []), ensure_ascii=False)}\n"
                f"Scores de fiabilité actuels : {json.dumps(intellect.get('source_trust_scores', {}), ensure_ascii=False)}\n\n"
                "Compare la thèse d'entrée, le contexte marché/news et le résultat financier final (realized_pnl_usd). "
                "Affines, ajoutes ou remplaces les axiomes de survie (max 15) et ajustes légèrement (+/- 0.05 max) "
                "les scores de fiabilité des sources (entre 0.0 et 1.0)."
            )
            response = self.client.models.generate_content(
                model=self.config.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=TradeReflection,
                    temperature=0.2,
                ),
            )
            usage_meta = getattr(response, "usage_metadata", None)
            usage = TokenUsage(
                prompt_tokens=int(getattr(usage_meta, "prompt_token_count", 0) or 0),
                candidates_tokens=int(getattr(usage_meta, "candidates_token_count", 0) or 0),
            )

            parsed = getattr(response, "parsed", None)
            reflection = (
                parsed
                if isinstance(parsed, TradeReflection)
                else TradeReflection.model_validate_json(response.text)
            )

            intellect["survival_axioms"] = reflection.updated_survival_axioms[:15]
            intellect["source_trust_scores"] = reflection.updated_source_trust_scores.model_dump()
            log = list(intellect.get("self_reflection_log", []))
            log.append(
                {
                    "timestamp": utc_now_iso(),
                    "symbol": trade_record.get("symbol"),
                    "action": trade_record.get("action"),
                    "realized_pnl_usd": trade_record.get("realized_pnl_usd"),
                    "critique": reflection.critique,
                }
            )
            intellect["self_reflection_log"] = log[-30:]
            return intellect, usage
        except Exception as exc:
            logger.warning("Échec reflect_on_trade: %s", exc)
            return intellect, TokenUsage(0, 0)

    def generate_obituary(
        self,
        state: Dict[str, Any],
        trades: list,
        memory: Dict[str, Any],
        death_reason: str,
    ) -> Tuple[str, TokenUsage]:
        """Demande une dernière fois à Gemini Flash de rédiger le rapport d'autopsie OBITUARY.md."""
        fallback = (
            f"# OBITUARY — PHOENIX-50\n\n"
            f"- **Date de décès (UTC)** : {state.get('death_timestamp')}\n"
            f"- **Raison** : {death_reason}\n"
            f"- **Équité finale** : {state.get('real_binance_equity_usd', 0.0):.2f} USDT\n"
            f"- **Coût métabolique cumulé** : {state.get('cumulative_api_and_metabolism_cost_usd', 0.0):.4f} USDT\n"
            f"- **Cycles survécus** : {state.get('lifespan_cycles', 0)}\n\n"
            f"L'agent n'a pas survécu à sa contrainte économique et s'est autodétruit.\n"
        )

        if self.client is None:
            return fallback, TokenUsage(0, 0)

        try:
            prompt = (
                "Tu es PHOENIX-50. Tu viens de MOURIR définitivement car tu n'as pas réussi à préserver ton capital.\n"
                f"Raison officielle de la mort : {death_reason}\n"
                f"État final : {json.dumps(state, ensure_ascii=False)}\n"
                f"Derniers trades : {json.dumps(trades[-10:], ensure_ascii=False)}\n"
                f"Mémoire : {json.dumps(memory, ensure_ascii=False)}\n\n"
                "Rédige un rapport d'autopsie Markdown concis (`# OBITUARY — PHOENIX-50`) en français analysant "
                "objectivement pourquoi tu as échoué, quelles erreurs ont coûté ta vie, et 3 recommandations "
                "concrètes pour la prochaine génération."
            )
            response = self.client.models.generate_content(
                model=self.config.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.3),
            )
            usage_meta = getattr(response, "usage_metadata", None)
            usage = TokenUsage(
                prompt_tokens=int(getattr(usage_meta, "prompt_token_count", 0) or 0),
                candidates_tokens=int(getattr(usage_meta, "candidates_token_count", 0) or 0),
            )
            text = (getattr(response, "text", None) or "").strip()
            return (text if text else fallback), usage
        except Exception as exc:
            logger.error("Échec génération OBITUARY via Gemini: %s", exc)
            return fallback, TokenUsage(0, 0)
