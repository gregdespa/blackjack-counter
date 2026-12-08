"""Synthetic playing-card renderer (original vector artwork drawn with OpenCV: no third-party assets, no licence issue)."""
from __future__ import annotations
import cv2, numpy as np

W, H = 140, 200
RANK_TXT = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
FONTS = [cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_COMPLEX, cv2.FONT_HERSHEY_TRIPLEX]

# style id -> (font idx, thickness, scale, red BGR, black BGR, paper BGR)
STYLES = {
    0: (0, 2, 1.0, (25, 25, 205), (25, 25, 25), (250, 250, 250)),
    1: (1, 2, 1.0, (40, 40, 190), (35, 30, 30), (245, 247, 250)),
    2: (2, 2, 0.95, (20, 20, 215), (20, 20, 20), (252, 250, 245)),
    3: (3, 2, 1.0, (45, 30, 200), (30, 30, 35), (248, 248, 242)),
    4: (1, 3, 0.9, (30, 30, 180), (45, 45, 45), (240, 244, 246)),      # validation style
    5: (2, 3, 1.05, (35, 35, 225), (15, 15, 15), (255, 255, 255)),     # test style (unseen font/weight)
    6: (0, 1, 1.1, (60, 50, 170), (55, 55, 60), (236, 240, 242)),      # test style (thin, washed-out)
}
TRAIN_STYLES, VAL_STYLES, TEST_STYLES = [0, 1, 2, 3], [4], [5, 6]

# S H C D = 0 1 2 3 ; red = H, D
def draw_suit(img, suit, cx, cy, s, color):
    s = float(s)
    if suit == 3:      # diamond
        pts = np.array([[cx, cy - s], [cx + 0.7 * s, cy], [cx, cy + s], [cx - 0.7 * s, cy]], np.int32)
        cv2.fillPoly(img, [pts], color, cv2.LINE_AA)
    elif suit == 1 or suit == 0:      # heart / spade (spade = heart upside down + stem)
        sign = 1 if suit == 1 else -1
        r = 0.5 * s
        cv2.circle(img, (int(cx - 0.5 * s), int(cy - sign * 0.25 * s)), int(r), color, -1, cv2.LINE_AA)
        cv2.circle(img, (int(cx + 0.5 * s), int(cy - sign * 0.25 * s)), int(r), color, -1, cv2.LINE_AA)
        tri = np.array([[cx - 0.98 * s, cy - sign * 0.1 * s], [cx + 0.98 * s, cy - sign * 0.1 * s], [cx, cy + sign * 1.05 * s]], np.int32)
        cv2.fillPoly(img, [tri], color, cv2.LINE_AA)
        if suit == 0:
            st = np.array([[cx, cy + 0.2 * s], [cx - 0.35 * s, cy + 1.05 * s], [cx + 0.35 * s, cy + 1.05 * s]], np.int32)
            cv2.fillPoly(img, [st], color, cv2.LINE_AA)
    else:              # club
        r = int(0.42 * s)
        for dx, dy in ((0, -0.5), (-0.55, 0.15), (0.55, 0.15)):
            cv2.circle(img, (int(cx + dx * s), int(cy + dy * s)), r, color, -1, cv2.LINE_AA)
        st = np.array([[cx, cy], [cx - 0.35 * s, cy + 1.05 * s], [cx + 0.35 * s, cy + 1.05 * s]], np.int32)
        cv2.fillPoly(img, [st], color, cv2.LINE_AA)


_PIPS = {  # (col, row) in [0,1]^2 inside the pip area
    1: [(.5, .5)], 2: [(.5, .12), (.5, .88)], 3: [(.5, .12), (.5, .5), (.5, .88)],
    4: [(.25, .12), (.75, .12), (.25, .88), (.75, .88)],
    5: [(.25, .12), (.75, .12), (.5, .5), (.25, .88), (.75, .88)],
    6: [(.25, .12), (.75, .12), (.25, .5), (.75, .5), (.25, .88), (.75, .88)],
    7: [(.25, .12), (.75, .12), (.5, .31), (.25, .5), (.75, .5), (.25, .88), (.75, .88)],
    8: [(.25, .12), (.75, .12), (.5, .31), (.25, .5), (.75, .5), (.5, .69), (.25, .88), (.75, .88)],
    9: [(.25, .12), (.75, .12), (.25, .37), (.75, .37), (.5, .5), (.25, .63), (.75, .63), (.25, .88), (.75, .88)],
    10: [(.25, .12), (.75, .12), (.5, .24), (.25, .37), (.75, .37), (.25, .63), (.75, .63), (.5, .76), (.25, .88), (.75, .88)],
}


def render_card(rank: int, suit: int, style: int = 0) -> np.ndarray:
    fnt, th, sc, red, black, paper = STYLES[style]
    img = np.full((H, W, 3), 255, np.uint8)
    cv2.rectangle(img, (0, 0), (W - 1, H - 1), (150, 150, 150), 1, cv2.LINE_AA)
    img[1:-1, 1:-1] = paper
    col = red if suit in (1, 3) else black
    txt = RANK_TXT[rank]
    scale = 0.95 * sc * (0.8 if rank == 9 else 1.0)
    (tw, tha), _ = cv2.getTextSize(txt, FONTS[fnt], scale, th)
    # top-left index
    cv2.putText(img, txt, (max(8 - (tw - 22) // 8, 4), 12 + tha), FONTS[fnt], scale, col, th, cv2.LINE_AA)
    draw_suit(img, suit, 20, 62, 9, col)
    # centre
    if rank <= 9:
        for (px, py) in _PIPS[rank + 1]:
            draw_suit(img, suit, 38 + px * 64, 30 + py * 140, 13 if rank else 26, col)
    else:
        draw_suit(img, suit, W // 2, H // 2, 22, col)
        cv2.putText(img, txt, (W // 2 - 14, H // 2 + 60), FONTS[fnt], 1.2 * sc, col, th, cv2.LINE_AA)
    # bottom-right index = top-left rotated by 180 degrees
    tl = img[0:80, 0:34].copy()
    img[H - 80:H, W - 34:W] = cv2.rotate(tl, cv2.ROTATE_180)
    return img


def felt(h, w, rng, tone=(60, 110, 40)):
    base = np.zeros((h, w, 3), np.float32); base[:] = tone
    grad = np.linspace(0.9, 1.1, w, dtype=np.float32)[None, :, None]
    noise = rng.normal(0, 6, (h, w, 1)).astype(np.float32)
    return np.clip(base * grad + noise, 0, 255).astype(np.uint8)


def paste_card(scene, card, cx, cy, angle=0.0, scale=1.0):
    """Alpha-composite `card` (rounded) onto scene, rotated by `angle` degrees around its centre."""
    h, w = card.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
    M[0, 2] += cx - w / 2; M[1, 2] += cy - h / 2
    mask = np.zeros((h, w), np.uint8); cv2.rectangle(mask, (0, 0), (w - 1, h - 1), 255, -1)
    mask = cv2.erode(mask, np.ones((5, 5), np.uint8))
    cv2.circle(mask, (0, 0), 0, 0, -1)
    wc = cv2.warpAffine(card, M, (scene.shape[1], scene.shape[0]), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0))
    wm = cv2.warpAffine(mask, M, (scene.shape[1], scene.shape[0]), flags=cv2.INTER_LINEAR, borderValue=0)
    a = (wm.astype(np.float32) / 255.0)[..., None]
    scene[:] = (wc * a + scene * (1 - a)).astype(np.uint8)
    return M
