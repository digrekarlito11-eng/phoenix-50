"""Module `intel_gatherer.py` — Les sens du bot (Positionnement Futures lecture seule + News RSS/JSON).

NOTE DE SÉCURITÉ :
Les appels Binance Futures ci-dessous sont 100% PUBLICS et EN LECTURE SEULE afin de mesurer
la psychologie des traders (Funding Rate, Open Interest, Top Trader Long/Short Ratio).
PHOENIX-50 continue de trader EXCLUSIVEMENT en Spot.
"""

from __future__ import annotations

import logging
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
REDDIT_CRYPTO_URL = "https://www.reddit.com/r/CryptoCurrency/hot.json?limit=5"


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


def _fetch_reddit_hot(limit: int = 3) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    try:
        resp = requests.get(REDDIT_CRYPTO_URL, headers=CLEAN_HEADERS, timeout=HTTP_TIMEOUT)
        if not resp.ok:
            return items
        children = (resp.json().get("data") or {}).get("children") or []
        for child in children:
            post = child.get("data") or {}
            if post.get("stickied"):
                continue
            title = (post.get("title") or "").strip()
            if title:
                items.append({"source": "r/CryptoCurrency", "title": title, "published": ""})
            if len(items) >= limit:
                break
    except Exception as exc:
        logger.debug("Reddit r/CryptoCurrency ignoré: %s", exc)
    return items


def fetch_crypto_news(max_items: int = 10) -> List[Dict[str, str]]:
    """Agrège jusqu'à 10 titres récents depuis RSS (CoinTelegraph, CoinDesk), Binance et Reddit."""
    aggregated: List[Dict[str, str]] = []
    for name, url in RSS_FEEDS:
        aggregated.extend(_fetch_rss_headlines(name, url, limit=3))
    aggregated.extend(_fetch_binance_announcements(limit=2))
    aggregated.extend(_fetch_reddit_hot(limit=2))

    # Déduplication simple par titre
    seen = set()
    unique: List[Dict[str, str]] = []
    for item in aggregated:
        key = item["title"].lower()
        if key not in seen:
            seen.add(key)
            unique.append(item)
        if len(unique) >= max_items:
            break
    return unique


def collect_intel_snapshot(
    config: Config,
    symbols: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Collecte complète et silencieuse des signaux externes (traders + news)."""
    return {
        "collected_at_utc": utc_now_iso(),
        "trader_positioning": fetch_trader_positioning(config, symbols=symbols),
        "news_headlines": fetch_crypto_news(max_items=10),
    }
