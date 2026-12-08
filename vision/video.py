"""Synthetic table video generator driven by real simulator rounds + a frame gate that skips identical frames."""
from __future__ import annotations
from dataclasses import dataclass
import cv2, numpy as np
from .render import render_card, felt, paste_card, W, H

FRAME_W, FRAME_H = 960, 540
CARD_SCALE = 0.6


def slot_position(seat: int, slot: int, n_seats: int = 3):
    """Card centre in the frame. Dealer on the top row; each seat owns a 3x2 grid (cards never touch)."""
    cw, ch = W * CARD_SCALE + 16, H * CARD_SCALE + 8
    if seat == -1:
        return 250 + (slot % 6) * cw, 85
    col_w = FRAME_W / max(n_seats, 1)
    x0 = col_w * seat + (col_w - 3 * cw) / 2
    return x0 + (slot % 3) * cw + cw / 2, 262 + ((slot // 3) % 2) * ch


@dataclass
class VideoCfg:
    style: int = 0
    n_seats: int = 3
    frames_per_card: int = 10
    hold: int = 20
    gap: int = 30
    noise: float = 4.0
    jpeg: int | None = 70
    brightness_drift: float = 0.12
    occlusion_rate: float = 0.0       # probability per round of a hand sweeping over the cards
    seed: int = 0


def scene(cards_on_table, cfg, rng, t, tone):
    img = felt(FRAME_H, FRAME_W, rng, tone)
    for (r, s, x, y, ang, face_up, alpha) in cards_on_table:
        card = render_card(r, s, cfg.style) if face_up else _back()
        paste_card(img, card, x, y, ang, CARD_SCALE * alpha)
    return img


_BACK = None
def _back():
    global _BACK
    if _BACK is None:
        b = np.full((H, W, 3), (150, 40, 30), np.uint8)
        for i in range(0, W + H, 12):
            cv2.line(b, (i, 0), (0, i), (200, 120, 100), 2)
        cv2.rectangle(b, (6, 6), (W - 7, H - 7), (255, 255, 255), 3); _BACK = b
    return _BACK


def frames_for_rounds(rounds, cfg: VideoCfg):
    """rounds: list of list[(seat, slot, rank, suit)] in dealing order.
    Yields (frame_bgr, truth) where truth = list of cards that BECAME visible in this frame."""
    rng = np.random.default_rng(cfg.seed)
    tone = (60, 110, 40); t = 0
    for rid, cards in enumerate(rounds, start=1):
        on = []
        # empty table between rounds
        for _ in range(cfg.gap):
            yield _post(scene([], cfg, rng, t, tone), cfg, rng, t), []; t += 1
        sweep_at = rng.integers(0, max(len(cards), 1) * cfg.frames_per_card + cfg.hold) if rng.random() < cfg.occlusion_rate else None
        k = 0
        total = len(cards) * cfg.frames_per_card + cfg.hold
        for f in range(total):
            newly = []
            if f % cfg.frames_per_card == 0 and k < len(cards):
                seat, slot, r, s = cards[k]; x, y = slot_position(seat, slot, cfg.n_seats)
                ang = float(rng.uniform(-5, 5)); on.append([r, s, x, y, ang, True, 0.0, k, f]); k += 1
            sc = []
            for c in on:
                age = f - c[8]
                a = min(1.0, 0.35 + 0.65 * age / 4.0) if age < 4 else 1.0         # fade/zoom-in while dealt
                sc.append((c[0], c[1], c[2], c[3], c[4], True, a))
                if age == cfg.frames_per_card // 2 + 3 and not c[5] is None:
                    pass
            img = scene(sc, cfg, rng, t, tone)
            if sweep_at is not None and sweep_at <= f < sweep_at + 14:            # a hand sweeps over the table
                x = int(np.interp(f - sweep_at, [0, 13], [-80, FRAME_W + 80]))
                cv2.rectangle(img, (x - 70, 150), (x + 70, 400), (110, 150, 200), -1)
            yield _post(img, cfg, rng, t), ([] if f % cfg.frames_per_card else [(rid, *cards[k - 1])] if k and f % cfg.frames_per_card == 0 else [])
            t += 1


def _post(img, cfg, rng, t):
    f = img.astype(np.float32) * (1.0 + cfg.brightness_drift * np.sin(t / 55.0))
    if cfg.noise: f += rng.normal(0, cfg.noise, f.shape)
    img = np.clip(f, 0, 255).astype(np.uint8)
    if cfg.jpeg:
        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, cfg.jpeg]); img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return img


class FrameGate:
    """Skip analysis of (near-)identical frames: compare a 64x36 grayscale thumbnail."""
    def __init__(self, thr=1.2):
        self.last = None; self.thr = thr; self.skipped = 0; self.total = 0

    def changed(self, frame) -> bool:
        self.total += 1
        th = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)
        if self.last is not None and float(np.abs(th - self.last).mean()) < self.thr:
            self.skipped += 1; return False
        self.last = th; return True


def write_mp4(path, frames, fps=30):
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (FRAME_W, FRAME_H))
    n = 0
    for f in frames: vw.write(f); n += 1
    vw.release(); return n


def read_mp4(path):
    cap = cv2.VideoCapture(str(path))
    while True:
        ok, fr = cap.read()
        if not ok: break
        yield fr
    cap.release()
