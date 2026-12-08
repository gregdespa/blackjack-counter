"""Card detection + perspective rectification (classical CV, no GPU needed)."""
from __future__ import annotations
from dataclasses import dataclass
import cv2, numpy as np
from .render import W, H
from . import classify as C


@dataclass
class Detection:
    center: tuple
    quad: np.ndarray
    size: float                 # card height in px
    rank_p: np.ndarray
    suit_p: np.ndarray
    conf: float
    label: tuple                # (rank, suit)
    face_up: bool = True

    @property
    def card_conf(self): return float(self.rank_p.max() * self.suit_p.max())


def _order(pts):
    pts = np.array(pts, np.float32)
    s = pts.sum(1); d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], np.float32)  # tl,tr,br,bl


def paper_mask(frame):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (0, 0, 165), (180, 70, 255))
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    return cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)


def find_quads(frame, card_h_hint: float | None = None):
    m = paper_mask(frame)
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    quads = []
    fa = frame.shape[0] * frame.shape[1]
    for c in cnts:
        a = cv2.contourArea(c)
        if a < 0.004 * fa or a > 0.5 * fa: continue
        rect = cv2.minAreaRect(c); (w, h) = rect[1]
        if min(w, h) < 20: continue
        ratio = min(w, h) / max(w, h)
        fill = a / max(w * h, 1)
        if not (0.55 <= ratio <= 0.85) or fill < 0.86:       # not a single (unoccluded) card
            continue
        inside = np.zeros(m.shape, np.uint8); cv2.drawContours(inside, [c], -1, 255, -1)
        paper_ratio = cv2.countNonZero(cv2.bitwise_and(inside, m)) / max(a, 1.0)
        if paper_ratio < 0.6:                                 # hollow ring (card back, frame...) is NOT a face-up card
            continue
        quads.append(_order(cv2.boxPoints(rect)))
    return quads


def warp(frame, quad):
    """Rectify to the canonical 140x200 card; long side vertical."""
    tl, tr, br, bl = quad
    wd = np.linalg.norm(tr - tl); hd = np.linalg.norm(bl - tl)
    dst = np.array([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]], np.float32)
    if wd > hd:                                   # card lying sideways: rotate corner order by 90 degrees
        quad = np.array([bl, tl, tr, br], np.float32)
    M = cv2.getPerspectiveTransform(quad, dst)
    return cv2.warpPerspective(frame, M, (W, H), flags=cv2.INTER_LINEAR)


def classify_card(warped, clf):
    """Try 0 and 180 degrees; keep the more confident reading. Face-down cards have almost no ink."""
    best = None
    for rot in (False, True):
        img = cv2.rotate(warped, cv2.ROTATE_180) if rot else warped
        rp, sp, red, ink = C.extract(img)
        if ink < 0.04: continue
        pr, ps = clf.predict(rp, sp, red)
        sc = float(pr.max() * ps.max())
        if best is None or sc > best[0]: best = (sc, pr, ps)
    return best


def detect(frame, clf, min_conf=0.0) -> list[Detection]:
    out = []
    for q in find_quads(frame):
        wp = warp(frame, q)
        res = classify_card(wp, clf)
        cx, cy = q.mean(0)
        size = float(max(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[3] - q[0])))
        if res is None:      # card back / unreadable: report as face-down so the tracker ignores it
            out.append(Detection((cx, cy), q, size, np.zeros(13), np.zeros(4), 0.0, (-1, -1), False)); continue
        sc, pr, ps = res
        out.append(Detection((float(cx), float(cy)), q, size, pr, ps, sc, (int(pr.argmax()), int(ps.argmax()))))
    return out
