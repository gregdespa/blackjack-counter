# Architecture

## Modules (monorepo)

| Dossier | Rôle |
|---|---|
| `rule_profiles/` | `RuleProfile` (Pydantic) + préréglages ; JSON exportés dans `presets/` |
| `shoe_tracker/` | cartes, composition 13×4, systèmes de comptage, journal d'évènements, machine à états |
| `decision_engine/` | croupier exact (Numba), solveur EV, stratégie de base générée, déviations, niveaux 1–4 |
| `sidebet_engine/` | Perfect Pairs, 21+3 exacts, registre extensible, Monte Carlo indépendant |
| `multi_hand_engine/` | état par place, Monte Carlo conjoint (moyenne + covariance, partage du croupier) |
| `bankroll_simulator/` | politiques de mise (plat, rampe, composition, Kelly…), allocation sous contraintes, EOR |
| `risk_engine/` | risque de ruine, drawdown, Kelly |
| `uncertainty_engine/` | niveaux de fiabilité, propagation Monte Carlo des cartes inconnues |
| `simulator/` | table de blackjack déterministe, vérité terrain privée, bruit de reconnaissance |
| `backtesting/` | sessions parallèles, études reproductibles, sensibilité du tracker |
| `vision/` | rendu de cartes, dataset augmenté, template/MLP-ONNX, détection, suivi, vidéos synthétiques |
| `backend/` | API FastAPI (+ `/vision/analyze`) |
| `extension/` | MV3 : cœur TS (miroir du Python), simulateur, workers, UI React |
| `models/` | ONNX, banque de gabarits, tables de stratégie, EOR |
| `benchmarks/`, `tests/`, `docker/`, `docs/` | |

Le moteur est volontairement implémenté **deux fois** (Python = référence, TypeScript = chemin rapide navigateur).
`scripts/export_golden.py` génère des vecteurs de référence que les tests TS doivent reproduire à 1e-9.

## Modèle d'évènements

`Event{id, type, ts, shoe_id, round_id, seat, slot, rank, suit, confidence, provenance, state_version, payload}`.
La clé de déduplication d'une carte est `(round_id, seat, slot)` : une carte vue 500 frames = un évènement ; deux
cartes identiques à deux emplacements = deux évènements.
Les corrections (`CORRECT`, `VOID`) et `UNDO_RESET` déclenchent une **reconstruction complète** depuis le journal.

## Machine à états du sabot

```
SHOE_UNKNOWN ──NEW_SHOE──► NEW_SHOE_CONFIRMED ──1ère carte──► SHOE_ACTIVE ──pénétration─► CUT_CARD_APPROACHING
SHOE_INITIALIZING (départ sur sabot neuf) ────────────────────────┘                             │
ACTIVE/CUT ──1 signal──► SHUFFLE_SUSPECTED ──2e signal distinct──► SHUFFLE_IN_PROGRESS ──shoe_loaded──► SHOE_CHANGE_PENDING
      ▲        carte sans nouveau signal / timeout                      │                               │
      └──────────────── (fausse alerte) ◄────────────────────────────────┴── carte + (≥2 signaux ET pen ≥ 25 % ou coupe vue)
                                                                           ⇒ NEW_SHOE auto ; sinon cartes **tamponnées** jusqu'à confirmation manuelle
n'importe quel état ──composition impossible──► TRACKING_INVALID ──RESUME/NEW_SHOE──►
```
* 208 cartes ⇒ seulement `CUT_CARD_APPROACHING` : **jamais** de réinitialisation sur le seul compte.
* `dealer_change` et `round_collect` sont journalisés et ignorés.
* Démarrage en milieu de sabot ⇒ `INDETERMINATE` tant qu'un nouveau sabot n'est pas déclaré ou estimé (`SET_DEALT` ⇒ `ESTIMATED`).

## Niveaux de décision

| Niveau | Contenu | Où | Coût typique |
|---|---|---|---|
| 1 | stratégie de base (table générée par le solveur) | thread principal | < 0,1 ms |
| 2 | + déviations Hi-Lo (I18/Fab 4) si les règles sont compatibles | thread principal | < 0,1 ms |
| 3 | EV exacte dépendante de la composition, approfondissement itératif sous budget | worker rapide | 1–40 ms |
| 4 | EV sur compositions plausibles (cartes inconnues) | backend, asynchrone | ~1,5 s |

## Fiabilité

`VALIDATED` (sabot entièrement observé, confiance ≥ 0,9) > `ESTIMATED` > `DEGRADED` > `INDETERMINATE` > `INVALID`.
Une confiance élevée du modèle de vision ne relève **jamais** le niveau du sabot.

## Audit de manche et compactage

* `ROUND_END` déclenche un **audit de structure** : emplacements (`slot`) non consécutifs, main (ou croupier) à une seule carte ⇒
  cartes distribuées mais non observées, comptées comme *inconnues* (la fiabilité baisse, l'incertitude du comptage augmente).
  Limite : une carte **mal lue avec une confiance élevée** n'est détectable que par impossibilité de composition.
* `compact(keep_shoes)` conserve le sabot courant, les `keep_shoes−1` derniers archivés et un sabot **ancre** ; le reste du journal
  est versé au puits (SQLite côté backend, IndexedDB côté extension) puis supprimé. `rebuild()` repart de l'ancre.
  Mémoire bornée quelle que soit la durée ; l'export concatène puits + journal en mémoire.
