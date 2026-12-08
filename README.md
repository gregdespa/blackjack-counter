<div align="center">

<img src="docs/ui_screenshot.png" alt="Blackjack Vision Lab in the Chrome side panel" width="100%">

<br>

![Python](https://img.shields.io/badge/Python-10173a?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-10173a?style=flat-square&logo=fastapi&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-10173a?style=flat-square&logo=typescript&logoColor=3178c6)
![React](https://img.shields.io/badge/React-10173a?style=flat-square&logo=react&logoColor=61dafb)
![ONNX](https://img.shields.io/badge/ONNX-10173a?style=flat-square)
![Docker](https://img.shields.io/badge/Docker-10173a?style=flat-square&logo=docker&logoColor=2496ed)

</div>

Eight decks, 416 cards, and a count of +6 that tells you almost nothing about what is actually left in the shoe.

**Blackjack Vision Lab** keeps the full composition of the shoe, rank by rank, and uses it to compute the exact expected
value of every move: hit, stand, double, split, surrender. It also prices Perfect Pairs and 21+3 from the cards that
remain, and replays the whole thing over millions of simulated hands to see what the edge is worth. It runs as a Chrome
side panel with a small FastAPI service behind it, all on your machine, with play money.

It is a study tool. It does not place bets, click anything, or connect to a casino, and a probability here is never a
guess at the next card.

| | |
|---|---|
| **Shoe** | Tracks 13 ranks × 4 suits, flags shuffles, survives misread cards and corrections |
| **Decisions** | Basic strategy, Hi-Lo deviations, then exact composition-dependent EV under a time budget |
| **Side bets** | Perfect Pairs and 21+3, exact, checked against Monte Carlo |
| **Table** | A playable multi-seat table in the panel, with side bets, insurance and a session P&L |
| **Video** | Reads cards from a local MP4 you are allowed to analyze |
| **Backtests** | 6 million hands per strategy, with confidence intervals and an out-of-sample check |

<br>

## The table

The panel opens on a blackjack table. You deal, bet, and the move to play shows up in large type, recomputed after every
card: orange for hit, green for stand, blue for double, purple for split, red for surrender, grey when the tracker
cannot say. Side bets and insurance sit next to the main bet, and each bet remembers the true count it was placed at, so
the session P&L tells you whether the count was actually worth anything.

`Shift+N` starts a new shoe and clears the counters; undo brings the old one back. There are shortcuts for everything
(AZERTY included), a compact and an advanced layout, and seven seats. A second tab holds the simulator, with injectable
reading errors, replay, and import and export of the event log.

<br>

## Running it

You need Docker Desktop and Chrome 114 or later.

```bash
make setup
make start
```

Then open `chrome://extensions`, turn on Developer mode, choose **Load unpacked**, and pick `extension/dist/`. Click the
toolbar icon to open the panel. The backend listens on `127.0.0.1:8000` only. Without it, the table and the fast
calculations still work; it is only needed for the slowest decision level and for video analysis.

`make test`, `make benchmark`, `make simulate` and `make train` do what they say. Without Docker, use the `make local-*`
targets (Python 3.12, Node 20).

<br>

## How it works

```mermaid
flowchart LR
    T[Table] --> E[Event log]
    S[Simulator] --> E
    V[MP4 video] --> VI[Card detection] --> E
    E --> ST[Shoe tracker]
    ST --> D[Decision engine]
    ST --> SB[Side bets]
    ST --> MH[Multi-seat risk]
    D --> UI[Side panel]
    SB --> UI
    MH --> UI
    D -. slowest level .-> API[FastAPI]
```

Every card is an event in a log, and the shoe is rebuilt from that log. That is what makes corrections and undo safe: fix a
misread card and the whole composition is recomputed from scratch. A state machine decides when a shoe has really been
shuffled, and it needs two independent signals before it resets anything. Cards seen in the meantime are held back until
you confirm.

Decisions come in four levels. Basic strategy and deviations answer in under a tenth of a millisecond. The exact
composition-dependent solver runs in a worker and takes between 1 and 40 ms. The last level reasons over plausible
compositions when some cards were never seen, and runs on the backend in about a second and a half.

The engine exists twice, in Python as the reference and in TypeScript for speed in the browser. A script exports
reference values from Python, and the TypeScript tests have to match them to 1e-9. Maths in [`docs/MATH.md`](docs/MATH.md),
design in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

<br>

## Does it work?

**The numbers check out.** With 8 decks, S17, double after split and 3:2 blackjack, basic strategy loses 0.474 % per hand
over 24 million simulated hands; the exact solver says 0.428 %. The generated strategy table matches the published one
cell for cell (28 of 28), and the Hi-Lo deviations agree with the solver on 20 of 20. Perfect Pairs (25/12/6) has a
house edge of 4.0964 % and 21+3 has 3.7039 %, each confirmed by closed form and by Monte Carlo.

**Counting helps less than people think.** Each row is 6 million hands from a 1000-unit virtual bankroll.

| Strategy | EV per hand |
|---|---|
| Basic strategy, flat bet | -0.54 % |
| Hi-Lo, 1-8 bet spread | -0.36 % |
| Hi-Lo with back-counting | +0.11 % |
| Bet sized from the exact composition, half-Kelly, sits out bad shoes | +0.30 % |

Penetration matters more than anything else: the same 1-8 spread goes from -0.45 % at 40 % penetration to +0.34 % at 85 %.
Pick the best setting on one set of seeds and it drops from -0.09 % to -0.17 % on fresh ones, so the report shows that
gap instead of hiding it. Everything is in [`docs/RESULTS.md`](docs/RESULTS.md).

**It is fast.** The shoe updates in 0.004 ms. The first answer after a card reaches the screen in 18 ms at p95 in
Chromium, and the full exact answer in about 47 ms. Video analysis runs at 549 FPS on a synthetic 960×540 clip.

**Vision is the weak spot.** On synthetic cards in styles it never saw during training, it reads 97.6 % of full cards
correctly, and it got all 89 cards of a test video with no false positives. Real footage will do worse, because the cards
and the lighting will not look like the training data. I have not measured it yet.

<br>

## What it does not do

It was built and tested on Linux. The Docker images and the Mac side (Apple Silicon, WebGPU) have not been run yet, so your
first `make start` is the real test. Splits use a bounded approximation and are marked as such, deviations exist for
Hi-Lo only, and the other side bets (Top 3, Lucky Ladies and the rest) are left out rather than guessed. The full list
is in [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md), and the bugs found and fixed along the way are in
[`docs/VALIDATION.md`](docs/VALIDATION.md).

Next on the list is a card reader trained on real footage, running in the browser, and exact splits.
