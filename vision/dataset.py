"""Synthetic dataset with realistic augmentations. Splits are by CARD STYLE (train/val/test use disjoint
fonts/weights/paper tones) and by RNG seed, so test accuracy measures generalisation to unseen decks."""
from __future__ import annotations
import cv2, numpy as np
from .render import render_card, W, H, TRAIN_STYLES, VAL_STYLES, TEST_STYLES
from . import classify as C


def augment(img, rng, strength=1.0, others=None):
    img = img.copy()
    # small residual rotation / perspective error left by rectification
    j = 0.03 * strength * W
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    dst = src + rng.uniform(-j, j, src.shape).astype(np.float32)
    img = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (W, H), borderMode=cv2.BORDER_REPLICATE)
    # overlap by another card (from right/bottom) and occlusion by chips / hand
    if others is not None and rng.random() < 0.2 * strength:
        o = others[rng.integers(len(others))]
        dx = int(rng.uniform(0.62, 0.9) * W); dy = int(rng.uniform(0.5, 1.0) * H) if rng.random() < .5 else 0
        img[dy:, dx:] = o[:H - dy, :W - dx] if dy < H else img[dy:, dx:]
    if rng.random() < 0.25 * strength:
        x0 = int(rng.integers(30, W - 20)); y0 = int(rng.integers(50, H - 20))
        cv2.rectangle(img, (x0, y0), (min(W, x0 + int(rng.integers(20, 70))), min(H, y0 + int(rng.integers(20, 90)))),
                      tuple(int(c) for c in rng.integers(0, 255, 3)), -1)
    if rng.random() < 0.08 * strength:       # chip clipping a sliver of the index corner (still readable)
        cv2.rectangle(img, (0, 0), (int(rng.integers(3, 9)), int(rng.integers(8, 30))), (60, 110, 40), -1)
    # lighting
    f = img.astype(np.float32) / 255.0
    f = np.power(f, rng.uniform(1 - .4 * strength, 1 + .6 * strength))
    f = f * rng.uniform(1 - .3 * strength, 1.1) + rng.uniform(-.1, .1) * strength
    f = f + rng.uniform(-.05, .05, 3).astype(np.float32) * strength
    img = np.clip(f * 255, 0, 255).astype(np.uint8)
    # resolution loss
    if rng.random() < 0.5:
        s = rng.uniform(1 - .65 * strength, 1.0)
        small = cv2.resize(img, (max(int(W * s), 12), max(int(H * s), 18)), interpolation=cv2.INTER_AREA)
        img = cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)
    if rng.random() < 0.5:
        k = float(rng.uniform(0.3, 2.0 * strength + 0.3)); img = cv2.GaussianBlur(img, (0, 0), k)
    if rng.random() < 0.15 * strength:       # motion blur
        n = int(rng.integers(3, 9)); ker = np.zeros((n, n), np.float32); ker[n // 2, :] = 1.0 / n
        M = cv2.getRotationMatrix2D((n / 2 - .5, n / 2 - .5), float(rng.uniform(0, 180)), 1)
        img = cv2.filter2D(img, -1, cv2.warpAffine(ker, M, (n, n)) / max(1e-6, cv2.warpAffine(ker, M, (n, n)).sum()))
    if rng.random() < 0.7:
        img = img.astype(np.float32) + rng.normal(0, rng.uniform(0, 8 * strength), img.shape)
        img = np.clip(img, 0, 255).astype(np.uint8)
    if rng.random() < 0.5:                   # JPEG
        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(25, 90))])
        img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return img


def make_split(n: int, styles, seed: int, strength=1.0):
    rng = np.random.default_rng(seed)
    cache = {(r, s, st): render_card(r, s, st) for st in styles for r in range(13) for s in range(4)}
    R, S, Rl, Sl, Red = [], [], [], [], []
    keys = list(cache)
    for i in range(n):
        r, s, st = keys[rng.integers(len(keys))]
        oth = [cache[keys[rng.integers(len(keys))]] for _ in range(3)]
        img = augment(cache[(r, s, st)], rng, strength, oth)
        rp, sp, red, ink = C.extract(img)
        R.append(rp.ravel()); S.append(np.concatenate([sp.ravel(), [float(red)]]))
        Rl.append(r); Sl.append(s)
    return {"R": np.array(R, np.float32), "S": np.array(S, np.float32), "r": np.array(Rl), "s": np.array(Sl)}


def make_all(seed=2025, n_train=14000, n_val=2600, n_test=5200):
    return {"train": make_split(n_train, TRAIN_STYLES, seed), "val": make_split(n_val, VAL_STYLES, seed + 1),
            "test": make_split(n_test, TEST_STYLES, seed + 2)}
