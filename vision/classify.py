"""Card-corner classifiers: template matching (baseline) and MLP exported to ONNX."""
from __future__ import annotations
import json, pathlib, time
import cv2, numpy as np
from .render import W, H

PS = 24                                   # patch size fed to classifiers
RANK_BOX = (4, 46, 3, 37)                 # r0,r1,c0,c1 in canonical 140x200 card
SUIT_BOX = (50, 78, 6, 34)
MODELS_DIR = pathlib.Path(__file__).resolve().parent.parent / "models"


def _norm_patch(gray_roi):
    """Contrast-stretched inverse (ink = high) resized to PSxPS, values in [0,1]."""
    g = gray_roi.astype(np.float32)
    lo, hi = np.percentile(g, 2), np.percentile(g, 98)
    if hi - lo < 20:                              # blank / low contrast
        return np.zeros((PS, PS), np.float32)
    x = np.clip((hi - g) / (hi - lo), 0, 1)
    return cv2.resize(x, (PS, PS), interpolation=cv2.INTER_AREA)


def extract(card_bgr: np.ndarray):
    """Return (rank_patch, suit_patch, is_red, ink_ratio) from a canonical 140x200 card."""
    if card_bgr.shape[:2] != (H, W):
        card_bgr = cv2.resize(card_bgr, (W, H))
    gray = cv2.cvtColor(card_bgr, cv2.COLOR_BGR2GRAY)
    r0, r1, c0, c1 = RANK_BOX; s0, s1, d0, d1 = SUIT_BOX
    rp = _norm_patch(gray[r0:r1, c0:c1]); sp = _norm_patch(gray[s0:s1, d0:d1])
    reg = card_bgr[s0:s1, d0:d1].astype(np.int32)
    ink = sp > 0.5
    if ink.sum() < 10: return rp, sp, False, 0.0
    px = cv2.resize(reg.astype(np.uint8), (PS, PS), interpolation=cv2.INTER_AREA).astype(np.int32)[ink]
    is_red = float((px[:, 2] - px[:, 0]).mean()) > 35        # R - B
    return rp, sp, bool(is_red), float(ink.mean())


def _softmax(x, k):
    z = np.exp((x - x.max()) * k); return z / z.sum()


class TemplateClassifier:
    name = "template"
    min_conf = 0.35            # recommended per-frame confidence gate for the tracker

    def __init__(self, rank_t: np.ndarray, suit_t: np.ndarray, k_rank: float = 18.0, k_suit: float = 18.0):
        self.k_rank, self.k_suit = k_rank, k_suit
        self.rank_t = [t[2:-2, 2:-2].astype(np.float32) for t in rank_t]       # 20x20 cores
        self.suit_t = [t[2:-2, 2:-2].astype(np.float32) for t in suit_t]

    @staticmethod
    def fit(rank_patches, rank_labels, suit_patches, suit_labels):
        rt = np.stack([np.mean([p for p, l in zip(rank_patches, rank_labels) if l == k], 0) for k in range(13)])
        st = np.stack([np.mean([p for p, l in zip(suit_patches, suit_labels) if l == k], 0) for k in range(4)])
        return TemplateClassifier(rt, st)

    def save(self, path):
        np.savez(path, rank=np.stack(self.rank_t), suit=np.stack(self.suit_t),
                 k=np.array([self.k_rank, self.k_suit]))

    @staticmethod
    def load(path):
        d = np.load(path)
        pad = lambda a: np.pad(a, ((0, 0), (2, 2), (2, 2)))
        k = d["k"] if "k" in d.files else np.array([18.0, 18.0])
        return TemplateClassifier(pad(d["rank"]), pad(d["suit"]), float(k[0]), float(k[1]))

    @staticmethod
    def _scores(patch, templates):
        pad = patch.astype(np.float32)
        out = np.empty(len(templates), np.float32)
        for i, t in enumerate(templates):
            m = cv2.matchTemplate(pad, t, cv2.TM_CCOEFF_NORMED)
            out[i] = m.max()
        return out

    def predict(self, rp, sp, is_red):
        rs = self._scores(rp, self.rank_t); ss = self._scores(sp, self.suit_t)
        # colour prior: hearts(1)/diamonds(3) are red, spades(0)/clubs(2) black
        mask = np.array([0, 1, 0, 1], bool) == is_red
        ss = np.where(mask, ss, ss - 0.5)
        return _softmax(rs, self.k_rank), _softmax(ss, self.k_suit)


class OnnxClassifier:
    name = "mlp-onnx"
    min_conf = 0.55

    def __init__(self, rank_path, suit_path):
        import onnxruntime as ort
        so = ort.SessionOptions(); so.intra_op_num_threads = 1
        self.rs = ort.InferenceSession(str(rank_path), so, providers=["CPUExecutionProvider"])
        self.ss = ort.InferenceSession(str(suit_path), so, providers=["CPUExecutionProvider"])
        self.ri = self.rs.get_inputs()[0].name; self.si = self.ss.get_inputs()[0].name

    def predict(self, rp, sp, is_red):
        pr = self.rs.run(None, {self.ri: rp.reshape(1, -1).astype(np.float32)})[1][0]
        ps = self.ss.run(None, {self.si: np.concatenate([sp.reshape(-1), [float(is_red)]]).reshape(1, -1).astype(np.float32)})[1][0]
        return np.asarray(pr, np.float64), np.asarray(ps, np.float64)


def default_classifier(kind: str = "template"):
    if kind == "template":
        return TemplateClassifier.load(MODELS_DIR / "template_bank.npz")
    return OnnxClassifier(MODELS_DIR / "rank_mlp.onnx", MODELS_DIR / "suit_mlp.onnx")
