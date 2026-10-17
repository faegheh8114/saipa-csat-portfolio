"""Regression coverage for the Part 1 statistics-correctness pass:

  1. overview_metrics(): satisfaction/dissatisfaction percentages must use
     the eligible-observation denominator (surveys with a computed CSI),
     never the total survey count, and must expose that sample size.
  2. correlation_insights(): must use Spearman (documented rationale: 0-10
     ordinal ratings), report an independently-verifiable r/p-value, an
     approximate confidence interval with documented limitations, and a
     multiple-comparison-aware significance flag - never a bare,
     uncertainty-free coefficient.

Deterministic fixtures only - every expected value below is either a hand
computable statistic (overview_metrics; the bootstrap CI helper's own
documented pure-function behavior) or is cross-checked against an
independent call to scipy.stats.spearmanr on the exact same raw input
(never against the app's own output).
"""
import time

import numpy as np

from app import analytics
from app.analytics import _bootstrap_rho_ci_95, _format_p_value
from tests.conftest import make_customer, make_survey


# --------------------------------------------------------------------------
# overview_metrics(): eligible-sample denominator
# --------------------------------------------------------------------------

def test_satisfaction_and_dissatisfaction_pct_exclude_surveys_with_no_computed_csi(db_session, dealership):
    c1 = make_customer(db_session, phone="09177700001")
    c2 = make_customer(db_session, phone="09177700002")
    c3 = make_customer(db_session, phone="09177700003")

    surveys = [
        make_survey(db_session, c1, dealership, answers={"Q1": 8.0}),  # satisfied (csi=8.0)
        make_survey(db_session, c2, dealership, answers={"Q1": 5.0}),  # dissatisfied (csi=5.0)
        make_survey(db_session, c3, dealership, answers={}),           # no score question answered -> csi is None
    ]

    metrics = analytics.overview_metrics(db_session, surveys)
    assert metrics["n_customers"] == 3
    # The eligible population for these two rates is the 2 surveys that
    # actually produced a CSI - the 3rd (missing data) must neither count
    # as satisfied, dissatisfied, nor silently dilute the denominator.
    assert metrics["n_scored"] == 2
    assert metrics["satisfaction_pct"] == 50.0      # 1 of 2 eligible, not 1 of 3
    assert metrics["dissatisfaction_pct"] == 50.0    # 1 of 2 eligible, not 1 of 3


def test_overview_metrics_n_scored_is_zero_and_percentages_none_when_nothing_is_scorable(db_session, dealership):
    c1 = make_customer(db_session, phone="09177700004")
    surveys = [make_survey(db_session, c1, dealership, answers={})]
    metrics = analytics.overview_metrics(db_session, surveys)
    assert metrics["n_customers"] == 1
    assert metrics["n_scored"] == 0
    assert metrics["satisfaction_pct"] is None
    assert metrics["dissatisfaction_pct"] is None


# --------------------------------------------------------------------------
# _bootstrap_rho_ci_95 / _format_p_value: pure-function unit checks
#
# These intentionally do NOT reproduce the implementation's own resampling
# loop - they check independent, implementation-agnostic properties a
# correct percentile-bootstrap CI must have (brackets the sample rho,
# widens with less data, degenerate input is refused rather than
# fabricated), using scipy.stats.spearmanr directly to derive the point
# estimate being checked against.
# --------------------------------------------------------------------------

def test_bootstrap_ci_brackets_the_actual_sample_spearman_rho():
    from scipy import stats as scipy_stats
    rng = np.random.RandomState(0)
    x = rng.normal(size=40)
    y = x + rng.normal(scale=0.5, size=40)  # a real, noisy, monotonic-ish relationship
    sample_rho, _ = scipy_stats.spearmanr(x, y)
    lo, hi = _bootstrap_rho_ci_95(x, y)
    assert lo <= round(float(sample_rho), 2) <= hi
    assert -1.0 <= lo <= hi <= 1.0


def test_bootstrap_ci_is_wider_for_a_smaller_sample_of_the_same_relationship():
    rng = np.random.RandomState(1)
    x_full = rng.normal(size=60)
    y_full = x_full + rng.normal(scale=0.8, size=60)
    lo_big, hi_big = _bootstrap_rho_ci_95(x_full, y_full)
    lo_small, hi_small = _bootstrap_rho_ci_95(x_full[:12], y_full[:12])
    assert (hi_small - lo_small) > (hi_big - lo_big)


def test_bootstrap_ci_is_none_for_a_constant_variable_rather_than_fabricated():
    x = np.array([5.0] * 12)  # zero variance - rho is undefined for every resample
    y = np.arange(12, dtype=float)
    assert _bootstrap_rho_ci_95(x, y) is None


def test_bootstrap_ci_is_deterministic_across_repeated_calls():
    rng = np.random.RandomState(2)
    x = rng.normal(size=25)
    y = x * 2 + rng.normal(scale=0.3, size=25)
    assert _bootstrap_rho_ci_95(x, y) == _bootstrap_rho_ci_95(x, y)


def test_bootstrap_ci_resamples_pairs_jointly_not_independently():
    """x and y are IDENTICAL (rho=1.0 for every possible resample, since
    whatever index is drawn, x[idx] == y[idx] exactly). If the
    implementation ever resampled the two variables independently instead
    of resampling shared pair-indices, this relationship would be
    destroyed and the interval would collapse toward 0 instead of staying
    pinned near 1 - this test would then fail."""
    identical = np.arange(1, 21, dtype=float)
    lo, hi = _bootstrap_rho_ci_95(identical, identical)
    assert lo > 0.9 and hi > 0.9


def test_bootstrap_ci_matches_an_independent_per_resample_scipy_reference():
    """Independent reference implementation: calls scipy.stats.spearmanr
    once per resample in a plain Python loop (the original, unoptimized
    approach) using the identical seeded index sequence, and checks the
    vectorized production implementation returns the exact same interval
    - i.e. the vectorization is a performance change only, never a
    change in the statistic being computed."""
    from scipy import stats as scipy_stats

    def reference_ci(x_values, y_values, n_boot=analytics.CORRELATION_BOOTSTRAP_N, seed=analytics.CORRELATION_BOOTSTRAP_SEED):
        x = np.asarray(x_values, dtype=float)
        y = np.asarray(y_values, dtype=float)
        n = len(x)
        rng = np.random.RandomState(seed)
        boot_rhos = []
        for _ in range(n_boot):
            idx = rng.randint(0, n, size=n)
            rho, _ = scipy_stats.spearmanr(x[idx], y[idx])
            if not np.isnan(rho):
                boot_rhos.append(rho)
        if len(boot_rhos) < n_boot // 2:
            return None
        lo, hi = np.percentile(boot_rhos, [2.5, 97.5])
        return round(float(lo), 2), round(float(hi), 2)

    rng = np.random.RandomState(9)
    x = rng.normal(size=30)
    y = x * 0.7 + rng.normal(scale=0.9, size=30)
    assert _bootstrap_rho_ci_95(x, y) == reference_ci(x, y)


def test_bootstrap_ci_completes_quickly_enough_for_a_synchronous_page_load():
    """Regression guard for a confirmed defect: an earlier per-resample
    Python-loop version of this helper cost ~7 seconds for a full
    correlation_insights() dashboard call on realistic demo data (4 pairs,
    n up to 36) - independently timed, not estimated. The vectorized
    replacement must stay far below any page-load-relevant budget."""
    rng = np.random.RandomState(3)
    x = rng.normal(size=36)
    y = x * 0.5 + rng.normal(scale=1.0, size=36)
    started = time.perf_counter()
    _bootstrap_rho_ci_95(x, y)
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0  # generous budget; observed is ~0.02s


def test_format_p_value_uses_lt_threshold_below_one_thousandth():
    assert _format_p_value(0.00001) == "<0.001"


def test_format_p_value_rounds_to_three_decimals_otherwise():
    assert _format_p_value(0.1234) == "=0.123"


# --------------------------------------------------------------------------
# correlation_insights(): method, coefficient, p-value, CI, significance
# --------------------------------------------------------------------------

def test_correlation_insights_insufficient_sample_is_labeled_explicitly_not_computed(db_session, dealership):
    for i in range(3):  # below CORRELATION_MIN_N (8)
        c = make_customer(db_session, phone=f"09177701{i:03d}")
        make_survey(db_session, c, dealership, answers={"Q4": i + 1, "Q1": i + 1})

    insights = analytics.correlation_insights(db_session, lang="en")
    result = insights[0]
    assert result["n"] == 3
    assert result["r"] is None
    assert result["p_value"] is None
    assert result["method"] == "spearman"
    assert "Not enough data" in result["note"]


def test_correlation_insights_matches_independent_scipy_computation(db_session, dealership):
    """Cross-checks the app's own r/p-value against a separate, direct call
    to scipy.stats.spearmanr on the identical raw data - verifying the
    wiring, not re-deriving the statistical theory."""
    from scipy import stats as scipy_stats

    q4_values = list(range(1, 11))
    q1_values = [6, 9, 2, 7, 4, 10, 1, 8, 3, 5]  # an arbitrary permutation - weak/no real relationship
    for i in range(10):
        c = make_customer(db_session, phone=f"09177702{i:03d}")
        make_survey(db_session, c, dealership, answers={"Q4": q4_values[i], "Q1": q1_values[i]})

    expected_r, expected_p = scipy_stats.spearmanr(q4_values, q1_values)
    expected_r = round(float(expected_r), 2)
    expected_p = round(float(expected_p), 4)

    insights = analytics.correlation_insights(db_session, lang="en")
    result = insights[0]
    assert result["n"] == 10
    assert result["r"] == expected_r
    assert result["p_value"] == expected_p
    assert result["method"] == "spearman"
    assert "causal" in result["note"]
    # This specific permutation is not expected to show a real relationship -
    # assert the significance flags follow directly from the computed p-value
    # rather than hardcoding a pass/fail (robust to the exact permutation).
    assert result["significant"] == (expected_p < analytics.CORRELATION_ALPHA)
    bonferroni_alpha = analytics.CORRELATION_ALPHA / len(analytics.CORRELATION_PAIRS)
    assert result["significant_after_correction"] == (expected_p < bonferroni_alpha)
    if not result["significant"]:
        assert "not statistically significant" in result["note"]


def test_correlation_insights_strong_relationship_reports_a_ci_and_tiny_p_value(db_session, dealership):
    """A near-perfect monotonic relationship (one adjacent rank swap out of
    10) has a hand-computable Spearman rho via the standard rank-distance
    formula: rho = 1 - 6*sum(d_i^2) / (n*(n^2-1)) = 1 - 12/990 = 0.9879 -> 0.99."""
    q4_values = list(range(1, 11))
    q1_values = [1, 2, 3, 4, 6, 5, 7, 8, 9, 10]  # positions 5 and 6 (1-indexed) swapped
    for i in range(10):
        c = make_customer(db_session, phone=f"09177703{i:03d}")
        make_survey(db_session, c, dealership, answers={"Q4": q4_values[i], "Q1": q1_values[i]})

    insights = analytics.correlation_insights(db_session, lang="en")
    result = insights[0]
    assert result["n"] == 10
    assert result["r"] == 0.99
    assert result["p_value"] < 0.001
    assert result["significant"] is True
    assert result["significant_after_correction"] is True  # survives the Bonferroni-adjusted threshold too
    assert result["ci_low"] is not None and result["ci_high"] is not None
    assert result["ci_low"] <= result["r"] <= result["ci_high"]
    assert "remains statistically significant even after correcting" in result["note"]


def test_correlation_insights_r_and_n_are_identical_across_languages_only_text_differs(db_session, dealership):
    q4_values = list(range(1, 11))
    q1_values = [1, 2, 3, 4, 6, 5, 7, 8, 9, 10]
    for i in range(10):
        c = make_customer(db_session, phone=f"09177704{i:03d}")
        make_survey(db_session, c, dealership, answers={"Q4": q4_values[i], "Q1": q1_values[i]})

    fa = analytics.correlation_insights(db_session, lang="fa")
    en = analytics.correlation_insights(db_session, lang="en")
    assert fa[0]["r"] == en[0]["r"]
    assert fa[0]["n"] == en[0]["n"]
    assert fa[0]["p_value"] == en[0]["p_value"]
    assert fa[0]["ci_low"] == en[0]["ci_low"]
    assert fa[0]["ci_high"] == en[0]["ci_high"]
    assert fa[0]["significant_after_correction"] == en[0]["significant_after_correction"]
    assert "علّی" in fa[0]["note"]
    assert "causal" in en[0]["note"]


# --------------------------------------------------------------------------
# Audit follow-ups: zero variance, tied ranks, and the Bonferroni family size
# --------------------------------------------------------------------------

def test_correlation_insights_zero_variance_column_is_labeled_inconclusive_not_fabricated(db_session, dealership):
    """If every respondent happened to give the exact same Q1 rating, the
    correlation with Q4 is mathematically undefined (scipy returns NaN).
    Before this fix, a NaN p-value compared with `<` silently evaluated to
    False, producing a fabricated-looking "not significant" result instead
    of the actual inconclusive/undefined state."""
    for i in range(10):
        c = make_customer(db_session, phone=f"09177705{i:03d}")
        make_survey(db_session, c, dealership, answers={"Q4": i + 1, "Q1": 5.0})  # Q1 constant

    insights = analytics.correlation_insights(db_session, lang="en")
    result = insights[0]
    assert result["n"] == 10
    assert result["r"] is None
    assert result["p_value"] is None
    assert result["significant"] is None
    assert result["significant_after_correction"] is None
    assert "cannot be estimated" in result["note"]
    assert "undefined" in result["note"]


def test_correlation_insights_handles_heavily_tied_ranks_without_crashing_or_nan(db_session, dealership):
    """Real 0-10 Likert ratings on a moderate sample routinely tie. Ties
    must not crash spearmanr or silently produce a NaN/garbage result -
    scipy's average-rank tie handling must come through cleanly."""
    q1_values = [5, 5, 5, 6, 6, 6, 7, 7, 7, 8]  # heavy ties, but real variance
    q4_values = [3, 4, 3, 5, 6, 5, 8, 7, 8, 9]  # also tied, real variance
    for i in range(10):
        c = make_customer(db_session, phone=f"09177706{i:03d}")
        make_survey(db_session, c, dealership, answers={"Q4": q4_values[i], "Q1": q1_values[i]})

    insights = analytics.correlation_insights(db_session, lang="en")
    result = insights[0]
    assert result["n"] == 10
    assert result["r"] is not None and -1.0 <= result["r"] <= 1.0
    assert result["p_value"] is not None and 0.0 <= result["p_value"] <= 1.0
    assert result["ci_low"] is not None and result["ci_high"] is not None


def test_bonferroni_correction_uses_the_full_four_pair_family_even_when_only_one_pair_has_data(db_session, dealership):
    """Only Q4/Q1 are answered here - the other 3 CORRELATION_PAIRS have no
    data and are skipped entirely. The Bonferroni divisor must still be the
    fixed family size (4), not shrink to the number of pairs that happened
    to have enough data this call - otherwise the correction would get
    weaker exactly when fewer relationships are actually being examined,
    the opposite of conservative."""
    assert len(analytics.CORRELATION_PAIRS) == 4
    q4_values = list(range(1, 11))
    q1_values = [1, 2, 3, 4, 6, 5, 7, 8, 9, 10]  # same near-perfect relationship as above (r=0.99)
    for i in range(10):
        c = make_customer(db_session, phone=f"09177707{i:03d}")
        make_survey(db_session, c, dealership, answers={"Q4": q4_values[i], "Q1": q1_values[i]})

    insights = analytics.correlation_insights(db_session, lang="en")
    assert len(insights) == 1  # the other 3 pairs' columns don't exist at all -> skipped, not "insufficient data"

    result = insights[0]
    expected_bonferroni_alpha = analytics.CORRELATION_ALPHA / 4
    assert result["significant_after_correction"] == (result["p_value"] < expected_bonferroni_alpha)
    assert "4 relationships" in result["note"]
