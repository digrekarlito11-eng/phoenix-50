"""Scanner Universel du marché Binance Spot (Architecture Entonnoir — 0 coût IA).

Balaye l'intégralité des paires Spot Binance en 1 seul appel API (`fetch_tickers`),
applique des filtres anti-pièges hardcodés et sélectionne le Top N (par défaut 6)
des meilleures opportunités + toutes les positions actuellement détenues.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional

from src.binance_client import BinanceSpotClient
from src.config import Config
from src.state_manager import utc_now_iso


def _compute_opportunity_score(
    quote_volume: float,
    abs_pct_24h: float,
    range_position: float,
    max_log_vol: float,
) -> float:
    """Calcule un score composite combinant volume relatif, volatilité saine (2%-20%) et position dans le range 24h."""
    # 1. Volume relatif normalisé (0 à 40 pts)
    log_vol = math.log10(max(quote_volume, 1.0))
    vol_score = (log_vol / max_log_vol) * 40.0 if max_log_vol > 0 else 0.0

    # 2. Volatilité saine : idéalement entre 2% et 20% sur 24h (0 à 40 pts)
    if 2.0 <= abs_pct_24h <= 20.0:
        # Pic autour de 8%-12%
        volat_score = 40.0 - abs(abs_pct_24h - 10.0) * 1.2
    elif abs_pct_24h < 2.0:
        volat_score = (abs_pct_24h / 2.0) * 18.0
    else:
        # Entre 20% et 35% : score décroissant
        volat_score = max(5.0, 28.0 - (abs_pct_24h - 20.0) * 1.5)

    # 3. Position dans le range 24h : favorise les prix dynamiques sans être collés au sommet absolu (0 à 20 pts)
    range_score = (1.0 - abs(range_position - 0.65)) * 20.0
    return round(vol_score + volat_score + max(0.0, range_score), 3)


def scan_binance_spot_market(
    client: BinanceSpotClient,
    config: Config,
    open_position_symbols: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Exécute l'entonnoir en 3 étapes et retourne le Top N + statistiques du radar."""
    held_set = set(open_position_symbols or [])
    markets = client.load_markets()
    tickers = client.fetch_all_tickers()

    total_markets = len(markets)
    active_usdt_spot = 0
    excluded_bases = set(config.excluded_stablecoin_bases)
    passed: List[Dict[str, Any]] = []

    for symbol, market in markets.items():
        if not market.get("active", False):
            continue
        if not market.get("spot", False):
            continue
        if market.get("quote") != "USDT":
            continue

        active_usdt_spot += 1
        base = str(market.get("base") or symbol.split("/")[0]).upper()
        if base in excluded_bases:
            continue

        ticker = tickers.get(symbol)
        if not ticker:
            continue

        quote_vol = float(ticker.get("quoteVolume") or 0.0)
        if quote_vol < config.scanner_min_quote_volume_usdt:
            continue

        bid = float(ticker.get("bid") or 0.0)
        ask = float(ticker.get("ask") or 0.0)
        last_price = float(ticker.get("last") or 0.0)
        if bid <= 0 or ask <= 0 or last_price <= 0:
            continue

        spread_ratio = (ask - bid) / bid
        if spread_ratio > config.scanner_max_spread_pct:
            continue

        pct_24h = float(ticker.get("percentage") or 0.0)
        if abs(pct_24h) > config.scanner_max_abs_24h_pct:
            continue

        high_24h = float(ticker.get("high") or last_price)
        low_24h = float(ticker.get("low") or last_price)
        range_span = high_24h - low_24h
        range_pos = ((last_price - low_24h) / range_span) if range_span > 0 else 0.5

        passed.append(
            {
                "symbol": symbol,
                "price": round(last_price, 6),
                "percentage_24h": round(pct_24h, 2),
                "quote_volume_usdt": round(quote_vol, 2),
                "spread_pct": round(spread_ratio * 100.0, 4),
                "range_position": round(range_pos, 3),
                "is_open_position": symbol in held_set,
            }
        )

    liquid_filtered = len(passed)
    max_log_vol = max((math.log10(max(p["quote_volume_usdt"], 1.0)) for p in passed), default=1.0)

    for item in passed:
        item["score"] = _compute_opportunity_score(
            quote_volume=item["quote_volume_usdt"],
            abs_pct_24h=abs(item["percentage_24h"]),
            range_position=item["range_position"],
            max_log_vol=max_log_vol,
        )

    passed.sort(key=lambda x: x["score"], reverse=True)
    top_candidates = passed[: config.scanner_top_n]
    selected_symbols = [c["symbol"] for c in top_candidates]

    # Ajoute systématiquement toute position ouverte non présente dans le Top N
    for held_sym in sorted(held_set):
        if held_sym not in selected_symbols:
            selected_symbols.append(held_sym)
            t = tickers.get(held_sym) or {}
            top_candidates.append(
                {
                    "symbol": held_sym,
                    "price": round(float(t.get("last") or 0.0), 6),
                    "percentage_24h": round(float(t.get("percentage") or 0.0), 2),
                    "quote_volume_usdt": round(float(t.get("quoteVolume") or 0.0), 2),
                    "spread_pct": 0.0,
                    "range_position": 0.5,
                    "score": 0.0,
                    "is_open_position": True,
                }
            )

    return {
        "scanned_at_utc": utc_now_iso(),
        "stats": {
            "total_markets": total_markets,
            "active_usdt_spot": active_usdt_spot,
            "liquid_filtered": liquid_filtered,
            "selected_count": len(selected_symbols),
        },
        "candidates": top_candidates,
        "selected_symbols": selected_symbols,
    }
