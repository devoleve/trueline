"""BM25, written out rather than imported.

Why hand-rolled: it is under a hundred lines, it makes the lexical arm inspectable,
and it keeps the zero-dependency promise. k1 and b are the standard defaults, and they are
written into baseline.json so a reader can see what a stored baseline was scored with.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

try:  # optional: numpy is not a dependency of the fast path, it is an accelerator
    import numpy as _np
except Exception:  # pragma: no cover - the pure path below is the promise
    _np = None

K1 = 1.5
B = 0.75

TOKEN = re.compile(r"[a-z0-9][a-z0-9'+#._-]*")
# A full stop belongs inside a token ("node.js", "1.5") and also ends every sentence, so the
# last word of every sentence used to be indexed as "forget." while the question asked for
# "forget" and the two never matched. Measured on the demo corpus, 8.3% of tokens ended in
# one. Only sentence punctuation is stripped; '+' in "c++" and '.' in "node.js" stay.
EDGE = ".,;:"


def tokenize(text: str) -> list[str]:
    # Fold accents before matching so Zürich contributes "zurich", never "z".
    # Letters that NFKD leaves intact (e.g. ø and ß) remain outside TOKEN.
    if not text.isascii():
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return [t.rstrip(EDGE) for t in TOKEN.findall(text.lower())]


class BM25:
    def __init__(self, docs: dict[str, str], k1: float = K1, b: float = B):
        self.k1, self.b = k1, b
        self.ids = list(docs)
        self.tokens = {i: tokenize(t) for i, t in docs.items()}
        self.lens = {i: len(t) for i, t in self.tokens.items()}
        self.avg = (sum(self.lens.values()) / len(self.lens)) if self.lens else 0.0
        self.tf = {i: Counter(t) for i, t in self.tokens.items()}
        df = Counter()
        for t in self.tf.values():
            df.update(t.keys())
        n = len(self.ids)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        # An inverted index, so a query touches only the documents that contain its terms
        # instead of every document in the corpus. Built only when numpy is importable:
        # without it the pure loop below is still correct, just slower.
        self._pos = {i: j for j, i in enumerate(self.ids)} if _np is not None else {}
        self._lens = _np.array([self.lens[i] for i in self.ids], dtype="float64") if _np is not None else None
        self._post: dict = {}
        if _np is not None:
            rows: dict[str, list] = {}
            for i in self.ids:
                j = self._pos[i]
                for t, f in self.tf[i].items():
                    rows.setdefault(t, []).append((j, f))
            self._post = {t: (_np.array([j for j, _ in v], dtype="int64"),
                              _np.array([f for _, f in v], dtype="float64"))
                          for t, v in rows.items()}

    def scores(self, query: str) -> dict[str, float]:
        q = tokenize(query)
        out = {}
        for i in self.ids:
            s = 0.0
            tf, ln = self.tf[i], self.lens[i] or 1
            for t in q:
                f = tf.get(t)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * ln / (self.avg or 1))
                s += self.idf.get(t, 0.0) * f * (self.k1 + 1) / denom
            out[i] = s
        return out

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        if _np is None:
            sc = self.scores(query)
            return sorted(((i, s) for i, s in sc.items() if s > 0), key=lambda x: -round(x[1], 9))[:k]
        # the same arithmetic as scores(), over the postings, one query term at a time
        acc = _np.zeros(len(self.ids), dtype="float64")
        touched = False
        for t in tokenize(query):
            post = self._post.get(t)
            if post is None:
                continue
            idx, tf = post
            denom = tf + self.k1 * (1 - self.b + self.b * self._lens[idx] / (self.avg or 1))
            acc[idx] += self.idf.get(t, 0.0) * tf * (self.k1 + 1) / denom
            touched = True
        if not touched:
            return []
        nz = _np.nonzero(acc)[0]
        if nz.size == 0:
            return []
        # tie-break on document order, exactly as the pure path's stable sort does, so the
        # two paths cannot disagree about which documents fill the last places
        order = _np.lexsort((nz, -_np.round(acc[nz], 9)))[:k]
        return [(self.ids[nz[j]], float(acc[nz[j]])) for j in order]
