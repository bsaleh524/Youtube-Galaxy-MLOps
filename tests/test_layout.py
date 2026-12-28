import numpy as np
import pytest

from pipeline import clusterlib, layout


def _blobs(seed=0, n_blobs=4, per=40, dim=16):
    rng = np.random.default_rng(seed)
    centres = np.linalg.qr(rng.normal(size=(dim, dim)))[0][:n_blobs]
    X = np.vstack([c + 0.05 * rng.normal(size=(per, dim)) for c in centres])
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    labels = np.repeat(np.arange(n_blobs), per)
    return X.astype(np.float32), labels


def _layouter():
    return layout.TsneLayouter(perplexity=10, n_jobs=1)


def test_start_positions_keeps_known_ids():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(30, 8))
    ids = [f"a{i}" for i in range(30)]
    prev_ids = ids[::-1][:25]
    prev_pos = rng.normal(size=(25, 2)).astype(np.float32)
    out = layout.start_positions(X, ids, prev_ids, prev_pos, k=5)
    assert out.shape == (30, 2)
    for j, pid in enumerate(prev_ids):
        np.testing.assert_array_equal(out[ids.index(pid)], prev_pos[j])


def test_start_positions_places_new_id_at_mean_of_nearest():
    rng = np.random.default_rng(2)
    base = np.zeros(8)
    base[0] = 1.0
    other = np.zeros(8)
    other[1] = 1.0
    near = base + 0.01 * rng.normal(size=(10, 8))
    far = other + 0.01 * rng.normal(size=(10, 8))
    new = (base + 0.001 * rng.normal(size=8))[None]
    X = np.vstack([near, far, new])
    ids = [f"k{i}" for i in range(20)] + ["new"]
    prev_pos = rng.normal(size=(20, 2))
    out = layout.start_positions(X, ids, ids[:20], prev_pos, k=10)
    np.testing.assert_allclose(out[20], prev_pos[:10].mean(0))


def test_start_positions_needs_k_shared():
    X = np.random.default_rng(3).normal(size=(12, 4))
    ids = [f"a{i}" for i in range(12)]
    with pytest.raises(ValueError):
        layout.start_positions(X, ids, ids[:5], np.zeros((5, 2)), k=10)


def test_cold_layout_separates_blobs():
    X, labels = _blobs()
    Y = _layouter().cold(X, 2)
    assert Y.shape == (160, 2) and Y.dtype == np.float32
    within = np.mean([
        np.linalg.norm(Y[labels == b] - Y[labels == b].mean(0), axis=1).mean() for b in range(4)
    ])
    centres = np.array([Y[labels == b].mean(0) for b in range(4)])
    between = np.mean([np.linalg.norm(centres[i] - centres[j]) for i in range(4) for j in range(i)])
    assert within < 0.5 * between


def test_cold_3d_shape():
    X, _ = _blobs()
    Y = _layouter().cold(X, 3)
    assert Y.shape == (160, 3) and np.isfinite(Y).all()


def test_warm_from_converged_moves_little():
    X, _ = _blobs()
    lay = _layouter()
    cold = lay.cold(X, 2)
    warm = lay.warm(X, cold, 2)
    aligned = clusterlib.procrustes_align(warm, cold)
    move = np.linalg.norm(aligned - cold, axis=1)
    assert np.median(move) < 0.02 * np.ptp(cold, 0).max()


def test_warm_emits_no_init_warning(caplog):
    X, _ = _blobs()
    lay = _layouter()
    cold = lay.cold(X, 2)
    caplog.clear()
    with caplog.at_level("WARNING"):
        lay.warm(X, cold, 2)
    assert "Standard deviation of embedding" not in caplog.text


def test_to_meta():
    assert layout.to_meta("r1", True) == {
        "method": "tsne", "perplexity": 30, "metric": "cosine", "lineage": "r1", "cold": True,
    }
