"""Etykiety (dok. 08, §4) i przyczynowość cech (dok. 08, §5)."""

import numpy as np
from feniks_ai import config as C
from feniks_ai.dataset import Run
from feniks_ai.features import compute_features, failure_time_from_probes, feature_names, label_run
from feniks_ai.signals import METRIC_IDS


def _run(n_steps=200, fail_tick=None, seed=0):
    rng = np.random.default_rng(seed)
    n_ticks = n_steps * C.STEP_S // C.TICK_S
    probe = np.ones(n_ticks)
    if fail_tick is not None:
        probe[fail_tick:] = 0
    metrics = {m: rng.normal(100, 5, n_steps) for m in METRIC_IDS}
    return Run("r", "S1", np.arange(n_ticks) * float(C.TICK_S), probe,
               np.arange(n_steps) * float(C.STEP_S), metrics)


def test_t_fail_needs_three_consecutive_failed_probes():
    t = np.arange(10) * 5.0
    assert failure_time_from_probes(t, np.array([1, 0, 0, 1, 1, 1, 1, 1, 1, 1])) is None
    assert failure_time_from_probes(t, np.array([1, 1, 0, 0, 0, 1, 1, 1, 1, 1])) == 10.0


def test_missing_probe_is_not_a_failure():
    t = np.arange(6) * 5.0
    assert failure_time_from_probes(t, np.array([1, 0, np.nan, 0, 1, 1])) is None


def test_label_window_is_horizon_before_failure_and_after_is_masked():
    run = _run(n_steps=200, fail_tick=300)            # T_fail = 1500 s
    t_fail, y, mask = label_run(run)
    assert t_fail == 1500.0
    t = run.t_step
    assert y[(t >= 900) & (t < 1500)].all()           # [T_fail − 10 min, T_fail)
    assert not y[t < 900].any()
    assert not mask[t >= 1500].any()                  # awaria i po awarii — poza oceną


def test_run_without_failure_has_no_positive_labels():
    t_fail, y, mask = label_run(_run())
    assert t_fail is None and not y.any() and mask.all()


def test_features_are_causal():
    """Cechy w kroku t nie zależą od próbek z chwil > t."""
    run = _run(seed=1)
    X = compute_features(run.metrics)
    future = {m: v.copy() for m, v in run.metrics.items()}
    for v in future.values():
        v[150:] = 1e6
    X2 = compute_features(future)
    np.testing.assert_array_equal(X[:150], X2[:150])
    assert X.shape == (200, len(feature_names())) == (200, 12 * 7 + 4)


def test_features_tolerate_missing_samples():
    run = _run(seed=2)
    run.metrics["repl_backlog"][:] = np.nan            # np. eksporter bazy niedostępny
    X = compute_features(run.metrics)
    assert np.isfinite(X[:, -1]).all()                # missing_frac_5m zawsze policzalne


def test_training_weights_drop_only_unpredictable_positives():
    """Okna y = 1 sprzed wstrzyknięcia mają wagę 0 w uczeniu; etykiety się nie zmieniają."""
    from feniks_ai.train import training_weights
    t = np.arange(0, 1500, 15.0)
    y = ((t >= 900) & (t < 1500)).astype(int)        # T_fail = 1500 s, H = 600 s
    w = training_weights(t, y, t_scen=1200.0)        # degradacja 5 min < H
    assert (w[(t >= 900) & (t < 1200)] == 0).all()
    assert (w[t >= 1200] == 1).all() and (w[t < 900] == 1).all()
    assert (training_weights(t, y, None) == 1).all()  # S7 / brak logu wstrzyknięć


def test_theta_tie_break_picks_middle_of_plateau():
    from feniks_ai.methods import select_theta
    t = np.arange(0, 1500, 15.0)
    y = ((t >= 900) & (t < 1500)).astype(int)
    data = {"r": {"t": t, "y": y, "t_fail": 1500.0}}
    p = y.astype(float)                                # ryzyko 0/1 — F1 równe dla każdego θ
    best, rows = select_theta({"r": p}, data)
    assert len({round(r["f1"], 9) for r in rows}) == 1
    assert abs(best["theta"] - 0.5) < 0.011
