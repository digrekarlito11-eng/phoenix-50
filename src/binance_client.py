"""Wrapper Binance Spot sécurisé (ccxt) avec vérification anti-retrait, proxy et filtres LOT_SIZE.

SÉCURITÉ ABSOLUE :
- Aucun appel de retrait n'existe dans ce module.
- Vérification obligatoire de `/sapi/v1/account/apiRestrictions` au démarrage en mode LIVE.
- Détection explicite de l'erreur HTTP 451 (restriction géographique IP US).
"""

from __future__ import annotations

import logging
import math
from decimal import Decimal, ROUND_DOWN
from typing import Any, Dict, List, Optional, Tuple

import ccxt

from src.config import PAPER_FEE_RATE, Config

logger = logging.getLogger(__name__)


class SecurityWithdrawalEnabledError(RuntimeError):
    """Levée si la clé API Binance autorise les retraits (enableWithdrawals == True)."""


class BinanceGeoBlockedError(RuntimeError):
    """Levée en cas d'erreur HTTP 451 (Restricted Location) — NON comptée comme mort financière."""


def _is_geo_block_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "451" in msg
        or "restricted location" in msg
        or "service unavailable from a restricted location" in msg
    )


def _round_down_step(value: float, step: float) -> float:
    if step <= 0:
        return float(value)
    d_val = Decimal(str(value))
    d_step = Decimal(str(step))
    return float((d_val // d_step) * d_step)


class BinanceSpotClient:
    """Client Binance Spot uniquement (aucune fonction de retrait, aucun levier/Futures)."""

    def __init__(self, config: Config, exchange: Optional[Any] = None) -> None:
        self.config = config
        self._markets_loaded = False

        if exchange is not None:
            self.exchange = exchange
        else:
            params: Dict[str, Any] = {
                "apiKey": config.binance_api_key,
                "secret": config.binance_api_secret,
                "enableRateLimit": True,
                "options": {
                    "defaultType": "spot",
                    "adjustForTimeDifference": True,
                },
            }
            if config.binance_proxy_url:
                params["proxies"] = {
                    "http": config.binance_proxy_url,
                    "https": config.binance_proxy_url,
                }
                logger.info("Proxy Binance configuré via BINANCE_PROXY_URL.")
            self.exchange = ccxt.binance(params)

    def _call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if _is_geo_block_error(exc):
                raise BinanceGeoBlockedError(
                    "Binance HTTP 451 (Restricted Location) : l'IP du runner est bloquée par Binance. "
                    "Configurez BINANCE_PROXY_URL (proxy hors-US) ou basculez sur un runner self-hosted "
                    "(voir scripts/setup_runner.sh). Cet incident technique n'est PAS une mort financière."
                ) from exc
            raise

    def verify_api_restrictions(self) -> Dict[str, Any]:
        """Vérifie /sapi/v1/account/apiRestrictions. Refuse de démarrer si enableWithdrawals == True."""
        if not self.config.is_live and not (
            self.config.binance_api_key and self.config.binance_api_secret
        ):
            logger.info("Mode DRY_RUN sans clés API : vérification apiRestrictions simulée.")
            return {"enableWithdrawals": False, "enableSpotAndMarginTrading": True, "simulated": True}

        restrictions = self._call(self.exchange.sapi_get_account_apirestrictions)
        if not isinstance(restrictions, dict):
            raise RuntimeError(f"Réponse inattendue de apiRestrictions: {restrictions}")

        if restrictions.get("enableWithdrawals") is True:
            raise SecurityWithdrawalEnabledError(
                "ERREUR CRITIQUE DE SÉCURITÉ : La clé API Binance a `enableWithdrawals == True`. "
                "PHOENIX-50 refuse catégoriquement de démarrer. Désactivez les retraits dans Binance API Management."
            )

        logger.info("Vérification sécurité Binance OK : enableWithdrawals == False.")
        return restrictions

    def load_markets(self) -> Dict[str, Any]:
        if not self._markets_loaded:
            self._call(self.exchange.load_markets)
            self._markets_loaded = True
        return self.exchange.markets

    def get_symbol_filters(self, symbol: str) -> Dict[str, float]:
        """Extrait dynamiquement MIN_NOTIONAL, stepSize (LOT_SIZE) et tickSize (PRICE_FILTER)."""
        markets = self.load_markets()
        market = markets.get(symbol, {})
        info = market.get("info", {})
        filters = info.get("filters", [])

        min_notional = 5.0
        step_size = 0.0
        min_qty = 0.0
        tick_size = 0.0

        for flt in filters:
            ftype = flt.get("filterType")
            if ftype in ("NOTIONAL", "MIN_NOTIONAL"):
                raw = flt.get("minNotional")
                if raw is not None:
                    min_notional = max(min_notional, float(raw))
            elif ftype == "LOT_SIZE":
                step_size = float(flt.get("stepSize", 0.0))
                min_qty = float(flt.get("minQty", 0.0))
            elif ftype == "PRICE_FILTER":
                tick_size = float(flt.get("tickSize", 0.0))

        # Fallback sur les limites normalisées de ccxt
        limits = market.get("limits", {})
        cost_min = (limits.get("cost") or {}).get("min")
        if cost_min:
            min_notional = max(min_notional, float(cost_min))
        amount_min = (limits.get("amount") or {}).get("min")
        if amount_min and min_qty == 0.0:
            min_qty = float(amount_min)

        return {
            "min_notional": min_notional,
            "step_size": step_size,
            "min_qty": min_qty,
            "tick_size": tick_size,
        }

    def get_global_min_notional(self, symbols: Optional[List[str]] = None) -> float:
        """Retourne le MIN_NOTIONAL maximal parmi les paires ciblées."""
        target_symbols = symbols or list(self.config.whitelist_symbols)
        values = []
        for symbol in target_symbols:
            try:
                values.append(self.get_symbol_filters(symbol)["min_notional"])
            except Exception:
                continue
        return max(values) if values else 5.0

    def round_quantity(self, symbol: str, quantity: float) -> float:
        filters = self.get_symbol_filters(symbol)
        rounded = _round_down_step(quantity, filters["step_size"])
        if rounded < filters["min_qty"]:
            return 0.0
        return rounded

    def round_price(self, symbol: str, price: float) -> float:
        filters = self.get_symbol_filters(symbol)
        return _round_down_step(price, filters["tick_size"])

    def fetch_all_tickers(self) -> Dict[str, Any]:
        """Récupère tous les tickers Spot Binance en un seul appel API."""
        return self._call(self.exchange.fetch_tickers)

    def fetch_ticker_price(self, symbol: str) -> float:
        ticker = self._call(self.exchange.fetch_ticker, symbol)
        return float(ticker["last"])

    def fetch_ohlcv(self, symbol: str, timeframe: str = "15m", limit: int = 100) -> List[List[float]]:
        return self._call(self.exchange.fetch_ohlcv, symbol, timeframe=timeframe, limit=limit)

    def fetch_order_book_spread_pct(self, symbol: str) -> Optional[float]:
        ob = self._call(self.exchange.fetch_order_book, symbol, limit=5)
        bids = ob.get("bids") or []
        asks = ob.get("asks") or []
        if not bids or not asks:
            return None
        best_bid = float(bids[0][0])
        best_ask = float(asks[0][0])
        if not (math.isfinite(best_bid) and math.isfinite(best_ask) and 0 < best_bid <= best_ask):
            return None
        return round(((best_ask - best_bid) / best_bid) * 100.0, 4)

    def fetch_account_equity(self) -> Tuple[float, float, Dict[str, Dict[str, float]]]:
        """Retourne (total_equity_usd, usdt_free, positions_dict) pour TOUS les actifs Spot détenus."""
        balance = self._call(self.exchange.fetch_balance)
        totals = balance.get("total", {}) or {}
        frees = balance.get("free", {}) or {}

        usdt_total = float(totals.get("USDT", 0.0) or 0.0)
        usdt_free = float(frees.get("USDT", 0.0) or 0.0)
        equity = usdt_total
        positions: Dict[str, Dict[str, float]] = {}

        excluded = set(self.config.excluded_stablecoin_bases) | {"USDT"}
        for asset, qty_raw in totals.items():
            base = str(asset).upper()
            qty = float(qty_raw or 0.0)
            if qty <= 0 or base in excluded:
                continue
            symbol = f"{base}/USDT"
            try:
                price = self.fetch_ticker_price(symbol)
            except Exception:
                continue
            value_usd = qty * price
            if value_usd >= 0.50:
                equity += value_usd
                positions[symbol] = {
                    "base": base,
                    "quantity": qty,
                    "price_usd": price,
                    "value_usd": round(value_usd, 4),
                }

        return round(equity, 4), round(usdt_free, 4), positions

    def cancel_all_open_orders(self, symbols: Optional[List[str]] = None) -> int:
        """Annule tous les ordres ouverts sur les paires spécifiées (ou détenues)."""
        target_symbols = list(symbols or self.config.whitelist_symbols)
        cancelled = 0
        for symbol in target_symbols:
            try:
                open_orders = self._call(self.exchange.fetch_open_orders, symbol)
                for order in open_orders:
                    self._call(self.exchange.cancel_order, order["id"], symbol)
                    cancelled += 1
            except BinanceGeoBlockedError:
                raise
            except Exception as exc:
                logger.warning("Impossible d'annuler les ordres sur %s: %s", symbol, exc)
        return cancelled

    def place_market_buy(self, symbol: str, usdt_amount: float) -> Dict[str, Any]:
        """Exécute un ordre d'achat Spot au marché en respectant LOT_SIZE et MIN_NOTIONAL."""
        if not self.config.is_live:
            price = 100.0
            qty = round(float(usdt_amount) / price, 8)
            if qty <= 0 or qty * price < 5.0:
                raise ValueError("Montant DRY_RUN inférieur au minimum simulé.")
            notional = qty * price
            return {"id":"DRY_RUN_BUY", "symbol":symbol, "side":"buy", "price":price, "amount":qty,
                    "cost":round(notional, 4), "fee_usd":round(notional * PAPER_FEE_RATE, 6), "simulated":True}
        price = self.fetch_ticker_price(symbol)
        filters = self.get_symbol_filters(symbol)
        raw_qty = usdt_amount / price
        qty = self.round_quantity(symbol, raw_qty)
        notional = qty * price

        if qty <= 0 or notional < filters["min_notional"]:
            raise ValueError(
                f"Quantité insuffisante pour {symbol}: notional={notional:.2f} < min_notional={filters['min_notional']:.2f}"
            )

        if not self.config.is_live:
            fee_usd = round(notional * PAPER_FEE_RATE, 6)
            return {
                "id": "DRY_RUN_BUY",
                "symbol": symbol,
                "side": "buy",
                "price": price,
                "amount": qty,
                "cost": round(notional, 4),
                "fee_usd": fee_usd,
                "simulated": True,
            }

        order = self._call(self.exchange.create_market_buy_order, symbol, qty)
        filled_price = float(order.get("average") or order.get("price") or price)
        filled_qty = float(order.get("filled") or qty)
        cost = float(order.get("cost") or (filled_price * filled_qty))
        fee_usd = self._extract_fee_usd(order, filled_price)
        return {
            "id": str(order.get("id", "")),
            "symbol": symbol,
            "side": "buy",
            "price": filled_price,
            "amount": filled_qty,
            "cost": round(cost, 4),
            "fee_usd": fee_usd,
            "simulated": False,
        }

    def place_market_sell(self, symbol: str, quantity: float) -> Dict[str, Any]:
        """Exécute un ordre de vente Spot au marché."""
        if not self.config.is_live:
            price = 100.0
            qty = round(float(quantity), 8)
            if qty <= 0 or qty * price < 5.0:
                raise ValueError("Quantité DRY_RUN inférieure au minimum simulé.")
            notional = qty * price
            return {"id":"DRY_RUN_SELL", "symbol":symbol, "side":"sell", "price":price, "amount":qty,
                    "cost":round(notional, 4), "fee_usd":round(notional * PAPER_FEE_RATE, 6), "simulated":True}
        price = self.fetch_ticker_price(symbol)
        filters = self.get_symbol_filters(symbol)
        qty = self.round_quantity(symbol, quantity)
        notional = qty * price

        if qty <= 0 or notional < filters["min_notional"]:
            raise ValueError(
                f"Quantité vendable insuffisante pour {symbol}: notional={notional:.2f} < min_notional={filters['min_notional']:.2f}"
            )

        if not self.config.is_live:
            fee_usd = round(notional * PAPER_FEE_RATE, 6)
            return {
                "id": "DRY_RUN_SELL",
                "symbol": symbol,
                "side": "sell",
                "price": price,
                "amount": qty,
                "cost": round(notional, 4),
                "fee_usd": fee_usd,
                "simulated": True,
            }

        order = self._call(self.exchange.create_market_sell_order, symbol, qty)
        filled_price = float(order.get("average") or order.get("price") or price)
        filled_qty = float(order.get("filled") or qty)
        cost = float(order.get("cost") or (filled_price * filled_qty))
        fee_usd = self._extract_fee_usd(order, filled_price)
        return {
            "id": str(order.get("id", "")),
            "symbol": symbol,
            "side": "sell",
            "price": filled_price,
            "amount": filled_qty,
            "cost": round(cost, 4),
            "fee_usd": fee_usd,
            "simulated": False,
        }

    def place_stop_loss_order(
        self,
        symbol: str,
        quantity: float,
        stop_price: float,
    ) -> Optional[Dict[str, Any]]:
        """Place un ordre STOP_LOSS_LIMIT sur Binance Spot après un achat."""
        qty = self.round_quantity(symbol, quantity)
        stop_p = self.round_price(symbol, stop_price)
        limit_p = self.round_price(symbol, stop_price * 0.995)

        if qty <= 0 or stop_p <= 0 or limit_p <= 0:
            return None

        if not self.config.is_live:
            return {
                "id": "DRY_RUN_SL",
                "symbol": symbol,
                "stop_price": stop_p,
                "limit_price": limit_p,
                "amount": qty,
                "simulated": True,
            }

        try:
            order = self._call(
                self.exchange.create_order,
                symbol,
                "STOP_LOSS_LIMIT",
                "sell",
                qty,
                limit_p,
                {"stopPrice": stop_p, "timeInForce": "GTC"},
            )
            return {
                "id": str(order.get("id", "")),
                "symbol": symbol,
                "stop_price": stop_p,
                "limit_price": limit_p,
                "amount": qty,
                "simulated": False,
            }
        except Exception as exc:
            logger.warning("Échec placement STOP_LOSS_LIMIT sur %s (surveillance cycle active): %s", symbol, exc)
            return None

    def liquidate_all_positions(self) -> List[Dict[str, Any]]:
        """Protocole d'euthanasie : annule tous les ordres ouverts et vend toute position >= MIN_NOTIONAL."""
        self.cancel_all_open_orders()
        _, _, positions = self.fetch_account_equity()
        liquidated: List[Dict[str, Any]] = []

        for symbol, pos in positions.items():
            filters = self.get_symbol_filters(symbol)
            if pos["value_usd"] < filters["min_notional"]:
                logger.info(
                    "Position résiduelle %s (%.2f $) sous MIN_NOTIONAL (%.2f $), ignorée.",
                    symbol,
                    pos["value_usd"],
                    filters["min_notional"],
                )
                continue
            try:
                res = self.place_market_sell(symbol, pos["quantity"])
                liquidated.append(res)
            except Exception as exc:
                logger.error("Erreur liquidation %s: %s", symbol, exc)

        return liquidated

    @staticmethod
    def _extract_fee_usd(order: Dict[str, Any], price: float) -> float:
        fee = order.get("fee") or {}
        cost = fee.get("cost")
        currency = (fee.get("currency") or "").upper()
        if cost is None:
            return round(float(order.get("cost") or 0.0) * 0.001, 6)
        cost_f = float(cost)
        if currency in ("USDT", "USDC", "USD", "FDUSD"):
            return round(cost_f, 6)
        return round(cost_f * price, 6)
