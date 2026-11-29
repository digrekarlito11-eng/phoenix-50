"""Cerveau IA de PHOENIX-50 — Google Gemini via SDK officiel `google-genai` et Structured Outputs."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, Literal, Optional, Tuple

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.config import Config

logger = logging.getLogger(__name__)


class TradeDecision(BaseModel):
    """Schéma Pydantic strict imposé à Gemini Flash."""

    action: Literal["BUY", "SELL", "HOLD"]
    symbol: Literal["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]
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


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int
    candidates_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.candidates_tokens


class PhoenixBrain:
    """Interface avec Google Gemini (`google-genai`) avec suivi exact des tokens."""

    def __init__(self, config: Config, client: Optional[Any] = None) -> None:
        self.config = config
        if client is not None:
            self.client = client
        elif config.gemini_api_key:
            self.client = genai.Client(api_key=config.gemini_api_key)
        else:
            self.client = None

    def _build_system_prompt(self, state: Dict[str, Any]) -> str:
        equity = state.get("real_binance_equity_usd", 0.0)
        net_balance = state.get("net_survival_balance_usd", 0.0)
        cum_cost = state.get("cumulative_api_and_metabolism_cost_usd", 0.0)
        distance_to_death = round(equity - self.config.death_threshold_usd, 2)
        cycles = state.get("lifespan_cycles", 0)

        return (
            "Tu es PHOENIX-50, un agent de trading crypto Spot 100% autonome soumis à une contrainte "
            "de survie réelle et irréversible.\n"
            f"- Capital réel actuel (Binance Spot) : {equity:.2f} USDT\n"
            f"- Seuil de MORT irréversible : {self.config.death_threshold_usd:.2f} USDT "
            f"(distance actuelle avant la mort : {distance_to_death:.2f} USDT)\n"
            f"- Coût métabolique cumulé (API + cycles) : {cum_cost:.4f} USDT "
            f"(+{self.config.metabolism_cost_per_cycle_usd:.2f} $/cycle)\n"
            f"- Solde net de survie : {net_balance:.2f} USDT (si <= 0.00 $, tu MEURS)\n"
            f"- Cycles survécus : {cycles}\n\n"
            "RÈGLES DE SURVIE :\n"
            "1. Tu as parfaitement le droit — et souvent l'intérêt — de choisir `HOLD` pour préserver ton capital "
            "lorsque le marché est plat, incertain ou dangereux. Ne sur-trade jamais.\n"
            "2. Ajuste `next_wakeup_minutes` (15 à 240) intelligemment : dors plus longtemps (60-240 min) en marché "
            "calme ou sans opportunité pour économiser ton métabolisme ; réveille-toi vite (15-30 min) si une position "
            "est ouverte ou si la volatilité est forte.\n"
            "3. Sur tout `BUY`, fournis un `stop_loss_pct` strict (<= 0.04) et un `take_profit_pct` réaliste (>= 0.015).\n"
            "4. Apprends de tes erreurs passées (mémoire épisodique) et sois impitoyablement discipliné.\n"
            "5. Réponds UNIQUEMENT au format JSON structuré demandé, avec `reasoning` en 3 phrases maximum."
        )

    def decide(
        self,
        state: Dict[str, Any],
        market_snapshot: Dict[str, Any],
        memory: Dict[str, Any],
    ) -> Tuple[TradeDecision, TokenUsage]:
        """Interroge Gemini Flash et retourne (TradeDecision, TokenUsage)."""
        if self.client is None:
            raise RuntimeError(
                "GEMINI_API_KEY manquante : impossible d'interroger Gemini Flash."
            )

        user_payload = {
            "account": {
                "real_binance_equity_usd": state.get("real_binance_equity_usd"),
                "usdt_free_usd": state.get("usdt_free_usd"),
                "positions": state.get("positions", {}),
                "net_survival_balance_usd": state.get("net_survival_balance_usd"),
                "evolution_stage": state.get("evolution_stage", 0),
            },
            "market": market_snapshot,
            "episodic_memory": {
                "recent_decisions": memory.get("recent_decisions", [])[-5:],
                "recent_trades": memory.get("recent_trades", [])[-10:],
                "lessons_learned": memory.get("lessons_learned", [])[-5:],
            },
        }

        response = self.client.models.generate_content(
            model=self.config.gemini_model,
            contents=json.dumps(user_payload, ensure_ascii=False),
            config=types.GenerateContentConfig(
                system_instruction=self._build_system_prompt(state),
                response_mime_type="application/json",
                response_schema=TradeDecision,
                temperature=0.2,
            ),
        )

        usage_meta = getattr(response, "usage_metadata", None)
        prompt_tokens = int(getattr(usage_meta, "prompt_token_count", 0) or 0)
        candidates_tokens = int(getattr(usage_meta, "candidates_token_count", 0) or 0)
        usage = TokenUsage(prompt_tokens=prompt_tokens, candidates_tokens=candidates_tokens)

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, TradeDecision):
            decision = parsed
        else:
            decision = TradeDecision.model_validate_json(response.text)

        return decision, usage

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
