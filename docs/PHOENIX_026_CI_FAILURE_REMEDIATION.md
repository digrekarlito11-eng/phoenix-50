# PHOENIX-026 — Diagnostic et Correction de l'Échec CI

## 1. Identification

- **Branche source (PHOENIX-025) :** `development/phoenix-025-coordinated-remediation` (`418a109a3b2a9275abd80e96db039c0cb5986c3c`, PR `#39`)
- **Exécution CI en échec :** https://github.com/digrekarlito11-eng/phoenix-50/actions/runs/47428456940
- **Branche de remédiation dédiée :** `development/phoenix-026-ci-remediation`
- **Invariants respectés :** `main` non modifié, PR `#39` non fusionnée, aucun secret modifié/affiché, aucun workflow de production déclenché, aucun ordre réel, aucun mode `LIVE`.

---

## 2. Diagnostic de l'Échec CI

### Étape CI en échec
- Workflow : `PHOENIX-50 simulation tests` (`.github/workflows/simulation-tests.yml`)
- Job : `simulation`
- Étape : `Run python -m pytest -q`

### Message d'erreur complet
```text
FAILED tests/test_phoenix021_preservation.py::test_main_reconciliation_is_known_to_delete_phi_controls_without_recording_merge
subprocess.CalledProcessError: Command '['git', 'diff', '--name-status', 'HEAD..origin/main']' returned non-zero exit status 128.
1 failed, 173 passed in 45.00s
```

### Cause racine établie
- Dans `.github/workflows/simulation-tests.yml`, l'étape `actions/checkout@v4` ne spécifiait pas `fetch-depth: 0` (elle utilisait le défaut `fetch-depth: 1`, clone superficiel mono-branche de la tête de PR).
- En conséquence, la référence distante `origin/main` n'existait pas dans `.git/refs/remotes/origin/` sur le runner GitHub Actions.
- Le test `tests/test_phoenix021_preservation.py::test_main_reconciliation_is_known_to_delete_phi_controls_without_recording_merge`, qui exécute `git diff --name-status HEAD..origin/main`, a donc échoué avec le code retour Git `128` (`unknown revision`).
- **Confirmation d'absence d'autre cause :** l'échec ne provenait ni des dépendances, ni de Python 3.12, ni de `data/state.json`, `data/memory.json` ou `data/intellect.json` (les 173 autres tests ont tous réussi en CI).

### Reproduction locale
Reproduit à l'identique dans un clone superficiel mono-branche (`/tmp/phoenix-026-shallow-repro`, supprimé après diagnostic) :
```bash
git clone --depth 1 --single-branch --branch development/phoenix-025-coordinated-remediation file:///home/antigravity/phoenix-50 /tmp/phoenix-026-shallow-repro
cd /tmp/phoenix-026-shallow-repro
python3 -m pytest tests/test_phoenix021_preservation.py -q
# -> FAILED: subprocess.CalledProcessError: Command '['git', 'diff', '--name-status', 'HEAD..origin/main']' returned non-zero exit status 128.
```

---

## 3. Correction Appliquée & Fichiers Modifiés

- **`.github/workflows/simulation-tests.yml` :** ajout de `fetch-depth: 0` sous `actions/checkout@v4` afin que l'historique complet et la référence `origin/main` soient présents sur le runner CI. Le test de préservation s'exécute ainsi de manière 100 % authentique contre `origin/main`, sans affaiblissement ni masquage.
- **`tests/test_phoenix026_ci_regression.py` :** ajout d'un test de régression vérifiant la présence explicite de `fetch-depth: 0` dans `.github/workflows/simulation-tests.yml`.
- **`docs/PHOENIX_026_CI_FAILURE_REMEDIATION.md` :** présent rapport d'audit et de remédiation.

---

## 4. Synthèse Structurée

- **Ce qui a fonctionné :**
  - Les 173 autres tests de la suite en CI ;
  - La reproduction locale exacte de l'erreur `128` sur clone superficiel ;
  - L'ensemble de la validation locale après correction (**175 passed**, `compileall` OK, `PRESERVATION OK`, campagnes `DRY_RUN` 1k/5k/10k avec 0 erreur).
- **Ce qui a échoué :**
  - 1 seul test sur le run CI `47428456940` : `test_main_reconciliation_is_known_to_delete_phi_controls_without_recording_merge` (`exit status 128`).
- **Pourquoi cela a échoué :**
  - Clone superficiel (`fetch-depth: 1` par défaut) dans `simulation-tests.yml` ne récupérant pas `origin/main`.
- **Ce qui a été corrigé :**
  - Ajout de `fetch-depth: 0` dans `.github/workflows/simulation-tests.yml` et ajout du test de régression `tests/test_phoenix026_ci_regression.py`.
- **Ce qui reste à vérifier :**
  - Résultat de la nouvelle exécution CI GitHub Actions sur la PR brouillon `development/phoenix-026-ci-remediation` et audit indépendant par Codex.

---

## 5. Résultats des Tests (Avant / Après Correction)

| Phase | Commande / Contexte | Résultat |
| --- | --- | --- |
| **Avant correction (CI `47428456940`)** | `python -m pytest -q` sur GitHub Actions | **FAIL** — `1 failed, 173 passed in 45.00s` (`exit 128` sur `HEAD..origin/main`) |
| **Avant correction (repro locale shallow)** | `python3 -m pytest tests/test_phoenix021_preservation.py -q` | **FAIL** — `1 failed, 1 passed in 0.18s` (erreur `128` identique) |
| **Après correction (préservation)** | `python3 scripts/check_preservation.py --worktree` | **PASS** — `PRESERVATION OK: HEAD (7 critical paths)` |
| **Après correction (compilation)** | `python3 -m compileall -q src scripts tests` | **PASS** — Exit `0` |
| **Après correction (suite complète)** | `python3 -m pytest -q` | **PASS** — **175 passed, 0 failed, 0 skipped** (`119.19s`) |
| **Après correction (DRY_RUN 1 000)** | `python3 scripts/long_dry_run.py --cycles 1000 --seed 20261204 --json` | **PASS** — `100/100`, `5` crashs/reprises/rejeux, `1000` invariants, `errors=[]` |
| **Après correction (DRY_RUN 5 000)** | `python3 scripts/long_dry_run.py --cycles 5000 --seed 20261204 --json` | **PASS** — `500/500`, `27` crashs/reprises/rejeux, `5000` invariants, `errors=[]` |
| **Après correction (DRY_RUN 10 000)** | `python3 scripts/long_dry_run.py --cycles 10000 --seed 20261204 --json` | **PASS** — `1000/1000`, `54` crashs/reprises/rejeux, `10000` invariants, `errors=[]` |

---

## 6. Vérifications Impossibles & Risques Résiduels

- **Vérifications impossibles :** exécution en mode `LIVE`, ordres réels Binance, appels réseau réels Binance/Gemini/Telegram (strictement interdits par la mission).
- **Risques résiduels :**
  - Les commits automatiques `heartbeat: update survival state [skip ci]` sur `main` continuent de faire avancer `data/*.json` jusqu'à la fusion humaine finale.
  - Le temps de checkout CI augmente légèrement (quelques secondes) avec `fetch-depth: 0`, ce qui est négligeable face à la garantie d'intégrité du test de préservation.

---

## 7. Verdict GO / NO-GO

- **Remédiation CI & Préservation des contrôles :** **GO**
- **Validation locale (175 tests + DRY_RUN 1k/5k/10k) :** **GO**
- **Handoff Codex (audit indépendant) :** **GO**
- **Fusion automatique `main` :** **NO-GO** *(approbation humaine obligatoire)*
- **Activation `LIVE` :** **NO-GO absolu**
