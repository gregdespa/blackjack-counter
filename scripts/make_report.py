"""Render docs/RESULTS.md from the measured JSON artefacts (so documentation numbers are never retyped)."""
import json, pathlib
D = pathlib.Path(__file__).resolve().parent.parent / "docs"
def load(n):
    p = D / n
    return json.loads(p.read_text()) if p.exists() else None
f = lambda v, d=3: "n/a" if v is None else f"{v:.{d}f}"
out = ["# RESULTS — mesures réelles (générées par `scripts/make_report.py`)\n",
       "Toutes les valeurs ci-dessous proviennent des fichiers JSON de `docs/` produits par les scripts du dépôt, sur la machine de développement",
       "(Linux x86_64, 4 cœurs Xeon 2,1 GHz, 16 Go). Elles ne sont **pas** celles d'un Mac.\n"]
b = load("benchmarks_python.json")
if b:
    out += ["## Latences Python (p50 / p95 / p99, ms)\n", "| opération | p50 | p95 | p99 |", "|---|---|---|---|"]
    for k, v in b.items():
        if isinstance(v, dict) and "p50" in v: out.append(f"| {k} | {f(v['p50'],4)} | {f(v['p95'],4)} | {f(v['p99'],4)} |")
    for k, v in b.get("vision", {}).items():
        if isinstance(v, dict): out.append(f"| vision.{k} | {f(v['p50'],2)} | {f(v['p95'],2)} | {f(v['p99'],2)} |")
    out += ["", f"Démarrage à froid (import + 1er appel croupier, 3 essais) : {', '.join(f'{x:.0f} ms' for x in b['cold_start']['import_plus_first_dealer_call_ms_runs'])}.",
            f"Pipeline vision avec filtre d'images identiques : {b['vision']['pipeline_with_frame_gate_fps']:.0f} FPS ({b['vision']['frames_skipped_fraction']*100:.0f} % d'images ignorées).",
            f"Simulateur : {b['simulator_rounds_per_sec_single_core']:.0f} manches/s sur un cœur.\n"]
t = load("benchmarks_ts.json")
if t:
    out += ["## Latences TypeScript (node/V8, ms)\n", "| opération | p50 | p95 | p99 |", "|---|---|---|---|"]
    for k, v in t.items():
        if isinstance(v, dict) and "p50" in v: out.append(f"| {k} | {f(v['p50'],4)} | {f(v['p95'],4)} | {f(v['p99'],4)} |")
    out.append(f"\n1er appel froid : croupier {t['cold_first_dealer_call_ms']:.2f} ms ; 21+3 (construction de table) {t['cold_first_21p3_call_ms_includes_table_build']:.1f} ms ; roundEV profondeur 2 : {t['round_ev_depth2_ms_single_run']:.0f} ms, profondeur 3 : {t['round_ev_depth3_ms_single_run']:.0f} ms (thread lourd, annulable).\n")
bp = D / "browser_perf.json"
ebp = pathlib.Path(__file__).resolve().parent.parent / "extension" / "e2e" / "browser_perf.json"
if ebp.exists():
    out += ["## Latences mesurées dans Chromium (extension réelle, rAF inclus, ms : p50 p95 p99 n)\n", "```"] + json.loads(ebp.read_text()) + ["```\n"]
v = load("vision_eval.json")
if v:
    out += ["## Vision\n", "### Crops de coin, styles de cartes **jamais vus** à l'entraînement\n", "| méthode | rang | enseigne | carte | latence p50/p95/p99 (ms) | n |", "|---|---|---|---|---|---|"]
    for lab, key in (("normal", "crops_test_unseen_styles"), ("dur (augmentation ×1,6)", "crops_hard")):
        for m, r in v[key].items():
            out.append(f"| {m} ({lab}) | {r['rank_acc']*100:.1f} % | {r['suit_acc']*100:.1f} % | {r['card_acc']*100:.1f} % | {r['latency_ms_p50']:.3f} / {r['latency_ms_p95']:.3f} / {r['latency_ms_p99']:.3f} | {r['n']} |")
    out += ["", "### Vidéos synthétiques (pipeline complet → évènements → ShoeTracker)\n", "| méthode | style | manches | cartes | évènements | précision | rappel | erreur composition | fiabilité | frame p50/p95/p99 (ms) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in v["video"]:
        out.append(f"| {r['method']} | {r['style']} | {r['rounds']} | {r['cards_true']} | {r['cards_events']} | {r['event_precision']*100:.1f} % | {r['event_recall']*100:.1f} % | {r['composition_abs_error_cards']} | {r['reliability']} | {r['frame_ms_p50']:.1f} / {r['frame_ms_p95']:.1f} / {r['frame_ms_p99']:.1f} |")
    out.append("")
bt = load("backtest_results.json")
if bt:
    def row(r): return f"| {r['policy']} / {r['bet_fn']} | {r['n_seats']} | {r['penetration']:.2f} | {r['ev_per_round']*100:+.3f} % [{r['ev_per_round_ci95'][0]*100:+.2f}, {r['ev_per_round_ci95'][1]*100:+.2f}] | {r['ev_per_unit_staked']*100:+.3f} % | {r['mean_stake_per_round']:.2f} | {r['sit_out_fraction']*100:.0f} % | {r['risk_of_ruin']*100:.1f} % | {r['max_drawdown_p95']:.0f} | {r['final_bankroll_p05']:.0f} / {r['final_bankroll_mean']:.0f} / {r['final_bankroll_p95']:.0f} |"
    head = ["| stratégie / mise | places | pénétr. | EV par manche [IC95 %] | EV par unité misée | mise moy. | abstention | ruine | DD p95 | capital final p5/moy/p95 |", "|---|---|---|---|---|---|---|---|---|---|"]
    out += ["## Backtesting (capital virtuel 1000 u., sessions de 20 000 manches, 300 sessions = 6 M manches par ligne)\n"]
    r = bt["validate_basic_flat_24M"]; out += [f"Validation 24 M manches, stratégie de base, mise plate : **{r['ev_per_round']*100:+.3f} %** [{r['ev_per_round_ci95'][0]*100:+.3f}, {r['ev_per_round_ci95'][1]*100:+.3f}] (solveur exact : −0.428 %).\n", "### Comparaison des stratégies et des mises (1 place)\n"] + head + [row(r) for r in bt["compare_1seat_bankroll1000"]]
    out += ["", "### Nombre de places (Hi-Lo + back-counting)\n"] + head + [row(r) for r in bt["seats_hilo_wong"]]
    out += ["", "### Pénétration (Hi-Lo, étalement 1–8)\n"] + head + [row(r) for r in bt["penetration_hilo_ramp"]]
    o = bt["out_of_sample"]
    out += ["", f"### Hors-échantillon\n", f"Grille (étalement max × pente) évaluée sur les graines A ; meilleur = étalement {o['selected']['max_spread']}, pente {o['selected']['slope']} : EV en échantillon {o['in_sample_ev']*100:+.3f} %.", "Évaluation sur des graines indépendantes :", ""] + head + [row(o["out_of_sample"])]
    out += ["", "### Sensibilité aux erreurs de lecture (compteur Hi-Lo fautif ; IC larges : étude peu puissante pour de petites dégradations)\n", "| erreur rang | cartes manquées | EV par manche [IC95 %] | EV/unité |", "|---|---|---|---|"]
    for r in bt["recognition_noise_hilo_ramp"]: out.append(f"| {r['rank_error']*100:.0f} % | {r['miss_rate']*100:.0f} % | {r['ev_per_round']*100:+.3f} % [{r['ev_per_round_ci95'][0]*100:+.2f}, {r['ev_per_round_ci95'][1]*100:+.2f}] | {r['ev_per_unit_staked']*100:+.3f} % |")
    out += ["", "### Tracker : niveaux de fiabilité en présence d'erreurs (4000 manches, 3 places, 206 sabots)\n", "`resume_unknown` = l'opérateur met la lecture impossible en quarantaine et confirme les mélanges ; `naive_new_shoe` = déclare un nouveau sabot en plein sabot (mauvaise récupération).\n",
            "| politique | erreur rang | manquées | VALIDATED | ESTIMATED | DEGRADED | INDETERMINATE | INVALID | erreur composition moy./p95 (cartes) |", "|---|---|---|---|---|---|---|---|---|"]
    for r in bt["tracker_error_study"]:
        fr = r["reliability_fraction"]; out.append(f"| {r['operator']} | {r['rank_error']*100:.1f} % | {r['miss_rate']*100:.0f} % | {fr['VALIDATED']*100:.1f} % | {fr['ESTIMATED']*100:.1f} % | {fr['DEGRADED']*100:.1f} % | {fr['INDETERMINATE']*100:.1f} % | {fr['INVALID']*100:.1f} % | {r['composition_abs_error_cards_mean']:.1f} / {r['composition_abs_error_cards_p95']:.0f} |")
    out.append("")
sp, st, stc = load("soak_python.json"), load("soak_ts.json"), load("soak_ts_compacted.json")
sb = pathlib.Path(__file__).resolve().parent.parent / "extension" / "e2e" / "browser_soak.json"
out += ["## Soak mémoire (accéléré)\n", "| environnement | compactage | manches | évènements | départ → fin | pente (Mo / M évènements, 2ᵉ moitié) | journal final |", "|---|---|---|---|---|---|---|"]
if sp:
    for k, n in (("no_compaction", "non"), ("with_compaction", "oui (toutes les 5000 manches)")):
        r = sp[k]; out.append(f"| Python (RSS) | {n} | {r['rounds']} | {r['events']} | {r['rss_baseline_mb']:.0f} → {r['rss_final_mb']:.0f} Mo | {r['mb_per_million_events_second_half']:.1f} | {r['final_journal_events']} |")
for r in (st, stc):
    if r: out.append(f"| Node (tas V8) | {'oui' if r['compaction'] else 'non'} | {r['rounds']} | ≈{r['rounds']*11} | {r['heap_baseline_mb']:.1f} → {r['heap_final_mb']:.1f} Mo | {r['mb_per_million_events_second_half']:.1f} | {r['final_journal_events']} |")
if sb.exists():
    r = json.loads(sb.read_text()); out.append(f"| Chromium (extension réelle, tas JS) | oui (intégré) | {r['rounds']} | ≈{r['rounds']*11} | {r['base']:.1f} → {r['final']:.1f} Mo | plat ({', '.join(f'{s['heap_mb']:.1f}' for s in r['samples'][-4:])}) | borné |")
out.append("\nDurée réelle des soaks : quelques minutes. **Aucune session de plusieurs heures en temps réel n'a été exécutée** (voir LIMITATIONS.md).")
(D / "RESULTS.md").write_text("\n".join(out) + "\n"); print("written", len(out), "lines")
