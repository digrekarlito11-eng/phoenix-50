"""Configuration centralisée et constantes non négociables de PHOENIX-50."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Tuple

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"


PAPER_FEE_RATE = 0.001


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


@dataclass(frozen=True)
class Config:
    """Configuration immuable chargée depuis les variables d'environnement."""

    # Mode de sécurité : DRY_RUN par défaut (aucun ordre réel), LIVE pour argent réel
    trading_mode: str = field(
        default_factory=lambda: os.getenv("TRADING_MODE", "DRY_RUN").strip().upper()
    )

    # Identifiants API Binance (Spot uniquement, JAMAIS de retrait)
    binance_api_key: str = field(
        default_factory=lambda: os.getenv("BINANCE_API_KEY", "").strip()
    )
    binance_api_secret: str = field(
        default_factory=lambda: os.getenv("BINANCE_API_SECRET", "").strip()
    )
    binance_proxy_url: str = field(
        default_factory=lambda: os.getenv("BINANCE_PROXY_URL", "").strip()
    )

    # Identifiants & modèle Google Gemini
    gemini_api_key: str = field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip()
    )
    gemini_web_api_key: str = field(
        default_factory=lambda: os.getenv("GEMINI_WEB_API_KEY", "").strip()
    )
    gemini_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    )

    gemini_web_search_enabled: bool = field(
        default_factory=lambda: os.getenv("GEMINI_WEB_SEARCH_ENABLED", "").strip() == "1"
    )
    yahoo_macro_enabled: bool = field(
        default_factory=lambda: os.getenv("YAHOO_MACRO_ENABLED", "").strip() == "1"
    )

    # Tarifs tokens Gemini (USD pour 1M de tokens)
    gemini_input_cost_per_1m_usd: float = field(
        default_factory=lambda: _env_float("GEMINI_INPUT_COST_PER_1M_USD", 0.10)
    )
    gemini_output_cost_per_1m_usd: float = field(
        default_factory=lambda: _env_float("GEMINI_OUTPUT_COST_PER_1M_USD", 0.40)
    )

    # Contraintes économiques & survie
    initial_capital_usd: float = field(
        default_factory=lambda: _env_float("INITIAL_CAPITAL_USD", 50.00)
    )
    death_threshold_usd: float = field(
        default_factory=lambda: _env_float("DEATH_THRESHOLD_USD", 6.00)
    )
    critical_threshold_usd: float = field(
        default_factory=lambda: _env_float("CRITICAL_THRESHOLD_USD", 15.00)
    )
    metabolism_cost_per_cycle_usd: float = field(
        default_factory=lambda: _env_float("METABOLISM_COST_PER_CYCLE_USD", 0.02)
    )
    deep_research_metabolism_surcharge_usd: float = field(
        default_factory=lambda: _env_float("DEEP_RESEARCH_METABOLISM_SURCHARGE_USD", 0.03)
    )
    deep_research_max_interval_hours: float = field(
        default_factory=lambda: _env_float("DEEP_RESEARCH_MAX_INTERVAL_HOURS", 4.0)
    )
    offspring_target_usd: float = field(
        default_factory=lambda: _env_float("OFFSPRING_TARGET_USD", 100.00)
    )

    # Scanner Universel Binance (V3 — Architecture Entonnoir)
    scanner_min_quote_volume_usdt: float = field(
        default_factory=lambda: _env_float("SCANNER_MIN_QUOTE_VOLUME_USDT", 10_000_000.0)
    )
    scanner_max_spread_pct: float = field(
        default_factory=lambda: _env_float("SCANNER_MAX_SPREAD_PCT", 0.003)
    )
    scanner_max_abs_24h_pct: float = field(
        default_factory=lambda: _env_float("SCANNER_MAX_ABS_24H_PCT", 35.0)
    )
    scanner_top_n: int = field(
        default_factory=lambda: _env_int("SCANNER_TOP_N", 6)
    )
    excluded_stablecoin_bases: Tuple[str, ...] = (
        "USDC",
        "FDUSD",
        "TUSD",
        "USDP",
        "DAI",
        "EUR",
        "AEUR",
        "USDE",
    )

    # Garde-fous de risque hardcodés
    whitelist_symbols: Tuple[str, ...] = ("BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT")
    max_open_positions: int = 1
    min_confidence: float = 0.65
    max_position_size_pct: float = 0.40  # 40% max du solde total par position
    max_stop_loss_pct: float = 0.04      # -4% max absolu hardcodé
    min_stop_loss_pct: float = 0.005     # -0.5% min pour éviter le bruit
    min_take_profit_pct: float = 0.01    # +1% min
    max_trades_per_24h: int = 3
    consecutive_losses_cooldown_threshold: int = 2
    cooldown_hours_after_losses: float = 2.0
    min_wakeup_minutes: int = 15
    max_wakeup_minutes: int = 240

    # GitHub Actions (pour l'auto-désactivation en cas de mort)
    github_token: str = field(
        default_factory=lambda: os.getenv("GITHUB_TOKEN", "").strip()
    )
    github_repository: str = field(
        default_factory=lambda: os.getenv("GITHUB_REPOSITORY", "").strip()
    )
    github_workflow_id: str = field(
        default_factory=lambda: os.getenv("GITHUB_WORKFLOW_ID", "heartbeat.yml").strip()
    )

    # Reporting Telegram (tableau de bord 16h00 GMT + alertes critiques instantanées)
    telegram_bot_token: str = field(
        default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    )
    telegram_chat_id: str = field(
        default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", "").strip()
    )
    dashboard_url: str = field(
        default_factory=lambda: os.getenv(
            "DASHBOARD_URL", "https://digrekarlito11-eng.github.io/phoenix-50/"
        ).strip()
    )

    # Chemins de persistance
    data_dir: Path = DATA_DIR

    def __post_init__(self) -> None:
        if self.trading_mode not in {"DRY_RUN", "LIVE"}:
            raise ValueError("TRADING_MODE doit être DRY_RUN ou LIVE.")
        if self.trading_mode == "DRY_RUN" and any((self.binance_api_key, self.binance_api_secret, self.binance_proxy_url)):
            raise RuntimeError("Configuration Binance LIVE détectée en DRY_RUN.")

    @property
    def is_live(self) -> bool:
        return self.trading_mode == "LIVE"

    @property
    def state_path(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def trades_path(self) -> Path:
        return self.data_dir / "trades.json"

    @property
    def memory_path(self) -> Path:
        return self.data_dir / "memory.json"

    @property
    def intellect_path(self) -> Path:
        return self.data_dir / "intellect.json"

    @property
    def daily_chart_path(self) -> Path:
        return self.data_dir / "daily_chart.png"

    @property
    def obituary_path(self) -> Path:
        return self.data_dir / "OBITUARY.md"

    @property
    def offspring_path(self) -> Path:
        return self.data_dir / "OFFSPRING_BLUEPRINT.json"


def load_config() -> Config:
    """Charge et retourne la configuration active."""
    return Config()
