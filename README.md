# Blackjack Vision Lab

Laboratoire **local** d'analyse du blackjack : simulateur interactif en argent fictif, vidéos importées dont l'analyse est
autorisée, suivi exact de la composition du sabot, décisions optimales (stratégie de base, déviations Hi-Lo, espérance
dépendante de la composition), side bets exacts (Perfect Pairs, 21+3), allocation de capital virtuel, backtesting massif.
Extension Chrome (panneau latéral) + backend FastAPI Docker.

> **Périmètre.** Simulateurs, vidéos autorisées, argent fictif. Aucun placement de mise, aucun clic automatisé, aucune connexion
> à un casino réel, aucune capture d'onglet, aucun mécanisme de dissimulation. Les probabilités ne sont jamais des prédictions
> de la prochaine carte.

## État honnête du projet (à lire d'abord)

* Tout a été développé et **testé sur Linux x86_64 (4 cœurs)**, pas sur ton Mac. **Docker n'a pas pu être exécuté** (pas de démon
  dans l'environnement de développement) : les images ne sont pas vérifiées ici ; `docker compose config` valide la syntaxe, le CI
  construit l'image backend en amd64 + arm64. Le premier `make start` chez toi est le vrai test.
* Chrome macOS, Apple Silicon, WebGPU : **non mesurés**. Aucun modèle de vision ne tourne dans le navigateur ; l'import vidéo passe par le backend local.
* La vision est évaluée sur des **cartes synthétiques** : sur de vraies vidéos la précision sera plus basse (voir `docs/LIMITATIONS.md`).
* Pas de session de plusieurs heures en temps réel : remplacée par des soaks accélérés (millions d'évènements).
* Des défauts réels ont été trouvés pendant la validation, puis corrigés : liste dans `docs/VALIDATION.md`.

## Lancement

Prérequis : Docker Desktop (version Apple Silicon sur Mac M-series), Chrome ≥ 114.

```bash
make setup          # vérifie macOS / CPU / RAM / Chrome / Docker, crée .env, construit les images
docker compose up --build -d
```

Équivalent : `make start`. Le dossier `extension/dist/` est généré sur ta machine par le service `extension`.
Le backend écoute sur `127.0.0.1:8000` uniquement ; santé : `curl http://127.0.0.1:8000/health` ; doc OpenAPI : `http://127.0.0.1:8000/docs`.

Autres commandes :

```bash
make stop           # arrêter
make test           # pytest + typecheck + vitest dans Docker
make benchmark      # latences Python + TypeScript -> docs/benchmarks_*.json
make train          # régénère dataset synthétique, réentraîne et exporte les modèles ONNX
make simulate       # études Monte Carlo -> docs/backtest_results.json
make extension      # reconstruit extension/dist
make logs           # journaux du backend
```

Sans Docker : `make local-test`, `make local-extension`, `make local-backend` (Python ≥ 3.12 + `pip install -r backend/requirements-test.txt`, Node ≥ 20).

### Installer l'extension

1. `chrome://extensions` → activer **Mode développeur**.
2. **Charger l'extension non empaquetée** → choisir `extension/dist/`.
3. Cliquer l'icône de la barre d'outils : le **panneau latéral** s'ouvre.
4. (Optionnel) backend démarré : le voyant « backend on » passe au vert ; sans backend, le simulateur et tous les calculs rapides fonctionnent.

## Utilisation

* **Start → Deal** : le simulateur distribue ; pour chaque place que tu contrôles, l'action recommandée s'affiche en très gros
  caractères (**HIT** orange · **STAND** vert · **DOUBLE** bleu · **SPLIT** violet · **SURRENDER** rouge · **INDETERMINATE** gris),
  la main active est entourée. La décision est recalculée après chaque carte validée. Détails mathématiques : section dépliable.
* **NEW SHOE** (toujours visible, `Shift+N`) : archive le sabot, réinitialise les 52 compteurs, RC, TC, pénétration et annule les calculs obsolètes.
  *Undo reset* restaure le sabot précédent. *Confirm shuffle / Shuffle started / Cancel shuffle* pilotent la machine à états.
* **Mode Compact / Advanced**, raccourcis configurables (`Shortcuts`), places 1–7 (`Seats`), profil de règles (`Rules`),
  erreurs de reconnaissance et fautes injectables (`Sim noise`), correction manuelle d'un évènement (`Manual correction`),
  `Replay`, `Export` / `Import` du journal, `Video…` (MP4 local, analysé par le backend local).
* Le panneau *Performance* affiche p50/p95/p99 de chaque étape, mesurées dans ton navigateur.

## Fonctionnalités

| Fonction | Statut | Preuve |
|---|---|---|
| Composition 13×4 (416 cartes), invariants, incertitude | ✅ | `tests/test_shoe_tracker.py`, `extension/tests/tracker.test.ts` |
| Machine à états du sabot (9 états), signaux concordants, tampon, undo | ✅ | idem |
| Journal d'évènements, corrections → recalcul, reconstruction | ✅ | idem |
| Audit de manche (cartes manquées) + compactage (mémoire bornée) | ✅ | tests + soaks |
| Comptage Hi-Lo, KO, Hi-Opt I/II, Omega II, Wong Halves, Zen, as, couleurs, composition complète | ✅ | `docs/MATH.md` |
| Stratégie de base générée par règles (5 profils) | ✅ | 28/28 cellules = table publiée |
| Déviations Hi-Lo (I18 + Fab 4) gardées par compatibilité de règles | ✅ Hi-Lo seulement | audit 20/20 |
| EV exacte dépendante de la composition (stand/hit/double/surrender, assurance, even money) | ✅ | simulateur 4σ, TS = Python 1e-9 |
| Split dépendant de la composition | ⚠️ approximation bornée, marquée `exact=false` | `test_sim_vs_solver.py` |
| Niveaux 1–4, budget, annulation, version d'état | ✅ (L4 via backend) | tests API + worker |
| Perfect Pairs, 21+3 exacts + Monte Carlo + variance + incertitude | ✅ | 4,0964 % / 3,7039 % |
| Autres side bets (Top 3, Hot 3, Bust It, Lucky Lucky, Buster, Any Pair, Lucky Ladies) | ❌ non implémentés / non vérifiés — **rien n'est inventé** | `docs/LIMITATIONS.md` |
| Multi-places (corrélation via le croupier), allocation sous contraintes, Kelly, incertitude | ✅ | `tests/test_multi_risk.py` |
| Vision : rendu synthétique, template + MLP→ONNX, détection, suivi, import MP4 | ✅ sur cartes synthétiques | `docs/RESULTS.md` |
| Extension MV3 (React/Vite/Tailwind, strict TS), workers, IndexedDB, e2e Chromium | ✅ | `extension/e2e/run.cjs` |
| API FastAPI + WebSocket (16 endpoints) | ✅ | `tests/test_api.py` |
| Docker / compose / Makefile / CI | ⚠️ écrits, non exécutés ici | `docker compose config` |
| Tab Capture, Offscreen, WebGPU, WASM/Rust, PyTorch | ❌ volontairement non utilisés (voir `PLAN.md`) | |

## Résultats réels

| Suite | Résultat (dernière exécution complète) |
|---|---|
| `pytest tests` (Python : maths, tracker, décision, side bets, multi-places, API, vision, simulateur vs solveur) | **126 passés, 0 échec** (109 s) |
| `tsc --noEmit` (TypeScript strict) | **0 erreur** |
| `vitest run` (cœur TS vs vecteurs Python à 1e-9, tracker, simulateur, worker, compactage) | **159 passés, 0 échec** |
| `extension/e2e/run.cjs` (extension **construite** chargée dans Chromium, 21 vérifications) | **PASS**, aucune erreur console/CSP |
| `docker compose config` | valide (images **non construites** ici : pas de démon) |

Principaux chiffres (détail et tableaux complets dans [`docs/RESULTS.md`](docs/RESULTS.md)) :

**Mathématiques**
* Perfect Pairs 8 jeux 25/12/6 : avantage maison **4,0964 %** ; 21+3 : **3,7039 %** (références ≈ 4,10 % / 3,70 %), recoupés par formules fermées et Monte Carlo.
* Avantage de départ stratégie de base (8 j, S17, DAS, 3:2) : simulateur 24 M de manches **-0.474 %** [-0.516 ; -0.432] ; optimum exact par composition : **−0,428 %**.
* Table de stratégie générée = table publiée (28/28) ; déviations Hi-Lo cohérentes avec le solveur (20/20).

**Backtesting** (capital virtuel 1000 u., 6 M de manches par ligne, détail dans RESULTS.md)
* Basic + mise plate : -0.54 % / manche ; Hi-Lo + étalement 1-8 : -0.36 % ; Hi-Lo + back-counting : +0.11 % ; mise par composition (demi-Kelly, abstention possible) : **+0.30 %** (+0.61 % par unité misée, abstention 77 %).
* À **50 % de pénétration**, un simple étalement Hi-Lo améliore l'EV (−0,36 % contre −0,54 %) mais elle **reste négative** ; seuls le back-counting ou le dimensionnement par composition avec abstention passent en positif, et l'effet de la pénétration domine (étalement 1-8 : de -0.45 % à 40 % à +0.34 % à 85 %).
* Hors-échantillon : le meilleur paramétrage choisi en échantillon (-0.09 %) donne -0.17 % sur graines indépendantes : l'optimisme de sélection est mesuré, pas ignoré.

**Objectifs de performance du cahier des charges vs mesures (cette machine, pas ton Mac)**

| Objectif | Mesuré |
|---|---|
| Analyse vidéo ≥ 30 FPS | pipeline complet **549 FPS** sur vidéo synthétique 960×540 (78 % d'images identiques ignorées) |
| Inférence visuelle < 20 ms (médiane) | classification d'un coin **0.03 ms** (ONNX) / 0.42 ms (template) ; frame complète détection+classif. **4.7 ms** p50, 6.3 ms p95 |
| Mise à jour du sabot < 1 ms | **0.0041 ms** p95 (Python), 0.0017 ms (TS) |
| Réponse de référence < 5 ms | **0.0025 ms** p95 (TS) ; aller-retour API 4.7 ms p50 / 6.0 p95 |
| Side bets < 30 ms | 21+3 : **0.22 ms** p95 (TS), 1.00 ms (Python) |
| 1ʳᵉ réponse après carte < 50 ms | **10.4 / 17.6 / 18.0 ms** (p50/p95/p99, jusqu'au paint, Chromium, n=32) |
| Latence totale p95 < 150 ms | **47.3 ms** p95 jusqu'au paint de la réponse L3 complète de la main active (Chromium, **n=18 seulement**, donc indicatif) |

**Vision (cartes synthétiques, styles jamais vus à l'entraînement)** : carte complète 97.6 % (template), 97.1 % (MLP-ONNX) ; sur vidéo de 89 cartes : 89/89 évènements, composition exacte, 0 faux positif (les deux méthodes) ; avec augmentation dure ×1,6 : 68 % / 64 %.

**Mémoire (soak accéléré)** : sans compactage +472 Mo / M évènements (Python) et +365 Mo (Node) ; **avec compactage pente ≈ 0** (Python 293 Mo constant, Node 11.9 → 11.2 Mo après 300000 manches ; Chromium : tas plat ≈ 4.8 Mo après 260100 manches en 4 min).

**Tracker et erreurs de reconnaissance** : une carte manquée silencieusement n'est plus « VALIDATED » (audit de manche) ; une carte **mal lue avec une confiance élevée** reste invisible tant que la composition n'est pas impossible (limite documentée).

## Limitations restantes

Voir [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md). En bref : cartes synthétiques seulement ; cartes chevauchées non gérées ; pas de CNN ; split approché ;
déviations Hi-Lo seulement ; règles non vérifiées sur une source en ligne ; Docker / macOS / WebGPU non testés ici ; pas de soak de plusieurs heures en temps réel ;
en mode vidéo, aucun signal de mélange n'est produit par la vision (confirmation manuelle ou `NEW SHOE`).

## Optimisations encore envisageables

* Réentraîner un CNN sur des captures réelles de la source autorisée ; gérer les cartes en éventail (détection « coin d'abord »).
* Inférence vision dans le navigateur (ONNX Runtime Web + WebGPU) une fois un modèle validé sur données réelles.
* Table de transposition partagée pour le solveur TS (clés numériques au lieu de chaînes) ; WASM seulement si les budgets ne sont plus tenus.
* Déviations pour d'autres systèmes (avec références vérifiées) ; split exact par énumération conjointe.
* Compaction par SQLite côté extension (OPFS) et reprise de table simulée.

## Structure

`rule_profiles/ shoe_tracker/ decision_engine/ sidebet_engine/ multi_hand_engine/ bankroll_simulator/ risk_engine/ uncertainty_engine/
simulator/ backtesting/ vision/ backend/ extension/ models/ datasets/ benchmarks/ tests/ docker/ docs/ scripts/` — voir `docs/ARCHITECTURE.md`,
`docs/MATH.md`, `PLAN.md`.
