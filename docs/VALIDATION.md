# VALIDATION — ce qui a été vérifié, comment, et ce qui s'est avéré faux

Les chiffres de performance, de vision, de backtesting et de mémoire sont dans [`RESULTS.md`](RESULTS.md)
(générés depuis les JSON). Ici : la **méthode** et le **journal des défauts réels** trouvés pendant la validation.

## 1. Chaîne de preuves mathématiques

| Quoi | Méthode indépendante | Résultat |
|---|---|---|
| Perfect Pairs 8 jeux 25/12/6 | énumération exacte + formule fermée `P(même rang)=31/415` + Monte Carlo (4σ) | avantage maison **4,0964 %** (réf. ≈ 4,10 %) |
| 21+3 8 jeux 5/10/30/40/100 | énumération des 52³ triplets + formules fermées (brelan, brelan assorti) + classifieur Python indépendant sur les 140 608 triplets + Monte Carlo | **3,7039 %** (réf. ≈ 3,70 %) |
| Conventions de l'as | tests dédiés : A-2-3 et Q-K-A = suite, K-A-2 ≠ suite | OK |
| Distribution du croupier | somme = 1 ; p(BJ\|As) = 128/415 ; S17/H17 ; peek/ENHC | OK |
| EV stand/hit/double | **simulateur** (code distinct, règles recodées) sur 2,4 M de manches × 3 politiques fixes, 4σ | OK (S17/3:2 et H17/6:5) |
| EV split | simulateur : l'approximation d'indépendance du solveur reste < 0,4 % d'EV | borné, marqué `exact=false` |
| Stratégie de base générée | table 8 jeux S17 DAS retranscrite de mémoire (28 lignes) | 28/28 identiques |
| Déviations Hi-Lo (I18 + Fab 4) | solveur exact sur compositions synthétiques à `TC = indice ± 2,5` | 20/20 cohérentes (`deviation_audit.json`) |
| Avantage maison de départ | solveur CD-optimal **−0,428 %** vs simulateur stratégie par total sur 24 M de manches **−0,474 % [−0,516 ; −0,432]** | écart ≈ 0,05 pt = différence attendue « par total » vs « optimum » |
| Moteur TS vs Python | 88 vecteurs EV + 24 croupier + side bets + comptage + `roundEV`, tolérance 1e-9 | identiques |
| Pas de fuite d'information future | la vérité terrain du simulateur n'est lisible que par `sim/validation.ts` ; le tracker n'est alimenté que par les cartes visibles ; test : composition du tracker = vérité après plusieurs sabots | OK |

## 2. Défauts réels découverts par la validation (et corrigés)

1. **Segfault Numba** : récursion + `cache=True` → remplacé par un DFS itératif à pile explicite.
2. **Simulateur : −0,646 % au lieu de ≈ −0,45 %** sur 24 M de manches. Cause : après un split, les mains à 2 cartes
   utilisaient la table « sans double » (pas de DAS, pas de re-split). Corrigé (→ −0,492 % puis −0,474 % à 24 M) ; ajout de
   `test_sim_vs_solver.py`, qui compare simulateur et solveur exact *à politique fixe*.
3. **Vision : faux positif sur dos de carte** : son cadre blanc passait le filtre de « carte ». Ajout d'un test de proportion de papier dans le quadrilatère.
4. **Vision : template matching inutilisable en vidéo (rappel 2 %)** : probabilités non calibrées → jamais de confirmation temporelle.
   Température réglée sur le split de validation → 47/47 évènements.
5. **Latence : un calcul d'allocation de plusieurs secondes bloquait les décisions** (même worker, annulation par message
   impossible pendant un calcul synchrone). Worker « lourd » séparé, **terminé** dès que l'état change ; test d'annulation du worker.
6. **Métrologie** : « latence totale » p95 = 1,2 s était un artefact (enregistrée à chaque recalcul, pas à chaque carte, et sans le rendu).
   Mesure refaite : de l'évènement carte jusqu'au *paint* de la main active.
7. **Surestimation de la fiabilité** : avec 5 % de cartes manquées silencieusement, composition fausse de 5,5 cartes mais fiabilité `VALIDATED` à 100 %.
   Ajout d'un **audit de structure de manche** (trou de `slot`, main à une carte, carte cachée jamais retournée ⇒ cartes inconnues) :
   `VALIDATED` tombe à 42 % (1 %) et 9 % (5 %), proportionnellement à l'erreur réelle.
8. **Croissance mémoire non bornée** (journal, références de cartes, sabots archivés, liste d'avertissements) : ≈ 470 Mo / million d'évènements.
   Ajout du **compactage au changement de sabot** (état d'ancrage + versement vers SQLite/IndexedDB) et plafonnement des avertissements :
   pente ≈ 0 sur 2–3 M d'évènements ; reconstruction après compactage identique (tests Python + TS).
9. **Modèle EOR** : un modèle linéaire en *comptes retirés* est mal posé (l'EV dépend des proportions). Reformulé en proportions : erreur RMS 0,22 pt.
10. **Étude du tracker** : une politique d'opérateur naïve (« nouveau sabot » après une lecture impossible, en plein sabot) laisse le suivi
    *bloqué* en `SHOE_CHANGE_PENDING` avec des cartes tamponnées. Ce n'est pas un bug du tracker (il refuse d'auto-confirmer sous 25 % de
    pénétration sans signal de coupe) mais le comportement est documenté et la politique correcte (reprise + carte inconnue + confirmation) est mesurée.

## 3. Scénarios obligatoires du cahier des charges

| Scénario | Test |
|---|---|
| carte visible 500 frames | `test_card_visible_500_frames…` (vision, bruit par frame) ; `tracker` (500 soumissions) |
| deux cartes identiques de jeux différents | vision + tracker (`counts[A♠]=6`) |
| carte occultée (main qui balaie) | `test_occlusion_by_hand_does_not_double_count` |
| rang / enseigne mal reconnus | bruit du simulateur ; `CORRECT` ; fiabilité `ESTIMATED` si confiance < 0,9 |
| carte manquée | audit de manche ; étude du tracker |
| plusieurs places, plusieurs splits | simulateur (4 mains, re-split), covariance inter-places > 0 |
| changement de résolution (×0,7 / ×1 / ×1,3) | `test_resolution_change_and_zoom` |
| changement de croupier sans changement de sabot | `dealer_change` ignoré |
| nouveau sabot ≈ 208 / avant / après le seuil | 208 ⇒ aucune réinitialisation ; 20 cartes ⇒ confirmation manuelle ; 300 cartes ⇒ auto ; coupe vue à 120 ⇒ auto |
| faux évènement de mélange | `SHUFFLE_SUSPECTED` annulé par la suite du jeu |
| réinitialisation manuelle / annulation | `NEW_SHOE`, `UNDO_RESET` (Python, TS, e2e) |
| début en milieu de sabot | `INDETERMINATE` → `ESTIMATED` (`SET_DEALT`) → `VALIDATED` (nouveau sabot) |
| backend Docker indisponible | e2e exécuté **sans backend** : décisions L1–L3, side bets, simulateur fonctionnels |
| WebGPU indisponible | sonde affichée ; aucune dépendance |
| arrêt et reprise de l'extension | rechargement de page + bandeau « Resume » (IndexedDB) |
| résultat mathématique obsolète | annulation du worker par version ; API `stale: true` |
| session de plusieurs heures | **soak accéléré** (millions d'évènements) ; *pas* de run de plusieurs heures en temps réel |
