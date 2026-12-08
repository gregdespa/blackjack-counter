"""Build the template bank and train/export the ONNX MLP classifiers."""
from __future__ import annotations
import json, pathlib, time, sys
import numpy as np
from sklearn.neural_network import MLPClassifier
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType
from .dataset import make_all
from .classify import TemplateClassifier, MODELS_DIR, PS


def to_onnx(clf, n_in, path):
    onx = convert_sklearn(clf, initial_types=[("x", FloatTensorType([None, n_in]))],
                          options={id(clf): {"zipmap": False}}, target_opset=15)
    pathlib.Path(path).write_bytes(onx.SerializeToString())


def calibrate_template(tb, va):
    """Pick the softmax temperature minimising NLL on the VALIDATION split (unseen style)."""
    from .classify import _softmax
    rs = np.array([tb._scores(x.reshape(PS, PS), tb.rank_t) for x in va["R"][:1200]])
    ss = []
    for x in va["S"][:1200]:
        sc = tb._scores(x[:-1].reshape(PS, PS), tb.suit_t)
        mask = np.array([0, 1, 0, 1], bool) == bool(x[-1]); ss.append(np.where(mask, sc, sc - 0.5))
    ss = np.array(ss)
    def nll(S, y, k):
        P = np.array([_softmax(r, k) for r in S]); return float(-np.log(np.clip(P[np.arange(len(y)), y], 1e-6, 1)).mean())
    ks = [5, 10, 18, 30, 50, 80, 120, 200]
    kr = min(ks, key=lambda k: nll(rs, va["r"][:1200], k)); kss = min(ks, key=lambda k: nll(ss, va["s"][:1200], k))
    tb.k_rank, tb.k_suit = float(kr), float(kss)
    return tb


def main(seed=2025, quick=False):
    t0 = time.time()
    MODELS_DIR.mkdir(exist_ok=True)
    d = make_all(seed, *( (2500, 600, 1200) if quick else (14000, 2600, 5200) ))
    tr, va = d["train"], d["val"]
    # template bank from train split only
    rp = [x.reshape(PS, PS) for x in tr["R"]]; sp = [x[:-1].reshape(PS, PS) for x in tr["S"]]
    tb = TemplateClassifier.fit(rp, tr["r"], sp, tr["s"]); tb = calibrate_template(tb, va); tb.save(MODELS_DIR / "template_bank.npz")
    rank = MLPClassifier((192, 96), alpha=1e-4, max_iter=60, early_stopping=True, random_state=seed).fit(tr["R"], tr["r"])
    suit = MLPClassifier((96, 48), alpha=1e-4, max_iter=60, early_stopping=True, random_state=seed).fit(tr["S"], tr["s"])
    to_onnx(rank, tr["R"].shape[1], MODELS_DIR / "rank_mlp.onnx"); to_onnx(suit, tr["S"].shape[1], MODELS_DIR / "suit_mlp.onnx")
    info = {"seed": seed, "train_styles": [0, 1, 2, 3], "val_styles": [4], "test_styles": [5, 6],
            "n_train": len(tr["r"]), "val_rank_acc_sklearn": float(rank.score(va["R"], va["r"])),
            "val_suit_acc_sklearn": float(suit.score(va["S"], va["s"])), "template_k": [tb.k_rank, tb.k_suit], "train_seconds": time.time() - t0}
    (MODELS_DIR / "train_info.json").write_text(json.dumps(info, indent=1))
    np.savez_compressed(pathlib.Path(__file__).resolve().parent.parent / "datasets" / "synthetic_test_split.npz", **{k: v for k, v in d["test"].items()}) \
        if (pathlib.Path(__file__).resolve().parent.parent / "datasets").exists() else None
    return info


if __name__ == "__main__":
    print(json.dumps(main(quick="--quick" in sys.argv), indent=1))
