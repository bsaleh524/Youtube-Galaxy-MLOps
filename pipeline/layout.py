"""t-SNE layout (openTSNE): cold fits, warm refits from previous positions, start positions."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Protocol

import numpy as np

TSNE_PARAMS = {"perplexity": 30, "metric": "cosine"}
WARM_ITERS = {2: 250, 3: 150}
START_NEIGHBOURS = 10


@contextmanager
def _quiet_init_warning():
    """Drop openTSNE's high-variance init warning (a logging record, not warnings.warn).

    We intentionally warm-start from last week's converged, full-scale positions; the spike
    showed this keeps movement tiny.
    """
    log = logging.getLogger("openTSNE.tsne")

    def keep(record: logging.LogRecord) -> bool:
        return "Standard deviation of embedding" not in record.getMessage()

    log.addFilter(keep)
    try:
        yield
    finally:
        log.removeFilter(keep)


class Layouter(Protocol):
    def cold(self, X: np.ndarray, n_components: int) -> np.ndarray: ...

    def warm(self, X: np.ndarray, init: np.ndarray, n_components: int) -> np.ndarray: ...


class TsneLayouter:
    def __init__(self, seed: int = 42, perplexity: float = 30, n_jobs: int = -1):
        self.seed = seed
        self.perplexity = perplexity
        self.n_jobs = n_jobs

    def _fit(self, X: np.ndarray, n_components: int, **kwargs) -> np.ndarray:
        from openTSNE import TSNE

        tsne = TSNE(
            n_components=n_components,
            perplexity=self.perplexity,
            metric=TSNE_PARAMS["metric"],
            n_jobs=self.n_jobs,
            random_state=self.seed,
            negative_gradient_method="bh" if n_components == 3 else "fft",
            **kwargs,
        )
        return np.asarray(tsne.fit(X), dtype=np.float32)

    def cold(self, X: np.ndarray, n_components: int) -> np.ndarray:
        return self._fit(X, n_components, initialization="pca")

    def warm(self, X: np.ndarray, init: np.ndarray, n_components: int) -> np.ndarray:
        with _quiet_init_warning():
            return self._fit(
                X,
                n_components,
                initialization=np.asarray(init, dtype=np.float32),
                early_exaggeration_iter=0,
                n_iter=WARM_ITERS[n_components],
            )


def start_positions(
    X: np.ndarray,
    ids: list[str],
    prev_ids: list[str],
    prev_pos: np.ndarray,
    k: int = START_NEIGHBOURS,
) -> np.ndarray:
    """Starting layout for `ids`: known ids keep their position, new ids go to the mean
    position of their k nearest (cosine) shared ids."""
    prev_row = {pid: i for i, pid in enumerate(prev_ids)}
    shared = [i for i, cid in enumerate(ids) if cid in prev_row]
    if len(shared) < k:
        raise ValueError(f"only {len(shared)} shared ids, need at least {k}")
    out = np.zeros((len(ids), prev_pos.shape[1]), dtype=np.float32)
    for i in shared:
        out[i] = prev_pos[prev_row[ids[i]]]
    new = [i for i in range(len(ids)) if ids[i] not in prev_row]
    if new:
        Xn = np.asarray(X, dtype=np.float64)
        Xn = Xn / np.maximum(np.linalg.norm(Xn, axis=1, keepdims=True), 1e-12)
        sims = Xn[new] @ Xn[shared].T
        nearest = np.argpartition(-sims, k - 1, axis=1)[:, :k]
        shared_pos = out[shared]
        for row, i in enumerate(new):
            out[i] = shared_pos[nearest[row]].mean(0)
    return out


def to_meta(lineage: str, cold: bool) -> dict:
    return {"method": "tsne", **TSNE_PARAMS, "lineage": lineage, "cold": cold}
