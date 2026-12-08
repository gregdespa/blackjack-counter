# Limitations connues (état réel du projet)

## Ce qui n'a PAS pu être vérifié dans l'environnement de développement
* **Docker** : le démon n'existe pas dans le bac à sable. Les Dockerfile et `compose.yaml` sont écrits, `docker compose config`
  les valide syntaxiquement, mais **aucune image n'a été construite ni lancée ici**. Le premier `make start` sur ton Mac est
  le vrai test (le CI GitHub construit l'image backend pour amd64 + arm64).
* **macOS / Apple Silicon / Chrome / WebGPU** : non mesurés (machine de test = Linux x86_64, Chromium Playwright).
  Les latences publiées sont celles de cette machine ; sur un Mac M-series elles seront probablement meilleures, mais ce n'est pas démontré.
* **Session de plusieurs heures en temps réel** : non exécutée. Remplacée par des soaks accélérés (millions de cartes)
  qui mesurent la croissance mémoire ; voir `docs/VALIDATION.md`.

## Vision
* Cartes synthétiques dessinées par le projet (pas des photos de vraies cartes) : la précision mesurée est celle de **ce**
  domaine ; sur une vidéo réelle (reflets, mains, jetons, autre police) elle sera inférieure, surtout pour le rang.
  Réentraîner avec des captures de la source autorisée est la voie normale (`make train`).
* Détection par contours : gère des cartes **séparées** ou se touchant à peine. Cartes en éventail/chevauchées ⇒ blob fusionné
  rejeté (la carte n'est pas comptée, ce qui se voit comme *carte manquée* → fiabilité dégradée). Le cas est connu, non résolu.
* Dos de carte rejeté par un test de « papier » ; la carte cachée du croupier n'est comptée que lorsqu'elle est retournée.
* Classifieurs : template matching et **MLP scikit-learn → ONNX**. **Pas de CNN PyTorch** (indisponible ici). OCR et détecteurs
  d'objets (YOLO…) non évalués faute de gain attendu sur ce domaine.
* Aucun modèle de vision ne tourne dans le navigateur (pas d'ONNX Runtime Web / WebGPU) : l'import vidéo passe par le
  backend **local** (`/vision/analyze`). Sans backend, le simulateur interactif fonctionne intégralement.

## Mathématiques
* `SPLIT` : approximation d'indépendance entre sous-mains (toujours marquée `exact=false`, fiabilité plafonnée à `ESTIMATED`).
  L'erreur mesurée contre le simulateur reste bornée à < 0,4 % d'EV (`tests/test_sim_vs_solver.py`).
* Paires identifiées **par valeur** (deux figures différentes peuvent se séparer, comme dans la plupart des casinos US).
* Surrender : **late** seulement. Pas d'early surrender, pas de double sur 3 cartes, pas de « Charlie ».
* Déviations : Hi-Lo uniquement (I18 + Fab 4), gardées par compatibilité de règles ; KO, Omega II, etc. fournissent RC/TC
  mais **pas** de table de déviations (aucune référence vérifiée à citer).
* Stratégie par *total* (standard) ; l'optimum exact par *composition* est calculé en direct (niveau 3).
  Sur le sabot neuf : −0,428 % (exact) vs −0,47/−0,49 % (stratégie par total simulée).
* Modèle EOR du premier ordre : erreur RMS 0,22 point sur compositions très déséquilibrées ; utilisé seulement en backtest.
* Covariances multi-places : estimées par Monte Carlo (erreur statistique ∝ 1/√n_rounds), pas analytiques.

## Side bets
* **Implémentés et validés** : Perfect Pairs, 21+3.
* `Lucky Ladies` : définition partielle, paiements *non vérifiés* (marqué `verified=false`).
* `Any Pair` : exige une table de paiements fournie par l'utilisateur.
* `Top 3`, `Hot 3`, `Bust It`, `Lucky Lucky`, `Buster Blackjack` : **non implémentés** (règles/paiements non vérifiés ; rien n'est inventé).
  Ils sont enregistrés pour l'interface et refusent de calculer (`NotImplementedError`).

## Règles et sources
* Les profils n'ont **pas** été vérifiés sur une documentation en ligne : Wizard of Odds est inaccessible depuis le bac à sable et
  les pages trouvées par recherche sont des miroirs de qualité douteuse. Les valeurs de référence 4,10 % / 3,70 % sont
  *retrouvées par le calcul exact* (4,0964 % / 3,7039 %) et ne sont pas prises d'un site.
* La table de stratégie de base de référence utilisée en test est **retranscrite de mémoire** ; elle coïncide cellule par cellule
  avec la table générée par le solveur (28 lignes), ce qui est un contrôle croisé, pas une citation.

## Architecture / produit
* Le journal d'évènements est en mémoire (append-only, ≈ 0,5 Ko/évènement, ≈ 1000 évènements/heure à rythme humain) ; pas de compaction.
* La reprise de session restaure journal + réglages, mais la **table simulée** ne peut pas être restaurée : un nouveau sabot est
  déclaré explicitement.
* Le Level 4 et l'allocation « backend » exigent que le backend soit en ligne et que les évènements aient été relayés ; sinon
  l'allocation locale utilise le solveur exact + un facteur de corrélation fixe (0,35) documenté comme approximatif.
* Pas d'intégration de capture d'onglet / casino réel, pas d'automatisation de mises ni de clics : **volontaire**.
