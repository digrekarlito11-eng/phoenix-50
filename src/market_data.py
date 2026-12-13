"""Collecte déterministe et gratuite des données marché + indicateurs techniques locaux."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

import pandas as pd
import requests
from ta.momentum import RSIIndicator
from ta.trend import EMAIndicator, MACD
from ta.volatility import AverageTrueRange, BollingerBands

from src.binance_client import BinanceSpotClient
from src.config import Config

logger = logging.getLogger(__name__)

TIMEFRAME_MS = {"15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}

FEAR_AND_GREED_URL = "https://api.alternative.me/fng/?limit=1"


def compute_indicators(ohlcv: List[List[float]]) -> Dict[str, Any]:
    """Calcule RSI(14), EMA(9/21/50), MACD, Bollinger Bands, ATR(14) et variation volume 24h."""
    if not ohlcv or len(ohlcv) < 55:
        return {"error": "Données OHLCV insuffisantes"}

    df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)

    rsi = RSIIndicator(close=close, window=14).rsi().iloc[-1]
    ema9 = EMAIndicator(close=close, window=9).ema_indicator().iloc[-1]
    ema21 = EMAIndicator(close=close, window=21).ema_indicator().iloc[-1]
    ema50 = EMAIndicator(close=close, window=50).ema_indicator().iloc[-1]

    macd_ind = MACD(close=close)
    macd_val = macd_ind.macd().iloc[-1]
    macd_sig = macd_ind.macd_signal().iloc[-1]
    macd_hist = macd_ind.macd_diff().iloc[-1]

    bb = BollingerBands(close=close, window=20, window_dev=2)
    bb_upper = bb.bollinger_hband().iloc[-1]
    bb_lower = bb.bollinger_lband().iloc[-1]
    bb_mid = bb.bollinger_mavg().iloc[-1]

    atr = AverageTrueRange(high=high, low=low, close=close, window=14).average_true_range().iloc[-1]

    last_close = float(close.iloc[-1])
    prev_close = float(close.iloc[-2]) if len(close) >= 2 else last_close
    pct_change_last = ((last_close - prev_close) / prev_close * 100.0) if prev_close else 0.0

    # Variation volume récent vs moyenne des 24 dernières bougies
    avg_vol = float(volume.iloc[-25:-1].mean()) if len(volume) >= 25 else float(volume.mean())
    last_vol = float(volume.iloc[-1])
    vol_change_pct = ((last_vol - avg_vol) / avg_vol * 100.0) if avg_vol > 0 else 0.0

    return {
        "price": round(last_close, 4),
        "pct_change_last_candle": round(pct_change_last, 3),
        "rsi_14": round(float(rsi), 2),
        "ema_9": round(float(ema9), 4),
        "ema_21": round(float(ema21), 4),
        "ema_50": round(float(ema50), 4),
        "trend_alignment": "BULLISH" if ema9 > ema21 > ema50 else ("BEARISH" if ema9 < ema21 < ema50 else "MIXED"),
        "macd": round(float(macd_val), 5),
        "macd_signal": round(float(macd_sig), 5),
        "macd_hist": round(float(macd_hist), 5),
        "bb_upper": round(float(bb_upper), 4),
        "bb_mid": round(float(bb_mid), 4),
        "bb_lower": round(float(bb_lower), 4),
        "atr_14": round(float(atr), 4),
        "atr_pct": round((float(atr) / last_close * 100.0) if last_close else 0.0, 3),
        "volume_vs_avg_pct": round(vol_change_pct, 2),
    }


def fetch_fear_and_greed() -> Dict[str, Any]:
    """Récupère l'indice Crypto Fear & Greed (API publique gratuite alternative.me)."""
    try:
        resp = requests.get(FEAR_AND_GREED_URL, timeout=8)
        resp.raise_for_status()
        data = resp.json().get("data", [])
        if data:
            return {
                "value": int(data[0]["value"]),
                "classification": data[0]["value_classification"],
            }
    except Exception as exc:
        logger.warning("Impossible de récupérer Fear & Greed: %s", exc)
    return {"value": 50, "classification": "Neutral (fallback)"}


def collect_market_snapshot(
    client: BinanceSpotClient,
    config: Config,
    symbols: List[str] | None = None,
    *,
    now_utc: datetime | None = None,
) -> Dict[str, Any]:
    """Collecte les indicateurs multi-timeframes (15m, 1h, 4h), le spread et le Fear & Greed uniquement pour les paires sélectionnées."""
    target_symbols = list(symbols) if symbols else list(config.whitelist_symbols)
    as_of_ms = int((now_utc or datetime.now(timezone.utc)).timestamp() * 1000)
    assets: Dict[str, Any] = {}
    for symbol in target_symbols:
        tf_data: Dict[str, Any] = {}
        for tf, duration_ms in TIMEFRAME_MS.items():
            ohlcv = client.fetch_ohlcv(symbol, timeframe=tf, limit=100)
            closed = [row for row in (ohlcv or []) if row[0] + duration_ms <= as_of_ms]
            if closed and as_of_ms >= closed[-1][0] + 2 * duration_ms:
                tf_data[tf] = {"error": "Dernière bougie clôturée périmée"}
            else:
                tf_data[tf] = compute_indicators(closed)
        spread_pct = client.fetch_order_book_spread_pct(symbol)
        assets[symbol] = {
            "spread_pct": spread_pct,
            "timeframes": tf_data,
        }

    return {
        "fear_and_greed": fetch_fear_and_greed(),
        "assets": assets,
    }
