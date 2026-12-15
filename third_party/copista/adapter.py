import json
import os
import sys
from pathlib import Path
import numpy as np
from scipy.ndimage import maximum_filter
from scipy.special import expit, softmax
from copisteria.detect import Detector

meta = json.loads((Path(sys.argv[1]) / "copista-meta.json").read_text(encoding="utf8"))


class Det(Detector):
    def __init__(self, t, v):
        self.t, self.v = t, v
        self.classes = meta["classes"]
        self.attr_cls = [
            c.split("_")[0] in meta["attrClassPrefixes"] for c in self.classes
        ]
        self.slices = {a["name"]: (a["offset"], a["size"]) for a in meta["attrs"]}
        self.vocab = {a["name"]: a["vocab"] for a in meta["attrs"]}

    def run_array(self, arr, s, conf=0.05, cand_conf=None):
        x = np.pad(arr, [(0, -i % 32) for i in arr.shape], constant_values=1)
        f, obj, reg = self.t.run(None, {"image": x[None, None]})
        rows = self.decode(f, obj, reg, s, conf)
        self.candidates = []
        if cand_conf is not None and 0 < cand_conf < conf:
            self.candidates = [
                r for r in self.decode(f, obj, reg, s, cand_conf) if r["conf"] < conf
            ]
        return rows

    def decode(self, f, obj, reg, s, conf):
        h = expit(obj[0, 0])
        y, x = np.nonzero((h == maximum_filter(h, 3)) & (h > conf * 0.5))
        if not len(x):
            return []
        idx = np.argsort(-h[y, x])[:4000]
        y, x = y[idx], x[idx]
        c, ref, a, r = self.v.run(
            None,
            dict(f=f, reg=reg, cy=y[None].astype("int64"), cx=x[None].astype("int64")),
        )
        p = softmax(c[0], axis=-1)[:, : len(self.classes)]
        cls = p.argmax(1)
        score = h[y, x] * p.max(1)
        r = r[0] + ref[0][:, [2, 3, 0, 1]]
        wh = np.exp(r[:, :2]) * 4
        xy = (np.stack([x, y], 1).astype("f") + r[:, 2:]) * 4
        b = np.hstack([xy - wh / 2, xy + wh / 2])
        ids = np.where(score > conf)[0]
        ids = ids[np.argsort(-score[ids])]
        keep = []
        area = np.prod(b[:, 2:] - b[:, :2], axis=1)
        while len(ids):
            i = ids[0]
            keep.append(i)
            ids = ids[1:]
            inter = np.maximum(
                0, np.minimum(b[i, 2:], b[ids, 2:]) - np.maximum(b[i, :2], b[ids, :2])
            ).prod(1)
            ids = ids[
                (cls[ids] != cls[i]) | (inter <= 0.7 * (area[ids] + area[i] - inter))
            ]
        rows = self._records(
            dict(boxes=b[keep], scores=score[keep], cls=cls[keep], attrs=a[0, keep]), s
        )
        for row, j in zip(rows, keep):
            row["alternatives"] = {
                self.classes[c]: float(p[j, c]) for c in p[j].argsort()[-5:][::-1]
            }
        return rows


class Ev:
    feat_dim = 0

    def __init__(self, e, diagnostic):
        self.diagnostic = diagnostic
        self.analysis = None
        self.e = e

    def __call__(self, b, need_attn=False):
        b["pad"] = np.zeros(len(b["fam"]), bool)
        feed = {k: b[k][None].astype(v) for k, v in meta["evidence"]["inputs"].items()}
        if need_attn and self.analysis is None:
            self.analysis = self.diagnostic()
        outputs = (self.analysis if need_attn else self.e).run(None, feed)
        out = dict(zip(meta["evidence"]["outputs"], outputs))
        if need_attn:
            out["_attn"] = outputs[-2:]
        out["_evidence"] = {k[3:]: v for k, v in out.items() if k.startswith("ev_")}
        self.pri = {k[4:]: v for k, v in out.items() if k.startswith("pri_")}
        return out

    def priors(self, b):
        return self.pri


def load(models: Path, cuda: Path | None):
    import onnxruntime as ort

    if cuda:
        os.environ["PATH"] = str(cuda) + os.pathsep + os.environ["PATH"]
        ort.preload_dlls(directory=str(cuda))

    def session(name: str):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(6, os.cpu_count() or 1)
        provider = "CUDAExecutionProvider" if cuda else "CPUExecutionProvider"
        config = (
            {
                "use_tf32": "0",
                "arena_extend_strategy": "kSameAsRequested",
                "cudnn_conv_use_max_workspace": "0",
                "cudnn_conv_algo_search": "HEURISTIC",
            }
            if cuda
            else {}
        )
        sess = ort.InferenceSession(
            str(
                Path(__file__).with_name("attention.onnx")
                if name == "attention"
                else models / f"copista-{name}.onnx"
            ),
            opts,
            providers=[(provider, config)],
        )
        if sess.get_providers()[0] != provider:
            raise RuntimeError("CUDA unavailable. Select CPU manually.")
        sess.disable_fallback()
        if cuda:
            run = sess.run
            options = ort.RunOptions()
            options.add_run_config_entry(
                "memory.enable_memory_arena_shrinkage", "gpu:0"
            )
            sess.run = lambda outputs, inputs: run(outputs, inputs, options)
        return sess

    return Det(session("28m-trunk"), session("28m-verifier")), Ev(
        session("evidence"), lambda: session("attention")
    )
