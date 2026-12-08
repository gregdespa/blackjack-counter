# Documentation mathématique

Notation : `c[r,s]` = nombre de cartes restantes de rang `r` (A…K) et d'enseigne `s` ; `N = Σ c`.
Les valeurs de blackjack agrègent les rangs : `n_v` pour `v ∈ {1..10}` (A = 1, figures = 10).

## 1. Composition et comptage

* Sabot initial : `c[r,s] = D` (D = nombre de jeux), `N = 52 D`. Chaque carte validée retire 1 de `c[r,s]` ;
  un compte négatif ou > D ⇒ `TRACKING_INVALID`.
* Cartes distribuées *estimées* = observées + inconnues marquées + (cartes avant le début du suivi, si estimées).
* Running count `RC = IRC + Σ_r tag[r]·(4D − Σ_s c[r,s])`. IRC = 0 sauf KO : `−4(D−1)`.
* True count `TC = RC / jeux_restants`, `jeux_restants = N/52` arrondi au demi-jeu le plus proche (≥ 0,5) pour le
  TC « pratique » ; la valeur exacte (non arrondie) est toujours fournie.
* Incertitude : `σ_RC = sqrt( Var(tag) · k · (N−k)/(N−1) )` pour `k` cartes distribuées non observées
  (tirage sans remise dans la distribution restante).
* Systèmes : Hi-Lo, KO (non équilibré), Hi-Opt I/II, Omega II, Wong Halves, Zen ; compteur d'as séparé (excès d'as
  vs attendu) et de couleurs (déséquilibre) ; *Full Composition* = la matrice elle-même.
  Test : somme des tags × 4 = 0 pour tous les systèmes équilibrés.

## 2. Distribution du croupier (exacte)

Pour une carte visible `u` et le multiensemble restant `n`, on énumère **toutes** les séquences de tirage sans
remise jusqu'à l'arrêt (≥ 17, avec règle S17/H17), pondérées par `Π n_v/N` (DFS itératif Numba, ~7 µs).
Issues : 17, 18, 19, 20, 21, bust, blackjack naturel.
Avec *peek* (`u ∈ {A,10}`), le joueur n'agit que si le croupier n'a pas de naturel : les 6 probabilités sont
**conditionnées** : `p_i / (1 − p_BJ)`. Sans peek (ENHC) le naturel du croupier coûte la mise engagée
(ou la mise initiale seulement si `enhc_original_bet_only`).

## 3. Espérance par action (moteur C)

Unité : **1 unité de mise initiale** ; les EV incluent les mises supplémentaires (double = ×2, split = 2 mains).

* `STAND(t)` : `EV = P(bust) + Σ_{d<t} P(d) − Σ_{d>t} P(d)` (égalité = 0).
* `HIT` : `Σ_v (n_v/N) · V(h+v, n − e_v)` avec `V = max(STAND, HIT)` mémoïsé sur (total, as, multiensemble, profondeur).
  La troncature à profondeur `k` remplace le « hit » restant par « stand » ⇒ **minorant** de la vraie EV de HIT.
* `DOUBLE` : `2 · Σ_v (n_v/N) · EV_stand(h+v)` (bust = −2), sous les restrictions du profil.
* `SPLIT` : deux mains issues de la paire, la 2ᵉ évaluée sur la composition restante après les **deux** cartes de la paire
  (**approximation d'indépendance** entre sous-mains), DAS, re-split jusqu'à `max_split_hands`, as : 1 carte.
  Toujours marqué `exact = false` ; audité par le simulateur (`tests/test_sim_vs_solver.py`).
* `SURRENDER = −0,5` (profil `late`, hors ENHC).
* Assurance (mise 0,5 payée 2:1) : `EV = 0,5·(3p − 1)`, `p = n_10/N` ; positive ssi `p > 1/3`.
  Even money = +1 garanti contre `payout·(1 − p_BJ)`.
* Fiabilité : `exact` ssi HIT/DOUBLE/STAND ne sont pas tronqués ; **arrêt anticipé rigoureux** : si HIT gagne déjà à une
  profondeur tronquée, sa vraie EV ne peut que croître ⇒ la décision est finale.

Les EV sont **conditionnelles au non-naturel du croupier** quand il y a peek ; l'EV globale d'une manche vaut
`(1 − p_BJ)·EV_cond − p_BJ` (hors naturel du joueur).

## 4. Stratégie de base générée

Pour chaque classe (dur, souple, paire) et carte du croupier, moyenne des EV de chaque action sur les combinaisons
de deux cartes qui forment la classe, pondérées par leur probabilité sur le sabot neuf ; l'action de plus grande EV
moyenne est retenue (stratégie « par total »). Table complémentaire « sans double » pour les mains à ≥ 3 cartes.
Si l'action tabulée est illégale, repli sur la meilleure action HIT/STAND du total (jamais un HIT aveugle).

## 5. Déviations (moteur B)

Indices Hi-Lo I18 + Fab 4, appliqués seulement si `applicable(rules)` (S17, 4–8 jeux, peek, DAS, 3:2).
Audit : pour chaque indice, composition synthétique à `TC = indice ± 2,5` (`counts_at_tc`, tilt exponentiel des tags)
et comparaison avec le meilleur choix du solveur exact → 20/20 cohérents (`docs/deviation_audit.json`).

## 6. Side bets (exact)

*Perfect Pairs* — tirage sans remise de 2 cartes :
`P(perfect) = Σ c(c−1)/(N(N−1))`, `P(coloured) = Σ_r Σ_{s≠s', même couleur} c_{r,s}c_{r,s'}/(N(N−1))`,
`P(mixed)` idem pour les couleurs différentes. 8 jeux 25/12/6 : **avantage maison 4,0964 %**.

*21+3* — énumération des 52³ triplets ordonnés pondérés `n_a(n_b−[b=a])(n_c−[c=a]−[c=b])/(N(N−1)(N−2))`.
Priorité : brelan assorti > quinte flush > brelan > suite > couleur ; suite = 3 rangs consécutifs, l'as est haut **ou**
bas (A-2-3, Q-K-A), **pas de bouclage** (K-A-2 ≠ suite) ; 5/10/30/40/100 sur 8 jeux : **3,7039 %**.

`EV = Σ p_i·pay_i − (1 − Σ p_i)` ; `Var = Σ p_i pay_i² + (1 − Σ p_i) − EV²`.
Vérifications indépendantes : formules fermées (`P(même rang) = 31/415`, `P(brelan assorti) = 52·8·7·6/(416·415·414)`),
classifieur Python simple sur les 140 608 triplets, Monte Carlo (4σ), compositions extrêmes.

## 7. Plusieurs places

Les mains d'un même tour partagent le croupier ⇒ résultats **corrélés**. `estimate_joint` simule des tours tirés de la
composition courante et estime `μ` et `Σ` sur `[main_i, PP_i, 21+3_i]`. Corrélation mesurée entre places : voir
`docs/VALIDATION.md`. Toutes les cartes visibles (places adverses incluses) retirent de la composition utilisée.

## 8. Allocation de capital virtuel

`max μᵀx − (λ/2) xᵀΣx` avec `λ = 1/(κ·B)`, `0 ≤ x ≤ max`, `Σx + réserve(x) ≤ plafond`,
`x_i ∈ {0} ∪ [min, max]` (SLSQP ; une mise nulle est toujours permise). `κ = 1` : approximation de Kelly multivarié ;
`κ < 1` : Kelly fractionné. Variante « incertitude » : `μ − z·SE(μ)` ; une arête non positive ⇒ aucune mise.
**Aucune martingale** : les mises ne dépendent que de la composition et du capital *courant* (monotone croissant en capital,
donc seulement décroissantes après des pertes) — testé.

*Effets de retrait (EOR)* : différences finies du solveur (`round_ev`) puis modèle du premier ordre **en proportions**
`EV ≈ EV₀ + Σ G_u (p_u − p⁰_u)`, `G_u = −EOR_u (N₀ − Δ_u)`. Erreur RMS 0,22 point (max 0,49) sur compositions
aléatoires très déséquilibrées ; utilisé uniquement pour dimensionner des mises en backtest.

## 9. Risque

`RoR ≈ exp(−2μB/σ²)` (diffusion), drawdown maximal et probabilité de ruine par simulation de sessions complètes,
intervalles de confiance par variance inter-sessions.

## 10. Méthodologie de validation

Quatre sources indépendantes se recoupent : (1) formules fermées, (2) énumération exacte, (3) Monte Carlo sur le
simulateur (autre code, autres règles codées), (4) tables publiées (retranscrites de mémoire — voir LIMITATIONS).
Chaque divergence est documentée dans `docs/VALIDATION.md`.
