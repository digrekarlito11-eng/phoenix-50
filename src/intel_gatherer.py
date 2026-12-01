"""Module `intel_gatherer.py` — Les sens du bot (Positionnement Futures lecture seule + News RSS/JSON).

NOTE DE SÉCURITÉ :
Les appels Binance Futures ci-dessous sont 100% PUBLICS et EN LECTURE SEULE afin de mesurer
la psychologie des traders (Funding Rate, Open Interest, Top Trader Long/Short Ratio).
PHOENIX-50 continue de trader EXCLUSIVEMENT en Spot.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

import requests

from src.config import Config
from src.state_manager import utc_now_iso

logger = logging.getLogger(__name__)

FAPI_BASE = "https://fapi.binance.com"
HTTP_TIMEOUT = 6
CLEAN_HEADERS = {
    "User-Agent": "PHOENIX-50/2.0 (Autonomous Crypto Survival Research Bot; read-only)"
}

RSS_FEEDS = (
    ("CoinTelegraph", "https://cointelegraph.com/rss"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
)
BINANCE_ANNOUNCEMENTS_URL = (
    "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query"
    "?type=1&catalogId=48&pageNo=1&pageSize=5"
)
NEWS_REFRESH_INTERVAL = timedelta(hours=2)


def _proxies(config: Config) -> Optional[Dict[str, str]]:
    if config.binance_proxy_url:
        return {"http": config.binance_proxy_url, "https": config.binance_proxy_url}
    return None


def _to_futures_symbol(spot_symbol: str) -> str:
    return spot_symbol.replace("/", "").upper()


def fetch_trader_positioning(
    config: Config,
    symbols: Optional[List[str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Récupère Funding Rate, Open Interest (+ variation récente) et Top Trader Long/Short Ratio.

    Si une paire n'a pas de contrat Futures sur Binance, retourne proprement des valeurs `None` sans erreur.
    """
    target_symbols = list(symbols) if symbols else list(config.whitelist_symbols)
    results: Dict[str, Dict[str, Any]] = {}
    proxies = _proxies(config)

    for spot_sym in target_symbols:
        fut_sym = _to_futures_symbol(spot_sym)
        entry: Dict[str, Any] = {
            "funding_rate": None,
            "open_interest": None,
            "open_interest_change_pct": None,
            "top_trader_long_short_ratio": None,
            "top_trader_long_pct": None,
            "top_trader_short_pct": None,
        }

        # 1. Funding Rate (premiumIndex)
        try:
            r = requests.get(
                f"{FAPI_BASE}/fapi/v1/premiumIndex",
                params={"symbol": fut_sym},
                headers=CLEAN_HEADERS,
                proxies=proxies,
                timeout=HTTP_TIMEOUT,
            )
            if r.ok:
                data = r.json()
                if isinstance(data, dict) and data.get("lastFundingRate") is not None:
                    entry["funding_rate"] = round(float(data["lastFundingRate"]), 6)
        except Exception as exc:
            logger.debug("Funding rate indisponible pour %s: %s", fut_sym, exc)

        # 2. Open Interest actuel + variation récente (openInterestHist 1h)
        try:
            r_oi = requests.get(
                f"{FAPI_BASE}/fapi/v1/openInterest",
                params={"symbol": fut_sym},
                headers=CLEAN_HEADERS,
                proxies=proxies,
                timeout=HTTP_TIMEOUT,
            )
            if r_oi.ok:
                oi_json = r_oi.json()
                if isinstance(oi_json, dict) and oi_json.get("openInterest") is not None:
                    entry["open_interest"] = round(float(oi_json["openInterest"]), 2)

            r_hist = requests.get(
                f"{FAPI_BASE}/futures/data/openInterestHist",
                params={"symbol": fut_sym, "period": "1h", "limit": 2},
                headers=CLEAN_HEADERS,
                proxies=proxies,
                timeout=HTTP_TIMEOUT,
            )
            if r_hist.ok:
                hist = r_hist.json()
                if isinstance(hist, list) and len(hist) >= 2:
                    prev_oi = float(hist[0].get("sumOpenInterest", 0.0))
                    curr_oi = float(hist[-1].get("sumOpenInterest", 0.0))
                    if prev_oi > 0:
                        entry["open_interest_change_pct"] = round(
                            ((curr_oi - prev_oi) / prev_oi) * 100.0, 3
                        )
        except Exception as exc:
            logger.debug("Open Interest indisponible pour %s: %s", fut_sym, exc)

        # 3. Top Trader Long/Short Position Ratio
        try:
            r_ls = requests.get(
                f"{FAPI_BASE}/futures/data/topLongShortPositionRatio",
                params={"symbol": fut_sym, "period": "1h", "limit": 1},
                headers=CLEAN_HEADERS,
                proxies=proxies,
                timeout=HTTP_TIMEOUT,
            )
            if r_ls.ok:
                ls_data = r_ls.json()
                if isinstance(ls_data, list) and ls_data:
                    latest = ls_data[-1]
                    entry["top_trader_long_short_ratio"] = round(
                        float(latest.get("longShortRatio", 1.0)), 3
                    )
                    entry["top_trader_long_pct"] = round(
                        float(latest.get("longAccount", 0.5)) * 100.0, 2
                    )
                    entry["top_trader_short_pct"] = round(
                        float(latest.get("shortAccount", 0.5)) * 100.0, 2
                    )
        except Exception as exc:
            logger.debug("Long/Short ratio indisponible pour %s: %s", fut_sym, exc)

        results[spot_sym] = entry

    return results


def _fetch_rss_headlines(source_name: str, url: str, limit: int = 4) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    try:
        resp = requests.get(url, headers=CLEAN_HEADERS, timeout=HTTP_TIMEOUT)
        if not resp.ok:
            return items
        root = ET.fromstring(resp.content)
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            if title:
                items.append({"source": source_name, "title": title, "published": pub_date})
    except Exception as exc:
        logger.debug("Flux RSS %s ignoré (timeout/erreur): %s", source_name, exc)
    return items


def _fetch_binance_announcements(limit: int = 3) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    try:
        resp = requests.get(BINANCE_ANNOUNCEMENTS_URL, headers=CLEAN_HEADERS, timeout=HTTP_TIMEOUT)
        if not resp.ok:
            return items
        catalogs = (resp.json().get("data") or {}).get("catalogs") or []
        for cat in catalogs:
            for art in (cat.get("articles") or [])[:limit]:
                title = (art.get("title") or "").strip()
                if title:
                    items.append({"source": "Binance", "title": title, "published": ""})
    except Exception as exc:
        logger.debug("Annonces Binance ignorées: %s", exc)
    return items[:limit]


def fetch_crypto_news(max_items: int = 5) -> List[Dict[str, str]]:
    """Agrège les titres récents de CoinTelegraph, CoinDesk et Binance."""
    aggregated = _fetch_binance_announcements(limit=2)
    for name, url in RSS_FEEDS:
        aggregated.extend(_fetch_rss_headlines(name, url, limit=3))

    # Déduplication simple par titre
    seen = set()
    unique: List[Dict[str, str]] = []
    for item in aggregated:
        key = " ".join(item["title"].casefold().split())
        if key not in seen:
            seen.add(key)
            unique.append(item)
        if len(unique) >= max_items:
            break
    return unique


def fetch_yahoo_macro() -> Dict[str, Any]:
    """Lit les dernières clôtures journalières de trois repères macro."""
    try:
        import yfinance
    except ImportError:
        logger.warning("Yahoo Finance indisponible : yfinance absent.")
        return {}

    readings = {}
    for symbol in ("^GSPC", "DX-Y.NYB", "^VIX"):
        try:
            history = yfinance.Ticker(symbol).history(period="5d", interval="1d", timeout=HTTP_TIMEOUT)
            closes = history["Close"].dropna()
            if not closes.empty and math.isfinite(float(closes.iloc[-1])):
                readings[symbol] = {
                    "close": float(closes.iloc[-1]),
                    "date": closes.index[-1].date().isoformat(),
                }
        except Exception as exc:
            logger.debug("Yahoo Finance indisponible pour %s (%s).", symbol, type(exc).__name__)
    return readings


def collect_intel_snapshot(
    config: Config,
    symbols: Optional[List[str]] = None,
    previous_intel: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Actualise les titres et les repères macro au plus toutes les deux heures."""
    previous = previous_intel or {}
    now = datetime.now(timezone.utc)
    timestamp = previous.get("news_checked_at_utc")
    try:
        fresh = bool(timestamp and timedelta(0) <= now - datetime.fromisoformat(timestamp) < NEWS_REFRESH_INTERVAL)
    except (TypeError, ValueError):
        fresh = False

    headlines = previous.get("top_news") or []
    news_date = previous.get("news_collected_at_utc")
    if not fresh:
        timestamp = now.isoformat()
        fetched = fetch_crypto_news()
        if fetched:
            headlines, news_date = fetched, timestamp

    macro = {}
    if config.yahoo_macro_enabled and not config.is_live:
        macro = previous.get("yahoo_macro") or {}
        if not fresh or "yahoo_macro" not in previous:
            macro = fetch_yahoo_macro() or macro

    return {
        "collected_at_utc": utc_now_iso(),
        "news_checked_at_utc": timestamp,
        "news_collected_at_utc": news_date,
        "trader_positioning": fetch_trader_positioning(config, symbols=symbols),
        "news_headlines": headlines[:5],
        "yahoo_macro": macro,
    }
