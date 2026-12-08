from datetime import datetime, timezone
from unittest.mock import MagicMock

from src.config import Config
from src.market_data import TIMEFRAME_MS, collect_market_snapshot


def test_market_snapshot_uses_only_closed_candles_and_marks_stale_data(monkeypatch):
    now = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)
    current_open = int(now.timestamp() * 1_000)

    def fetch_ohlcv(symbol, timeframe, limit):
        duration = TIMEFRAME_MS[timeframe]
        first_offset = 2 if timeframe == "1h" else 1
        rows = [
            [current_open - i * duration, 100, 101, 99, 100, 50]
            for i in range(first_offset + 59, first_offset - 1, -1)
        ]
        return rows + [[current_open, 100, 200, 99, 200, 500]]

    client = MagicMock()
    client.fetch_ohlcv.side_effect = fetch_ohlcv
    client.fetch_order_book_spread_pct.return_value = 0.02
    monkeypatch.setattr("src.market_data.fetch_fear_and_greed", lambda: {"value": 50})

    snapshot = collect_market_snapshot(client, Config(), ["BTC/USDT"], now_utc=now)
    timeframes = snapshot["assets"]["BTC/USDT"]["timeframes"]
    assert timeframes["15m"]["price"] == 100
    assert timeframes["4h"]["price"] == 100
    assert "périmée" in timeframes["1h"]["error"]
