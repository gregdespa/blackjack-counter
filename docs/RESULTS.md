# RESULTS — mesures réelles (générées par `scripts/make_report.py`)

Toutes les valeurs ci-dessous proviennent des fichiers JSON de `docs/` produits par les scripts du dépôt, sur la machine de développement
(Linux x86_64, 4 cœurs Xeon 2,1 GHz, 16 Go). Elles ne sont **pas** celles d'un Mac.

## Latences Python (p50 / p95 / p99, ms)

| opération | p50 | p95 | p99 |
|---|---|---|---|
| dealer_distribution_ms | 0.0092 | 0.0112 | 0.0272 |
| ev_solver_5_hands_depth3_ms | 12.8524 | 20.9269 | 22.8036 |
| ev_solver_5_hands_depth8_ms | 34.4588 | 43.2484 | 46.0398 |
| level1_basic_lookup_ms | 0.0014 | 0.0017 | 0.0026 |
| engine_decide_L3_budget40_ms | 0.9549 | 1.9707 | 2.5869 |
| sidebet_perfect_pairs_ms | 0.0207 | 0.0295 | 0.0589 |
| sidebet_21p3_ms | 0.8195 | 1.0037 | 1.6580 |
| shoe_update_per_card_ms | 0.0024 | 0.0041 | 0.0089 |
| api_decision_roundtrip_ms | 4.6975 | 6.0209 | 7.9844 |
| api_sidebets_roundtrip_ms | 6.1303 | 7.0032 | 9.9953 |
| vision.detect_frame_960x540_template_ms | 6.47 | 10.45 | 11.40 |
| vision.detect_frame_960x540_onnx_ms | 4.73 | 6.34 | 7.68 |

Démarrage à froid (import + 1er appel croupier, 3 essais) : 512 ms, 425 ms, 502 ms.
Pipeline vision avec filtre d'images identiques : 549 FPS (78 % d'images ignorées).
Simulateur : 81924 manches/s sur un cœur.

## Latences TypeScript (node/V8, ms)

| opération | p50 | p95 | p99 |
|---|---|---|---|
| dealer_distribution_ms | 0.0182 | 0.0252 | 0.0433 |
| ev_solver_5_hands_depth3_ms | 21.4201 | 23.7474 | 32.8152 |
| ev_solver_5_hands_depth8_ms | 57.7749 | 63.1724 | 63.1724 |
| level1_2_decideFast_ms | 0.0008 | 0.0025 | 0.0036 |
| level3_solveL3_budget40_ms | 0.0211 | 0.0490 | 0.0994 |
| sidebet_perfect_pairs_ms | 0.0036 | 0.0082 | 0.0121 |
| sidebet_21p3_ms | 0.1901 | 0.2206 | 0.2767 |
| shoe_update_per_card_ms | 0.0005 | 0.0017 | 0.0032 |
| tracker_snapshot_ms | 0.0073 | 0.0099 | 0.0265 |

1er appel froid : croupier 0.37 ms ; 21+3 (construction de table) 17.0 ms ; roundEV profondeur 2 : 3129 ms, profondeur 3 : 6994 ms (thread lourd, annulable).

## Latences mesurées dans Chromium (extension réelle, rAF inclus, ms : p50 p95 p99 n)

```
tracking update 0.00 0.10 0.10 158
reference (L1/L2) 0.00 0.20 0.70 38
L3 solver 0.90 22.4 27.2 23
side bets 0.30 0.80 0.80 38
first answer after card 10.4 17.6 18.0 32
total after card 28.5 47.3 47.3 18
render 0.30 1.00 5.40 82
```

## Vision

### Crops de coin, styles de cartes **jamais vus** à l'entraînement

| méthode | rang | enseigne | carte | latence p50/p95/p99 (ms) | n |
|---|---|---|---|---|---|
| template (normal) | 98.4 % | 99.0 % | 97.6 % | 0.417 / 0.552 / 0.671 | 3000 |
| mlp-onnx (normal) | 97.3 % | 99.8 % | 97.1 % | 0.031 / 0.077 / 0.137 | 3000 |
| template (dur (augmentation ×1,6)) | 78.5 % | 82.4 % | 67.7 % | 0.444 / 0.546 / 0.674 | 1500 |
| mlp-onnx (dur (augmentation ×1,6)) | 69.7 % | 82.5 % | 63.5 % | 0.029 / 0.053 / 0.083 | 1500 |

### Vidéos synthétiques (pipeline complet → évènements → ShoeTracker)

| méthode | style | manches | cartes | évènements | précision | rappel | erreur composition | fiabilité | frame p50/p95/p99 (ms) |
|---|---|---|---|---|---|---|---|---|---|
| template | 5 | 8 | 89 | 89 | 100.0 % | 100.0 % | 0 | ESTIMATED | 1.2 / 20.2 / 28.7 |
| template | 6 | 8 | 89 | 89 | 100.0 % | 100.0 % | 0 | ESTIMATED | 1.1 / 19.5 / 27.7 |
| onnx | 5 | 8 | 89 | 89 | 100.0 % | 100.0 % | 0 | VALIDATED | 1.2 / 15.9 / 22.0 |
| onnx | 6 | 8 | 89 | 89 | 100.0 % | 100.0 % | 0 | VALIDATED | 1.2 / 16.1 / 23.3 |

## Backtesting (capital virtuel 1000 u., sessions de 20 000 manches, 300 sessions = 6 M manches par ligne)

Validation 24 M manches, stratégie de base, mise plate : **-0.474 %** [-0.516, -0.432] (solveur exact : −0.428 %).

### Comparaison des stratégies et des mises (1 place)

| stratégie / mise | places | pénétr. | EV par manche [IC95 %] | EV par unité misée | mise moy. | abstention | ruine | DD p95 | capital final p5/moy/p95 |
|---|---|---|---|---|---|---|---|---|---|
| basic / flat | 1 | 0.50 | -0.542 % [-0.64, -0.45] | -0.542 % | 1.00 | 0 % | 0.0 % | 446 | 615 / 892 / 1160 |
| hilo / flat | 1 | 0.50 | -0.515 % [-0.61, -0.42] | -0.515 % | 1.00 | 0 % | 0.0 % | 443 | 624 / 897 / 1188 |
| hilo / hilo_ramp | 1 | 0.50 | -0.365 % [-0.49, -0.24] | -0.307 % | 1.19 | 0 % | 0.0 % | 516 | 608 / 927 / 1305 |
| hilo / hilo_wong | 1 | 0.50 | +0.108 % [+0.01, +0.21] | +0.153 % | 1.36 | 48 % | 0.0 % | 369 | 738 / 1022 / 1302 |
| hilo / composition_half_kelly | 1 | 0.50 | +0.300 % [+0.18, +0.42] | +0.608 % | 2.19 | 77 % | 0.0 % | 365 | 751 / 1060 / 1412 |
| hilo / composition_kelly | 1 | 0.50 | +0.599 % [+0.35, +0.85] | +0.637 % | 4.18 | 77 % | 0.0 % | 765 | 559 / 1120 / 1905 |
| hilo / composition_constrained | 1 | 0.50 | +0.300 % [+0.18, +0.42] | +0.608 % | 2.19 | 77 % | 0.0 % | 365 | 751 / 1060 / 1412 |
| hilo / composition_uncertainty | 1 | 0.50 | +0.215 % [+0.14, +0.29] | +0.839 % | 2.08 | 88 % | 0.0 % | 267 | 827 / 1043 / 1275 |

### Nombre de places (Hi-Lo + back-counting)

| stratégie / mise | places | pénétr. | EV par manche [IC95 %] | EV par unité misée | mise moy. | abstention | ruine | DD p95 | capital final p5/moy/p95 |
|---|---|---|---|---|---|---|---|---|---|
| hilo / hilo_wong | 1 | 0.50 | +0.225 % [+0.08, +0.37] | +0.320 % | 1.36 | 48 % | 0.0 % | 272 | 819 / 1023 / 1251 |
| hilo / hilo_wong | 2 | 0.50 | +0.079 % [-0.14, +0.30] | +0.067 % | 2.72 | 57 % | 0.0 % | 426 | 694 / 1008 / 1329 |
| hilo / hilo_wong | 3 | 0.50 | +0.353 % [+0.06, +0.65] | +0.226 % | 4.08 | 62 % | 0.0 % | 567 | 598 / 1035 / 1445 |
| hilo / hilo_wong | 5 | 0.50 | +0.182 % [-0.22, +0.59] | +0.084 % | 6.81 | 68 % | 0.0 % | 753 | 463 / 1018 / 1632 |
| hilo / hilo_wong | 7 | 0.50 | +0.030 % [-0.46, +0.52] | +0.011 % | 9.58 | 72 % | 3.0 % | 1011 | 225 / 1003 / 1617 |

### Pénétration (Hi-Lo, étalement 1–8)

| stratégie / mise | places | pénétr. | EV par manche [IC95 %] | EV par unité misée | mise moy. | abstention | ruine | DD p95 | capital final p5/moy/p95 |
|---|---|---|---|---|---|---|---|---|---|
| hilo / hilo_ramp | 1 | 0.40 | -0.455 % [-0.57, -0.34] | -0.401 % | 1.13 | 0 % | 0.0 % | 490 | 617 / 909 / 1255 |
| hilo / hilo_ramp | 1 | 0.50 | -0.313 % [-0.43, -0.19] | -0.264 % | 1.19 | 0 % | 0.0 % | 506 | 627 / 937 / 1306 |
| hilo / hilo_ramp | 1 | 0.65 | -0.133 % [-0.28, +0.01] | -0.103 % | 1.29 | 0 % | 0.0 % | 553 | 572 / 973 / 1427 |
| hilo / hilo_ramp | 1 | 0.75 | +0.003 % [-0.17, +0.17] | +0.002 % | 1.38 | 0 % | 0.0 % | 611 | 522 / 1001 / 1534 |
| hilo / hilo_ramp | 1 | 0.85 | +0.335 % [+0.16, +0.51] | +0.225 % | 1.49 | 0 % | 0.0 % | 628 | 587 / 1067 / 1555 |

### Hors-échantillon

Grille (étalement max × pente) évaluée sur les graines A ; meilleur = étalement 12, pente 2.0 : EV en échantillon -0.088 %.
Évaluation sur des graines indépendantes :

| stratégie / mise | places | pénétr. | EV par manche [IC95 %] | EV par unité misée | mise moy. | abstention | ruine | DD p95 | capital final p5/moy/p95 |
|---|---|---|---|---|---|---|---|---|---|
| hilo / hilo_ramp | 1 | 0.50 | -0.171 % [-0.33, -0.01] | -0.124 % | 1.38 | 0 % | 0.3 % | 625 | 513 / 966 / 1456 |

### Sensibilité aux erreurs de lecture (compteur Hi-Lo fautif ; IC larges : étude peu puissante pour de petites dégradations)

| erreur rang | cartes manquées | EV par manche [IC95 %] | EV/unité |
|---|---|---|---|
| 0 % | 0 % | -0.366 % [-0.49, -0.25] | -0.309 % |
| 1 % | 0 % | -0.367 % [-0.49, -0.25] | -0.309 % |
| 2 % | 0 % | -0.358 % [-0.48, -0.24] | -0.300 % |
| 5 % | 0 % | -0.388 % [-0.51, -0.27] | -0.324 % |
| 0 % | 2 % | -0.382 % [-0.50, -0.26] | -0.322 % |
| 0 % | 5 % | -0.392 % [-0.51, -0.27] | -0.331 % |
| 2 % | 2 % | -0.359 % [-0.48, -0.24] | -0.301 % |

### Tracker : niveaux de fiabilité en présence d'erreurs (4000 manches, 3 places, 206 sabots)

`resume_unknown` = l'opérateur met la lecture impossible en quarantaine et confirme les mélanges ; `naive_new_shoe` = déclare un nouveau sabot en plein sabot (mauvaise récupération).

| politique | erreur rang | manquées | VALIDATED | ESTIMATED | DEGRADED | INDETERMINATE | INVALID | erreur composition moy./p95 (cartes) |
|---|---|---|---|---|---|---|---|---|
| resume_unknown | 0.0 % | 0 % | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 / 0 |
| resume_unknown | 0.1 % | 0 % | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 0.3 / 2 |
| resume_unknown | 0.5 % | 0 % | 99.8 % | 0.2 % | 0.0 % | 0.0 % | 0.1 % | 1.1 / 4 |
| resume_unknown | 1.0 % | 0 % | 99.9 % | 0.1 % | 0.0 % | 0.0 % | 0.1 % | 2.2 / 6 |
| resume_unknown | 2.0 % | 0 % | 99.9 % | 0.0 % | 0.0 % | 0.0 % | 0.1 % | 3.8 / 10 |
| resume_unknown | 0.0 % | 1 % | 41.6 % | 55.3 % | 3.1 % | 0.0 % | 0.0 % | 1.2 / 4 |
| resume_unknown | 0.0 % | 5 % | 8.9 % | 37.1 % | 54.0 % | 0.0 % | 0.0 % | 5.5 / 12 |
| resume_unknown | 1.0 % | 2 % | 24.9 % | 59.4 % | 15.7 % | 0.0 % | 0.1 % | 4.0 / 10 |
| naive_new_shoe | 0.0 % | 0 % | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 / 0 |
| naive_new_shoe | 0.1 % | 0 % | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 0.3 / 2 |
| naive_new_shoe | 0.5 % | 0 % | 3.3 % | 0.0 % | 0.0 % | 96.7 % | 0.0 % | 92.3 / 176 |
| naive_new_shoe | 1.0 % | 0 % | 28.4 % | 0.0 % | 0.0 % | 71.5 % | 0.0 % | 72.4 / 182 |
| naive_new_shoe | 2.0 % | 0 % | 99.9 % | 0.0 % | 0.0 % | 0.0 % | 0.1 % | 4.0 / 10 |
| naive_new_shoe | 0.0 % | 1 % | 41.6 % | 55.3 % | 3.1 % | 0.0 % | 0.0 % | 1.2 / 4 |
| naive_new_shoe | 0.0 % | 5 % | 8.9 % | 37.1 % | 54.0 % | 0.0 % | 0.0 % | 5.5 / 12 |
| naive_new_shoe | 1.0 % | 2 % | 22.1 % | 52.3 % | 13.2 % | 12.3 % | 0.1 % | 15.6 / 109 |

## Soak mémoire (accéléré)

| environnement | compactage | manches | évènements | départ → fin | pente (Mo / M évènements, 2ᵉ moitié) | journal final |
|---|---|---|---|---|---|---|
| Python (RSS) | non | 200000 | 2206072 | 101 → 1130 Mo | 472.0 | 2437125 |
| Python (RSS) | oui (toutes les 5000 manches) | 200000 | 2206072 | 294 → 293 Mo | -0.0 | 620 |
| Node (tas V8) | non | 300000 | ≈3300000 | 11.9 → 1215.3 Mo | 364.5 | 3352775 |
| Node (tas V8) | oui | 300000 | ≈3300000 | 11.9 → 11.2 Mo | -0.0 | 458 |
| Chromium (extension réelle, tas JS) | oui (intégré) | 260100 | ≈2861100 | 3.2 → 4.8 Mo | plat (4.8, 6.3, 4.9, 4.9) | borné |

Durée réelle des soaks : quelques minutes. **Aucune session de plusieurs heures en temps réel n'a été exécutée** (voir LIMITATIONS.md).
