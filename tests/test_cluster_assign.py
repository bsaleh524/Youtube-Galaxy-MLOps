import logging

import numpy as np
import pytest

from pipeline import clusterlib
from pipeline.cluster import DRIFT_RECOMMEND, assign
from pipeline.galaxy_model import GalaxyModel, load_model, save_model
from pipeline.layout import start_positions, to_meta

DIM = 8
K = 3
PER = 4
N = K * PER


class PcaLayouter:
    """Recording layouter double: cold = first n coordinates x10, warm = the given init."""

    def __init__(self):
        self.cold_calls, self.warm_calls = [], []

    def cold(self, X, n_components):
        self.cold_calls.append((X, n_components))
        return np.asarray(X, dtype=np.float32)[:, :n_components] * 10

    def warm(self, X, init, n_components):
        self.warm_calls.append((X, init, n_components))
        return np.asarray(init, dtype=np.float32)


def unit(M):
    M = np.asarray(M, dtype=np.float32)
    return M / np.linalg.norm(M, axis=1, keepdims=True)


def vec(axis, jitter=0.0):
    v = np.zeros(DIM, dtype=np.float32)
    v[axis] = 1.0
    v[(axis + 4) % DIM] = jitter
    return v


def base_model():
    """12 creators, 4 per cluster along axes 0, 1, 2, with a UMAP-era meta (no `layout`)."""
    X = unit([vec(c, j) for c in range(K) for j in (0.0, 0.1, 0.2, 0.3)])
    ids = [f"fandom_{i}" for i in range(N)]
    hashes = [f"h{i}" for i in range(N)]
    labels = np.repeat(np.arange(K, dtype=np.int32), PER)
    rng = np.random.default_rng(1)
    meta = {"k": K, "seed": 42, "fit_run_id": "fit1", "cluster_keys": ["c001", "c002", "c003"],
            "embedding_model": "m", "embeddings_sha256": "old", "silhouette": 0.5, "umap": {}}
    model = GalaxyModel(
        meta=meta, centroids=unit(np.eye(DIM)[:K]), ids=ids, hashes=hashes, labels=labels,
        xy2=rng.normal(size=(N, 2)).astype(np.float32), xyz3=rng.normal(size=(N, 3)).astype(np.float32),
        neighbors=clusterlib.top_neighbors(X, 5),
    )
    return model, X, ids, hashes


def tsne_model():
    model, X, ids, hashes = base_model()
    model.meta = {k: v for k, v in model.meta.items() if k != "umap"}
    model.meta["layout"] = to_meta("L0", cold=True)
    return model, X, ids, hashes


def run(model, X, ids, hashes, layouter=None, **kw):
    return assign(X, ids, hashes, model, embeddings_sha256="new", run_id="a1", n_neighbors=5,
                  layouter=layouter or PcaLayouter(), **kw)


def rows(model):
    pos = {rid: i for i, rid in enumerate(model.ids)}
    return {rid: int(model.labels[i]) for rid, i in pos.items()}


def test_unchanged_creators_keep_cluster_identity():
    model, X, ids, hashes = base_model()
    before = rows(model)
    new_X = np.vstack([X, unit([vec(1, 0.05)])])
    out, _ = run(model, new_X, ids + ["fandom_100"], hashes + ["h100"])
    after = rows(out)
    for rid in ids:
        assert after[rid] == before[rid]


def test_new_creator_lands_in_nearest_cluster_and_is_laid_out():
    model, X, ids, hashes = base_model()
    v = unit([vec(2, 0.3)])
    out, report = run(model, np.vstack([X, v]), ids + ["fandom_100"], hashes + ["h100"])
    i = out.ids.index("fandom_100")
    assert out.labels[i] == 2
    assert out.xy2.shape == (N + 1, 2) and out.xyz3.shape == (N + 1, 3)
    assert report["added"] == 1 and report["reassigned"] == 0 and report["removed"] == 0


def test_changed_text_is_reassigned():
    model, X, ids, hashes = base_model()
    X2 = X.copy()
    X2[0] = unit([vec(1)])[0]  # creator 0 moved from cluster 0 to cluster 1's direction
    hashes2 = ["changed"] + hashes[1:]
    out, report = run(model, X2, ids, hashes2)
    assert out.labels[out.ids.index("fandom_0")] == 1
    assert out.hashes[out.ids.index("fandom_0")] == "changed"
    assert report["reassigned"] == 1 and report["added"] == 0


def test_removed_creator_is_gone_everywhere():
    model, X, ids, hashes = base_model()
    keep = [i for i in range(N) if i != 4]
    out, report = run(model, X[keep], [ids[i] for i in keep], [hashes[i] for i in keep])
    assert "fandom_4" not in out.ids and len(out.ids) == N - 1
    assert out.xy2.shape == (N - 1, 2) and out.neighbors.shape == (N - 1, 5)
    assert out.neighbors.max() < N - 1
    assert report["removed"] == 1


def test_neighbours_recomputed_over_all_vectors():
    model, X, ids, hashes = base_model()
    v = unit([vec(0, 0.05)])
    new_X = np.vstack([X, v])
    out, _ = run(model, new_X, ids + ["fandom_100"], hashes + ["h100"])
    assert np.array_equal(out.neighbors, clusterlib.top_neighbors(new_X, 5))


def test_keys_and_meta_identity_unchanged():
    model, X, ids, hashes = base_model()
    keys = list(model.meta["cluster_keys"])
    out, _ = run(model, np.vstack([X, unit([vec(1)])]), ids + ["fandom_100"], hashes + ["h100"])
    assert out.meta["cluster_keys"] == keys
    assert out.meta["k"] == K and out.meta["fit_run_id"] == "fit1"
    assert out.meta["embeddings_sha256"] == "new" and out.meta["last_assign_run_id"] == "a1"


def test_centroids_are_unit_mean_of_current_members():
    model, X, ids, hashes = base_model()
    v = unit([vec(1, 0.5)])
    new_X = np.vstack([X, v])
    out, _ = run(model, new_X, ids + ["fandom_100"], hashes + ["h100"])
    members = new_X[out.labels == 1]
    expected = members.mean(axis=0) / np.linalg.norm(members.mean(axis=0))
    assert np.allclose(out.centroids[1], expected, atol=1e-6)
    assert np.allclose(np.linalg.norm(out.centroids, axis=1), 1, atol=1e-6)


def test_emptied_cluster_keeps_key_and_centroid_and_has_no_leader():
    model, X, ids, hashes = base_model()
    keep = [i for i in range(N) if model.labels[i] != 2]
    out, report = run(model, X[keep], [ids[i] for i in keep], [hashes[i] for i in keep])
    assert out.meta["cluster_keys"][2] == "c003"
    assert np.array_equal(out.centroids[2], model.centroids[2])
    assert 2 not in clusterlib.leaders(X[keep], out.labels, out.centroids)
    assert report["empty_clusters"] == [2]


def test_drift_share_is_cumulative_since_fit(caplog):
    model, X, ids, hashes = base_model()
    new_X = np.vstack([X, unit([vec(0, 0.3)])])
    out, report = run(model, new_X, ids + ["fandom_100"], hashes + ["h100"])
    assert report["drift_share"] == pytest.approx(1 / (N + 1))
    # second run: change one more text; the first newcomer still counts
    hashes2 = ["changed"] + hashes[1:] + ["h100"]
    with caplog.at_level(logging.WARNING, logger="pipeline.cluster"):
        _, report2 = run(out, new_X, ids + ["fandom_100"], hashes2)
    assert report2["drift_share"] == pytest.approx(2 / (N + 1))
    assert report2["recluster_recommended"] is (2 / (N + 1) > DRIFT_RECOMMEND)
    assert ("re-cluster recommended" in caplog.text) is report2["recluster_recommended"]


def test_drift_above_threshold_warns_but_succeeds(caplog):
    model, X, ids, hashes = base_model()
    extra = unit([vec(c % K, 0.05 * c) for c in range(5)])
    with caplog.at_level(logging.WARNING, logger="pipeline.cluster"):
        _, report = run(model, np.vstack([X, extra]), ids + [f"fandom_{100 + i}" for i in range(5)],
                        hashes + [f"n{i}" for i in range(5)])
    assert report["drift_share"] == pytest.approx(5 / (N + 5))
    assert report["recluster_recommended"] is True
    assert "re-cluster recommended" in caplog.text


def test_fit_origin_round_trips(tmp_path):
    model, X, ids, hashes = base_model()
    out, _ = run(model, np.vstack([X, unit([vec(0)])]), ids + ["fandom_100"], hashes + ["h100"])
    assert out.from_fit.tolist() == [True] * N + [False]
    save_model(out, tmp_path / "g")
    back = load_model(tmp_path / "g")
    assert back.from_fit.tolist() == out.from_fit.tolist()


def test_first_switch_from_umap_model_is_cold():
    model, X, ids, hashes = base_model()
    lay = PcaLayouter()
    new_X = np.vstack([X, unit([vec(1, 0.05)])])
    out, report = run(model, new_X, ids + ["fandom_100"], hashes + ["h100"], lay)
    assert report["layout"] == "cold" and "layout_seconds" in report
    assert out.meta["layout"] == to_meta("a1", True)
    assert lay.warm_calls == [] and len(lay.cold_calls) == 2
    assert len(lay.cold_calls[0][0]) == N + 1
    assert out.labels[:N].tolist() == model.labels.tolist()
    assert out.meta["cluster_keys"] == model.meta["cluster_keys"]
    assert out.registry == model.registry


def test_tsne_model_refits_warm_from_previous_positions():
    model, X, ids, hashes = tsne_model()
    lay = PcaLayouter()
    out, report = run(model, X, ids, hashes, lay)
    assert report["layout"] == "warm" and lay.cold_calls == []
    assert out.meta["layout"] == to_meta("L0", False)
    (_, init2, d2), (_, init3, d3) = lay.warm_calls
    assert (d2, d3) == (2, 3)
    assert np.array_equal(init2, model.xy2) and np.array_equal(init3, model.xyz3)


def test_new_creator_starts_near_its_neighbours():
    model, X, ids, hashes = tsne_model()
    lay = PcaLayouter()
    v = unit([vec(2, 0.25)])
    new_X = np.vstack([X, v])
    new_ids = ids + ["fandom_100"]
    run(model, new_X, new_ids, hashes + ["h100"], lay)
    init2 = lay.warm_calls[0][1]
    expected = start_positions(new_X, new_ids, model.ids, model.xy2)
    assert np.array_equal(init2, expected)
    assert np.array_equal(init2[:N], model.xy2)


def test_removed_creator_dropped_from_layout():
    model, X, ids, hashes = tsne_model()
    keep = [i for i in range(N) if i != 4]
    lay = PcaLayouter()
    out, _ = run(model, X[keep], [ids[i] for i in keep], [hashes[i] for i in keep], lay)
    assert "fandom_4" not in out.ids
    assert out.xy2.shape == (N - 1, 2) and out.xyz3.shape == (N - 1, 3)
    assert lay.warm_calls[0][1].shape == (N - 1, 2)


def test_warm_result_aligned_to_previous():
    class Spin(PcaLayouter):
        def warm(self, X, init, n_components):
            super().warm(X, init, n_components)
            init = np.asarray(init, dtype=np.float32)
            rot = np.eye(n_components, dtype=np.float32)
            rot[:2, :2] = [[0, -1], [1, 0]]
            return (init @ rot) * 3

    model, X, ids, hashes = tsne_model()
    out, _ = run(model, X, ids, hashes, Spin())
    assert out.xy2.dtype == np.float32 and out.xyz3.dtype == np.float32
    # rotated back onto the previous layout, but the layouter's scale (x3) is kept
    c2, c3 = model.xy2.mean(0), model.xyz3.mean(0)
    assert np.allclose(out.xy2 - out.xy2.mean(0), (model.xy2 - c2) * 3, atol=1e-4)
    assert np.allclose(out.xyz3 - out.xyz3.mean(0), (model.xyz3 - c3) * 3, atol=1e-4)


def test_too_few_shared_falls_back_to_cold():
    model, X, ids, hashes = tsne_model()
    # keep only 5 old ids; the rest are new
    new_ids = ids[:5] + [f"new_{i}" for i in range(N - 5)]
    lay = PcaLayouter()
    out, report = run(model, X, new_ids, hashes[:5] + [f"n{i}" for i in range(N - 5)], lay)
    assert report["layout"] == "cold" and lay.warm_calls == []
    assert out.meta["layout"] == to_meta("a1", True)


def test_force_cold_goes_cold_on_a_tsne_model():
    model, X, ids, hashes = tsne_model()
    lay = PcaLayouter()
    out, report = run(model, X, ids, hashes, lay, force_cold=True)
    assert report["layout"] == "cold" and lay.warm_calls == [] and len(lay.cold_calls) == 2
    assert out.meta["layout"] == to_meta("a1", True)
    assert out.meta["cluster_keys"] == model.meta["cluster_keys"]


def test_warm_refit_after_switch_from_tiny_scale_model_barely_moves():
    """The switch must keep t-SNE's native scale, or every warm refit starts from shrunken
    positions, re-expands and never settles."""
    from pipeline.layout import TsneLayouter
    from pipeline.layout_check import movement

    rng = np.random.default_rng(0)
    centres = rng.normal(size=(4, 16)) * 3
    X = unit(np.vstack([c + rng.normal(size=(40, 16)) for c in centres]))
    n = len(X)
    ids = [f"f{i}" for i in range(n)]
    hashes = [f"h{i}" for i in range(n)]
    cent = unit(np.vstack([X[i * 40:(i + 1) * 40].mean(0) for i in range(4)]))
    model = GalaxyModel(
        meta={"k": 4, "seed": 42, "fit_run_id": "f", "cluster_keys": list("abcd"),
              "embedding_model": "m", "embeddings_sha256": "old", "silhouette": 0.5, "umap": {}},
        centroids=cent, ids=ids, hashes=hashes, labels=np.repeat(np.arange(4, dtype=np.int32), 40),
        xy2=(rng.normal(size=(n, 2)) * 0.05).astype(np.float32),
        xyz3=(rng.normal(size=(n, 3)) * 0.05).astype(np.float32),
        neighbors=clusterlib.top_neighbors(X, 5),
    )
    lay = TsneLayouter(perplexity=10, n_jobs=1)

    def go(m):
        return assign(X, ids, hashes, m, embeddings_sha256="new", run_id="r", n_neighbors=5, layouter=lay)

    cold, rep1 = go(model)
    warm, rep2 = go(cold)
    assert rep1["layout"] == "cold" and rep2["layout"] == "warm"
    mv = movement(warm.ids, warm.xy2, cold.ids, cold.xy2)
    assert mv["p95"] < 0.03, mv
