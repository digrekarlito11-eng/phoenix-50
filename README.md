# PHOENIX-50 — Agent IA de Trading Crypto Autonome à Contrainte de Survie Réelle

**PHOENIX-50** est un agent de trading Spot Binance 100 % autonome piloté par **Google Gemini Flash** (`google-genai`) et hébergé intégralement sur **GitHub** (GitHub Actions + GitHub Pages).

Sa règle est simple : **s'il gagne de l'argent, il survit, évolue et se reproduit (`OFFSPRING_BLUEPRINT.json` à 100 USDT) ; si son capital tombe à `<= 6.00 USDT` ou si son solde net de survie atteint `0.00 USDT`, il liquide ses positions, rédige son autopsie (`data/OBITUARY.md`) et désactive automatiquement son propre workflow GitHub Actions.**

---

## Démarrage Rapide en 3 Étapes (Zéro Code Requis)

### Étape 1 — Créer vos clés API (Sécurité Absolue)
1. **Binance :** Créez une clé API dans *API Management*.
   - Activez **uniquement** `Enable Reading` et `Enable Spot & Margin Trading`.
   - **Laissez `Enable Withdrawals` DÉSACTIVÉ.** (PHOENIX-50 vérifie `/sapi/v1/account/apiRestrictions` au démarrage et refuse catégoriquement de tourner si les retraits sont activés).
   - Déposez `50.00 USDT` sur votre portefeuille Spot.
2. **Google Gemini :** Générez une clé API sur [Google AI Studio](https://aistudio.google.com/).

### Étape 2 — Ajouter les Secrets dans GitHub
Dans votre dépôt GitHub, allez dans **Settings → Secrets and variables → Actions → New repository secret** et ajoutez :

| Secret | Obligatoire | Description |
| --- | --- | --- |
| `BINANCE_API_KEY` | Oui | Votre clé API Binance (sans droit de retrait) |
| `BINANCE_API_SECRET` | Oui | Votre clé secrète Binance |
| `GEMINI_API_KEY` | Oui | Votre clé API Google Gemini |
| `TRADING_MODE` | Recommandé | `DRY_RUN` (simulation par défaut) ou `LIVE` (argent réel) |
| `BINANCE_PROXY_URL` | Optionnel | Proxy HTTP/SOCKS5 hors-US pour éviter l'erreur Binance `HTTP 451` |
| `TELEGRAM_BOT_TOKEN` | Optionnel | Token du bot Telegram (via `@BotFather`) pour le bilan quotidien 16h00 GMT + alertes |
| `TELEGRAM_CHAT_ID` | Optionnel | Votre Chat ID Telegram destinataire des rapports et alertes |

*(Optionnel)* Dans **Variables**, vous pouvez définir `GEMINI_MODEL` (par défaut `gemini-flash-latest`, compatible `gemini-3.8-flash` et `gemini-3.5-flash-lite`).

### Étape 3 — Activer GitHub Actions & le Dashboard GitHub Pages
1. Allez dans l'onglet **Actions** → activez le workflow **PHOENIX-50 Heartbeat**.
2. Allez dans **Settings → Pages** → *Source* : `Deploy from a branch`, *Branch* : `main`, *Folder* : `/docs`.
3. Votre moniteur médical de survie est en ligne à `https://<votre-pseudo>.github.io/phoenix-50/`.

---

## Résoudre l'erreur Binance `HTTP 451 (Restricted Location)`

Les serveurs GitHub Actions gratuits sont souvent situés aux États-Unis, ce que `api.binance.com` bloque avec une erreur `HTTP 451`. PHOENIX-50 détecte cette erreur proprement **sans jamais la compter comme une mort financière**. Deux solutions natives sont intégrées :

1. **Proxy hors-US (le plus simple) :** Ajoutez le secret `BINANCE_PROXY_URL` (ex. `http://user:pass@proxy-eu.exemple.com:8080` ou `socks5h://...`).
2. **Runner Self-Hosted (VPS Europe / PC local) :** Exécutez `scripts/setup_runner.sh` sur votre serveur puis changez `runs-on: ubuntu-latest` en `runs-on: self-hosted` dans `.github/workflows/heartbeat.yml`.

---

## Tests Locaux

```bash
pip install -r requirements.txt
pytest -v
```
