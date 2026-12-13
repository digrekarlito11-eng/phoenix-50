"""Module `telegram_reporter.py` — Tableau de bord journalier Telegram (16h00 GMT) & alertes critiques.

Utilise exclusivement `requests` (API officielle Telegram Bot) et `matplotlib` en mode headless (`Agg`).
"""

from __future__ import annotations

import html
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import requests  # noqa: E402

from src.config import Config

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
MAX_MESSAGE_LEN = 4000


def _esc(text: Any) -> str:
    return html.escape(str(text if text is not None else ""), quote=False)


def _parse_iso_utc(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _telegram_configured(config: Config) -> bool:
    if not (config.telegram_bot_token and config.telegram_chat_id):
        logger.warning(
            "TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID non configuré : envoi Telegram ignoré."
        )
        return False
    return True


def _split_html_message(text: str, max_len: int = MAX_MESSAGE_LEN) -> List[str]:
    if len(text) <= max_len:
        return [text]
    chunks: List[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > max_len:
            if current:
                chunks.append(current.rstrip())
                current = ""
            if len(line) > max_len:
                for i in range(0, len(line), max_len):
                    chunks.append(line[i : i + max_len])
                continue
        current += line
    if current.strip():
        chunks.append(current.rstrip())
    return chunks


def generate_equity_chart(
    state: Dict[str, Any],
    config: Config,
    output_path: Optional[Path] = None,
) -> Path:
    """Génère le graphique PNG de survie en thème sombre ('Trading Terminal')."""
    out = Path(output_path or config.daily_chart_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    history = list(state.get("equity_history") or [])
    if not history:
        history = [
            {
                "cycle": state.get("lifespan_cycles", 0),
                "equity_usd": float(state.get("real_binance_equity_usd", config.initial_capital_usd)),
                "net_survival_balance_usd": float(
                    state.get("net_survival_balance_usd", config.initial_capital_usd)
                ),
            }
        ]

    # Garde au plus les 7 derniers jours (672 points à 15 min)
    history = history[-672:]
    x = [p.get("cycle", idx) for idx, p in enumerate(history)]
    y_eq = [float(p.get("equity_usd", 0.0)) for p in history]
    y_net = [float(p.get("net_survival_balance_usd", p.get("equity_usd", 0.0))) for p in history]

    status = str(state.get("status", "ALIVE"))
    curr_eq = float(state.get("real_binance_equity_usd", 0.0))
    initial = float(state.get("initial_capital_usd", config.initial_capital_usd))
    death_th = float(config.death_threshold_usd)
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=130)
    fig.patch.set_facecolor("#070b12")
    ax.set_facecolor("#0e1522")

    eq_color = "#ef4444" if status == "DEAD" else ("#f59e0b" if status == "CRITICAL" else "#10b981")
    ax.plot(x, y_eq, color=eq_color, linewidth=2.2, label="Équité Réelle Binance (USDT)")
    ax.fill_between(x, y_eq, death_th, color=eq_color, alpha=0.10)
    ax.plot(x, y_net, color="#38bdf8", linewidth=1.4, linestyle="-.", label="Solde Net Survie (USDT)")

    ax.axhline(
        y=death_th,
        color="#ef4444",
        linestyle="--",
        linewidth=1.5,
        label=f"Seuil de Mort ({death_th:.2f} $)",
    )
    ax.axhline(
        y=initial,
        color="#64748b",
        linestyle=":",
        linewidth=1.2,
        label=f"Capital Initial ({initial:.2f} $)",
    )

    ax.set_title(
        f"PHOENIX-50  |  {curr_eq:.2f} $  |  {status}  |  {date_str}",
        color="#f8fafc",
        fontsize=11,
        fontweight="bold",
        pad=12,
    )
    ax.set_xlabel("Cycles", color="#94a3b8", fontsize=9)
    ax.set_ylabel("USDT", color="#94a3b8", fontsize=9)
    ax.tick_params(colors="#94a3b8", labelsize=8)
    ax.grid(color="#1e293b", linestyle="-", linewidth=0.6, alpha=0.8)
    for spine in ax.spines.values():
        spine.set_color("#1e293b")

    ymin = min(0.0, min(y_net) - 2.0)
    ymax = max(initial + 5.0, max(y_eq) + 5.0)
    ax.set_ylim(ymin, ymax)

    legend = ax.legend(facecolor="#0e1522", edgecolor="#1e293b", fontsize=8, loc="upper left")
    for text in legend.get_texts():
        text.set_color("#e2e8f0")

    plt.tight_layout()
    fig.savefig(out, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out


def build_daily_report(
    state: Dict[str, Any],
    trades: List[Dict[str, Any]],
    memory: Dict[str, Any],
    intellect: Dict[str, Any],
    config: Config,
    now_utc: Optional[datetime] = None,
) -> List[str]:
    """Construit le rapport HTML sécurisé des dernières 24h (découpé si > 4000 caractères)."""
    now = now_utc or datetime.now(timezone.utc)
    cutoff_24h = now - timedelta(hours=24)

    status = str(state.get("status", "ALIVE"))
    status_icon = "🟢" if status == "ALIVE" else ("🟠" if status == "CRITICAL" else "💀")
    equity = float(state.get("real_binance_equity_usd", 0.0))
    net_bal = float(state.get("net_survival_balance_usd", 0.0))
    initial = float(state.get("initial_capital_usd", config.initial_capital_usd))
    pnl_pct = float(state.get("pnl_pct", 0.0))
    margin_death = round(equity - config.death_threshold_usd, 2)

    # Variation 24h via equity_history
    history = state.get("equity_history") or []
    eq_24h_ago = equity
    for point in history:
        dt = _parse_iso_utc(point.get("timestamp"))
        if dt is not None and dt >= cutoff_24h:
            eq_24h_ago = float(point.get("equity_usd", equity))
            break
    delta_24h_usd = round(equity - eq_24h_ago, 2)
    delta_24h_pct = round(((equity - eq_24h_ago) / eq_24h_ago) * 100.0, 2) if eq_24h_ago > 0 else 0.0

    net_history = [float(point["net_survival_balance_usd"]) for point in history
                   if point.get("net_survival_balance_usd") is not None]
    peak = max_drawdown_pct = 0.0
    for balance in [*net_history, net_bal]:
        peak = max(peak, balance)
        if peak > 0:
            max_drawdown_pct = max(max_drawdown_pct, 100 * (peak - balance) / peak)
    drawdown = f"{max_drawdown_pct:.2f} %" if net_history else "indisponible"

    # Activité 24h
    decisions_24h = [
        d for d in (memory.get("recent_decisions") or [])
        if (dt := _parse_iso_utc(d.get("timestamp"))) is not None and dt >= cutoff_24h
    ]
    trades_24h = [
        t for t in (trades or [])
        if (dt := _parse_iso_utc(t.get("timestamp"))) is not None and dt >= cutoff_24h
    ]
    deep_24h = sum(1 for d in decisions_24h if d.get("deep_research_triggered"))
    light_24h = max(0, len(decisions_24h) - deep_24h)
    est_meta_24h = round(
        len(decisions_24h) * config.metabolism_cost_per_cycle_usd
        + deep_24h * config.deep_research_metabolism_surcharge_usd,
        4,
    )
    cum_meta = float(state.get("cumulative_api_and_metabolism_cost_usd", 0.0))

    lines: List[str] = [
        f"<b>🔥 PHOENIX-50 — BILAN JOURNALIER ({now.strftime('%d/%m/%Y %H:%M')} UTC)</b>",
        "",
        "<b>1. SIGNES VITAUX</b>",
        f"• Statut : {status_icon} <b>{_esc(status)}</b> | Mode : <code>{_esc(config.trading_mode)}</code>",
        f"• Dernier cycle réussi : {_esc(state.get('last_heartbeat_utc') or 'inconnu')}",
        f"• Équité du portefeuille : <b>{equity:.2f} $</b> (Solde net survie : {net_bal:.2f} $)",
        f"• Variation 24h : <b>{delta_24h_usd:+.2f} $ ({delta_24h_pct:+.2f} %)</b>",
        f"• PnL global (depuis {initial:.2f} $) : <b>{pnl_pct:+.2f} %</b>",
        f"• Résultat net après frais et métabolisme : <b>{net_bal - initial:+.2f} $</b>",
        f"• Baisse maximale du solde net (historique disponible) : <b>{drawdown}</b>",
        f"• Marge avant la mort ({config.death_threshold_usd:.2f} $) : <b>{margin_death:+.2f} $</b>",
        "",
        "<b>2. MÉTABOLISME &amp; ACTIVITÉ (24H)</b>",
        f"• Coût métabolique 24h (est.) : <b>{est_meta_24h:.4f} $</b> | Cumulé : <b>{cum_meta:.4f} $</b>",
        f"• Cycles 24h : <b>{len(decisions_24h)}</b> (Veille légère : {light_24h} | Deep Research Web : {deep_24h})",
        f"• Cycles totaux survécus : <b>{state.get('lifespan_cycles', 0)}</b>",
        "",
        "<b>3. TRADES EXÉCUTÉS (24H)</b>",
    ]

    if trades_24h:
        for t in trades_24h[-8:]:
            rpnl = t.get("realized_pnl_usd")
            rpnl_str = f" | PnL : {float(rpnl):+.2f} $" if rpnl is not None else ""
            reason_short = _esc(str(t.get("reasoning", ""))[:90])
            lines.append(
                f"• <b>{_esc(t.get('action'))} {_esc(t.get('symbol'))}</b> — "
                f"{float(t.get('cost_usd', 0.0)):.2f} ${rpnl_str} ({reason_short})"
            )
    else:
        holds = sum(1 for d in decisions_24h if d.get("executed_action") == "HOLD")
        vetos = [
            d.get("guard_reason", "")
            for d in decisions_24h
            if "VETO" in str(d.get("guard_reason", "")).upper()
        ]
        lines.append(f"• Aucun trade exécuté sur 24h ({holds} décisions <code>HOLD</code>).")
        if vetos:
            lines.append(f"• Vetos RiskGuard : {_esc(vetos[-1][:140])}")

    lines.append("")
    lines.append("<b>4. POSITIONS OUVERTES</b>")
    positions = state.get("positions") or {}
    if positions:
        for sym, pos in positions.items():
            entry_p = float(pos.get("entry_price") or pos.get("price_usd") or 0.0)
            curr_p = float(pos.get("price_usd") or entry_p)
            qty = float(pos.get("quantity") or 0.0)
            latent_usd = (curr_p - entry_p) * qty
            sl_pct = pos.get("stop_loss_pct")
            sl_str = f"-{float(sl_pct) * 100:.1f}%" if sl_pct else "N/A"
            lines.append(
                f"• <b>{_esc(sym)}</b> | Entrée : {entry_p:.4f} | PnL latent : <b>{latent_usd:+.2f} $</b> | SL : {sl_str}"
            )
    else:
        lines.append("• 100 % USDT (aucune position ouverte).")

    lines.append("")
    lines.append("<b>5. RADAR MARCHÉ &amp; CORTEX IA</b>")
    scanner = state.get("scanner_summary") or {}
    stats = scanner.get("stats") or {}
    if stats:
        top_syms = ", ".join(c.get("symbol", "") for c in (scanner.get("candidates") or [])[:6])
        lines.append(
            f"• Radar : {stats.get('total_markets', 0)} scannées → "
            f"{stats.get('liquid_filtered', 0)} liquides → Top {stats.get('selected_count', 0)}"
        )
        if top_syms:
            lines.append(f"• Paires surveillées : <code>{_esc(top_syms)}</code>")
    else:
        lines.append("• Radar : en attente du premier scan.")

    recent_dec = memory.get("recent_decisions") or []
    if recent_dec:
        last_thought = _esc(str(recent_dec[-1].get("reasoning", ""))[:220])
        lines.append(f"• Dernière pensée : <i>{last_thought}</i>")

    axioms = (intellect or {}).get("survival_axioms") or []
    if axioms:
        lines.append(f"• Dernier axiome : <i>{_esc(axioms[-1][:180])}</i>")

    full_text = "\n".join(lines)
    return _split_html_message(full_text)


def _confirm_telegram_response(response: requests.Response, method: str) -> bool:
    if not response.ok:
        logger.error("Telegram %s refusé (HTTP %s).", method, response.status_code)
        return False
    payload = response.json()
    result = payload.get("result") or {}
    message_id = result.get("message_id")
    if payload.get("ok") is not True or not isinstance(message_id, int):
        logger.error("Telegram %s : confirmation absente.", method)
        return False
    logger.info("Telegram %s accepté (message_id=%d).", method, message_id)
    return True


def _send_photo(config: Config, photo_path: Path, caption: str) -> bool:
    url = f"{TELEGRAM_API_BASE}/bot{config.telegram_bot_token}/sendPhoto"
    try:
        with photo_path.open("rb") as fh:
            resp = requests.post(
                url,
                data={
                    "chat_id": config.telegram_chat_id,
                    "caption": caption[:1024],
                    "parse_mode": "HTML",
                },
                files={"photo": fh},
                timeout=15,
            )
        return _confirm_telegram_response(resp, "sendPhoto")
    except (OSError, ValueError, AttributeError) as exc:
        logger.error("Telegram sendPhoto : %s.", type(exc).__name__)
        return False


def _send_message(
    config: Config,
    text: str,
    reply_markup: Optional[Dict[str, Any]] = None,
) -> bool:
    url = f"{TELEGRAM_API_BASE}/bot{config.telegram_bot_token}/sendMessage"
    payload: Dict[str, Any] = {
        "chat_id": config.telegram_chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = json.dumps(reply_markup)
    try:
        resp = requests.post(url, data=payload, timeout=15)
        return _confirm_telegram_response(resp, "sendMessage")
    except (OSError, ValueError, AttributeError) as exc:
        logger.error("Telegram sendMessage : %s.", type(exc).__name__)
        return False


def send_daily_dashboard(
    config: Config,
    state: Dict[str, Any],
    trades: List[Dict[str, Any]],
    memory: Dict[str, Any],
    intellect: Dict[str, Any],
    now_utc: Optional[datetime] = None,
) -> bool:
    """Génère le graphique PNG et envoie le tableau de bord journalier complet sur Telegram."""
    chart_path = generate_equity_chart(state, config)
    chunks = build_daily_report(state, trades, memory, intellect, config, now_utc=now_utc)

    if not _telegram_configured(config):
        return False

    equity = float(state.get("real_binance_equity_usd", 0.0))
    pnl_pct = float(state.get("pnl_pct", 0.0))
    status = _esc(state.get("status", "ALIVE"))
    caption = (
        f"<b>PHOENIX-50</b> | Statut : <b>{status}</b> | "
        f"Capital : <b>{equity:.2f} $</b> ({pnl_pct:+.2f} %)"
    )

    ok_photo = _send_photo(config, chart_path, caption)
    keyboard = {
        "inline_keyboard": [
            [{"text": "📊 Ouvrir le Moniteur Live", "url": config.dashboard_url}]
        ]
    }
    ok_msg = True
    for idx, chunk in enumerate(chunks):
        markup = keyboard if idx == len(chunks) - 1 else None
        ok_msg = _send_message(config, chunk, reply_markup=markup) and ok_msg

    return ok_photo and ok_msg


def send_instant_alert(
    config: Config,
    event_type: str,
    payload: Dict[str, Any],
) -> bool:
    """Envoie une alerte instantanée UNIQUEMENT pour TRADE_EXECUTED, CRITICAL ou DEAD."""
    if event_type not in ("TRADE_EXECUTED", "CRITICAL", "DEAD"):
        return False
    if not _telegram_configured(config):
        return False

    if event_type == "TRADE_EXECUTED":
        action = _esc(payload.get("action", "TRADE"))
        sym = _esc(payload.get("symbol", ""))
        cost = float(payload.get("cost_usd", 0.0))
        price = float(payload.get("price", 0.0))
        rpnl = payload.get("realized_pnl_usd")
        pnl_line = f"\n• PnL réalisé : <b>{float(rpnl):+.2f} $</b>" if rpnl is not None else ""
        text = (
            f"⚡ <b>PHOENIX-50 — ORDRE EXÉCUTÉ ({_esc(config.trading_mode)})</b>\n"
            f"• Action : <b>{action} {sym}</b>\n"
            f"• Prix : {price:.4f} | Montant : <b>{cost:.2f} $</b>{pnl_line}\n"
            f"• Motif : <i>{_esc(str(payload.get('reasoning', ''))[:240])}</i>"
        )
    elif event_type == "CRITICAL":
        eq = float(payload.get("real_binance_equity_usd", 0.0))
        net = float(payload.get("net_survival_balance_usd", 0.0))
        text = (
            f"🟠 <b>ALERTE CRITIQUE — PHOENIX-50 EN DANGER</b>\n"
            f"• Capital réel : <b>{eq:.2f} $</b> (Solde net : {net:.2f} $)\n"
            f"• Seuil de mort : <b>{config.death_threshold_usd:.2f} $</b>"
        )
    else:  # DEAD
        reason = _esc(payload.get("death_reason", "Seuil de mort atteint"))
        obituary = _esc(str(payload.get("obituary_excerpt", ""))[:1800])
        text = (
            f"💀 <b>PHOENIX-50 EST MORT — AUTODESTRUCTION EXÉCUTÉE</b>\n"
            f"• Raison : {reason}\n\n"
            f"<b>Extrait OBITUARY.md :</b>\n<i>{obituary}</i>"
        )

    keyboard = {
        "inline_keyboard": [
            [{"text": "📊 Moniteur PHOENIX-50", "url": config.dashboard_url}]
        ]
    }
    return _send_message(config, text, reply_markup=keyboard)
