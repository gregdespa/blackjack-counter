# PLAN.md — plan technique et décisions

> Ce plan a été écrit **après** l'inspection de l'environnement réel et mis à jour avec les décisions prises sur
> mesures. Là où une technologie du cahier des charges n'a pas été retenue, la raison mesurée est indiquée.

## 0. Environnement réellement inspecté

| | Valeur |
|---|---|
| Machine d'exécution | Linux x86_64, 4 cœurs, 16 Go RAM (conteneur cloud) — **pas** le Mac de l'utilisateur |
| Python / Node / Rust | 3.13 / 22 / 1.97 |
| Docker | CLI + Compose v5 présents, **démon absent** : images non construites ici |
| Chrome | Chromium 1243 (Playwright) ; pas de Chrome macOS, pas de WebGPU matériel |
| Réseau | HTTPS via proxy ; PyPI/npm OK ; download.pytorch.org et wizardofodds.com bloqués |

Conséquence : tout ce qui dépend du Mac (version de macOS/Chrome, Docker Desktop, WebGPU, Apple Silicon)
est livré sous forme de scripts de détection (`scripts/install.sh`) et **non mesuré**.

## 1. Ordre de développement suivi

1. Infrastructure Docker → écrite, `docker compose config` valide, **non construite** (pas de démon).
2. Simulateur déterministe (Python + TypeScript) → fait, validé contre le solveur exact.
3. Composition du sabot → fait (matrice 13×4, 416 cartes, invariants testés).
4. Changements de sabot → machine à 9 états, signaux concordants, tampon, annulation, undo.
5. Validation mathématique → exacte vs Monte Carlo vs simulateur vs valeurs de référence.
6. Moteur décisionnel A/B/C + niveaux 1-4 → fait.
7. Side bets (Perfect Pairs, 21+3 exacts ; registre extensible).
8. Multi-places → covariance par Monte Carlo conjoint, allocation sous contraintes.
9. Vision → rendu synthétique, template matching **et** MLP→ONNX comparés, suivi temporel.
10. Extension Chrome MV3 (React/Vite/Tailwind strict TS) → construite et testée dans Chromium réel.
11. Latence → mesurée (p50/p95/p99) ; deux défauts réels trouvés et corrigés (voir VALIDATION.md).
12. Longue durée → soak accéléré Python/Node/navigateur.
13. Backtesting → études reproductibles (`backtesting/studies.py`).
14. Documentation.

## 2. Choix technologiques — comparés, pas supposés

| Techno du cahier | Décision | Preuve / raison |
|---|---|---|
| TypeScript strict, React, Vite, Tailwind, MV3, Side Panel | **retenu** | build 346 Ko, e2e Chromium OK |
| Web Workers | **retenu** (2 workers) | un calcul de 1–2 s sur le même worker retardait toutes les décisions → worker « lourd » séparé et *terminé* à l'obsolescence |
| IndexedDB | **retenu** | reprise de session testée (reload) |
| WebAssembly / Rust / SIMD / wasm-bindgen | **non retenu** | le solveur TS exact tient dans le budget (voir `docs/benchmarks_ts.json`) ; le coût dominant de la latence perçue est le frame de rendu (≈16 ms) et le budget volontaire de 40 ms, pas le calcul |
| WebGPU / ONNX Runtime Web | **non retenu** | aucun modèle de vision ne tourne dans le navigateur ; la vision est servie par le backend local (ONNX Runtime CPU). Sonde WebGPU affichée dans le panneau Performance |
| Chrome Tab Capture / Offscreen | **non implémentés (volontaire)** | la capture d'onglet servirait surtout à analyser un casino en ligne réel, hors du périmètre autorisé ; l'import MP4 local suffit. Aucune permission superflue : `sidePanel` seul |
| FastAPI, Pydantic, NumPy, SciPy, Numba, OpenCV, ONNX Runtime, SQLite, WebSocket | **retenus** | tous utilisés et testés |
| PyTorch | **non utilisé** | `download.pytorch.org` bloqué ici ; MLP scikit-learn → ONNX à la place (voir LIMITATIONS) |
| PyO3 / Maturin | **non retenu** | Numba suffit : distribution du croupier ≈ 7 µs |
| YOLO | **non retenu** | cartes planes sur tapis : détection par contours + rectification + classification de coin (0,03–0,3 ms) |
| OCR spécialisé | **non évalué** | pas de moteur OCR installé ; template matching et MLP couvrent le besoin |

## 3. Architecture critique (latence)

```
vidéo/simulateur ─► détection+rectification ─► classif. (ONNX/template) ─► suivi temporel (1 évènement/carte)
        ─► journal d'évènements ─► ShoeTracker (composition 13×4, états) ─► décision L1/L2 (tables, synchrone)
        ─► worker rapide : L3 exact (itératif, budget) + side bets exacts ─► rendu
        └► worker lourd (mise optimale) – terminé si l'état change
backend FastAPI : reçoit seulement des évènements légers (+ MP4 local sur demande explicite)
```
Chaque résultat porte `shoe_id`, `round_id`, `state_version` ; un résultat dont la version n'est plus courante
est abandonné (worker) ou marqué `stale` (API).

## 4. Critères d'acceptation et statut

Voir `README.md` (tableau « fonctionnalités opérationnelles ») et `docs/VALIDATION.md` (chiffres réels).
