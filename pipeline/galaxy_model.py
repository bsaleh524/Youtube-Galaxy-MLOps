"""The persisted galaxy cluster model: what fit mode produces and assign mode reuses.

    data/model/galaxy/
        model.json      k, seed, fit_run_id, embedding_model, embeddings_sha256, silhouette,
                        cluster_keys (index = KMeans label; filled by the naming step), layout params
        centroids.npy   (k, dim) float32, unit length
        layout.npz      ids, hashes, labels, xy2, xyz3, neighbors (rows index into ids),
                        from_fit (True where the row was placed by the last fit, not by assign)
        registry.json   cluster key -> name, colour, source (pipeline/names.py)
    data/model/galaxy.prev/   the model before the last save (for alignment and name carry-over)

Saving writes a sibling .tmp dir and swaps it in, so a crash never leaves half a model.
No pickles: the layout is plain arrays. Leftover umap*.pkl files from older models are ignored
and not carried into a new save.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class GalaxyModel:
    meta: dict
    centroids: np.ndarray
    ids: list[str]
    hashes: list[str]
    labels: np.ndarray
    xy2: np.ndarray
    xyz3: np.ndarray
    neighbors: np.ndarray
    from_fit: np.ndarray = field(default=None)  # bool per row; None means all True
    registry: dict | None = None  # filled by the naming step in fit mode

    def __post_init__(self):
        if self.from_fit is None:
            self.from_fit = np.ones(len(self.ids), dtype=bool)


def save_model(model: GalaxyModel, path: Path) -> None:
    """Save atomically (write a sibling .tmp dir, then swap it in)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    prev = path.with_name(path.name + ".prev")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    try:
        (tmp / "model.json").write_text(json.dumps(model.meta, indent=1), encoding="utf-8")
        np.save(tmp / "centroids.npy", model.centroids)
        np.savez(
            tmp / "layout.npz",
            ids=np.array(model.ids),
            hashes=np.array(model.hashes),
            labels=model.labels,
            xy2=model.xy2,
            xyz3=model.xyz3,
            neighbors=model.neighbors,
            from_fit=model.from_fit,
        )
        if model.registry is not None:
            (tmp / "registry.json").write_text(json.dumps(model.registry, indent=1, ensure_ascii=False), encoding="utf-8")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    if path.exists():
        if prev.exists():
            shutil.rmtree(prev)
        os.rename(path, prev)
    os.rename(tmp, path)


def load_model(path: Path) -> GalaxyModel:
    path = Path(path)
    meta = json.loads((path / "model.json").read_text(encoding="utf-8"))
    lay = np.load(path / "layout.npz")
    return GalaxyModel(
        meta=meta,
        centroids=np.load(path / "centroids.npy"),
        ids=lay["ids"].tolist(),
        hashes=lay["hashes"].tolist(),
        labels=lay["labels"],
        xy2=lay["xy2"],
        xyz3=lay["xyz3"],
        neighbors=lay["neighbors"],
        from_fit=lay["from_fit"] if "from_fit" in lay.files else None,
        registry=json.loads((path / "registry.json").read_text(encoding="utf-8"))
        if (path / "registry.json").exists()
        else None,
    )
