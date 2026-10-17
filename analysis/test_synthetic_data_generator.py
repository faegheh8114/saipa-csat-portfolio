"""Tests for synthetic_data_generator.py.

These test the generator's documented guarantees -- schema, determinism,
value ranges, missingness, and the known driver/distractor relationships
built into GROUND_TRUTH -- not the statistical significance of any one
random sample. Where a check is necessarily statistical (e.g. "does the
documented -0.6 group effect show up"), it uses a large fixed-seed sample
and a deliberately generous tolerance band, so it fails only on a genuine
implementation defect, not on ordinary sampling noise.

Run with (from the analysis/ directory, inside the pinned environment):

    pip install -r requirements.txt
    pip install pytest
    pytest test_synthetic_data_generator.py -v

or, from the repository root:

    pytest analysis/test_synthetic_data_generator.py -v

This file is not part of the live application and does not import from
app/; it exercises analysis/synthetic_data_generator.py only.
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic_data_generator as gen  # noqa: E402

EXPECTED_COLUMNS = [
    "response_id", "month", "vehicle_model",
    "repair_duration_score", "admission_process_score", "staff_behavior_score",
    "cost_satisfaction_score", "parts_availability_score", "facility_score",
    "overall_satisfaction",
]
DRIVER_COLS = list(gen.GROUND_TRUTH["driver_weights"].keys())
DISTRACTOR_COLS = list(gen.GROUND_TRUTH["distractor_weights"].keys())
SCORE_COLS = DRIVER_COLS + DISTRACTOR_COLS
ALWAYS_PRESENT_COLS = [c for c in EXPECTED_COLUMNS if c not in DISTRACTOR_COLS]


# --- Schema and determinism (fully deterministic checks) -------------------

def test_schema_has_documented_columns():
    df = gen.generate(seed=1, n=50)
    assert list(df.columns) == EXPECTED_COLUMNS


def test_same_seed_is_deterministic():
    df1 = gen.generate(seed=7, n=200)
    df2 = gen.generate(seed=7, n=200)
    pd.testing.assert_frame_equal(df1, df2)


def test_different_seeds_produce_different_data():
    df1 = gen.generate(seed=1, n=200)
    df2 = gen.generate(seed=2, n=200)
    assert not df1["overall_satisfaction"].equals(df2["overall_satisfaction"])


def test_default_call_matches_documented_defaults():
    df = gen.generate()
    assert len(df) == gen.N == gen.GROUND_TRUTH["n_rows"]


@pytest.mark.parametrize("n", [1, 10, 237, 800])
def test_row_count_matches_requested_n(n):
    df = gen.generate(seed=1, n=n)
    assert len(df) == n


def test_response_id_is_unique_and_sequential():
    df = gen.generate(seed=1, n=100)
    assert df["response_id"].tolist() == list(range(1, 101))


def test_vehicle_model_and_month_only_contain_documented_categories():
    df = gen.generate(seed=5, n=2000)
    assert set(df["vehicle_model"].unique()) <= set(gen.VEHICLE_MODELS)
    assert set(df["month"].unique()) <= set(gen.MONTHS)


# --- Value ranges and missingness (deterministic invariants) ---------------

def test_score_and_outcome_columns_are_within_documented_range():
    df = gen.generate(seed=3, n=2000)
    for col in SCORE_COLS + ["overall_satisfaction"]:
        valid = df[col].dropna()
        assert (valid >= 0).all() and (valid <= 10).all(), f"{col} out of documented [0, 10] range"


def test_missingness_only_on_documented_distractor_columns():
    df = gen.generate(seed=4, n=5000)
    for col in ALWAYS_PRESENT_COLS:
        assert df[col].isna().sum() == 0, f"{col} should never be missing by design"
    for col in DISTRACTOR_COLS:
        rate = df[col].isna().mean()
        documented = gen.GROUND_TRUTH["missingness"][col]
        # Large-n single draw with a generous tolerance band: this should
        # only fail on a genuine defect (wrong rate, wrong column, or the
        # mechanism applied somewhere it shouldn't be), not sampling noise.
        assert abs(rate - documented) < 0.03, (
            f"{col} missingness rate {rate:.3f} is far from documented {documented}"
        )


# --- Documented data-generating relationships (large-n, generous tolerance) -

def test_documented_true_drivers_show_positive_association():
    # Tests the generator's structural behavior at a large, fixed-seed
    # sample, not the significance of any one draw. The threshold is
    # deliberately loose -- it should only fail if a driver's effect were
    # accidentally removed or reversed, not from ordinary sampling noise.
    df = gen.generate(seed=11, n=3000)
    for col in DRIVER_COLS:
        rho, _ = stats.spearmanr(df[col], df["overall_satisfaction"])
        assert rho > 0.05, f"{col} (documented driver) shows no meaningful positive association: rho={rho:.3f}"


def test_documented_distractors_show_near_zero_association():
    df = gen.generate(seed=11, n=3000)
    for col in DISTRACTOR_COLS:
        sub = df[[col, "overall_satisfaction"]].dropna()
        rho, _ = stats.spearmanr(sub[col], sub["overall_satisfaction"])
        assert abs(rho) < 0.1, f"{col} (documented distractor) shows unexpectedly large association: rho={rho:.3f}"


def test_model_d_group_effect_present_in_repair_duration_score():
    # Documented effect is -0.6; a wide band avoids brittleness to ordinary
    # sampling noise while still catching a missing, reversed, or
    # wrong-magnitude effect.
    df = gen.generate(seed=11, n=3000)
    model_d_mean = df.loc[df["vehicle_model"] == "Model-D", "repair_duration_score"].mean()
    other_mean = df.loc[df["vehicle_model"] != "Model-D", "repair_duration_score"].mean()
    gap = model_d_mean - other_mean
    assert -1.2 < gap < -0.2, f"Model-D vs. other models gap = {gap:.3f}, expected roughly -0.6"


# --- Ground truth / code consistency ---------------------------------------

def test_ground_truth_dict_matches_generator_constants():
    # GROUND_TRUTH is exported verbatim to data/ground_truth.json and read
    # directly by the notebook and report.md; this keeps it from silently
    # drifting out of sync with the code that actually implements it.
    assert gen.GROUND_TRUTH["random_seed"] == gen.RANDOM_SEED
    assert gen.GROUND_TRUTH["n_rows"] == gen.N
    assert set(gen.GROUND_TRUTH["driver_weights"]) | set(gen.GROUND_TRUTH["distractor_weights"]) == set(SCORE_COLS)
    assert gen.GROUND_TRUTH["group_effect"]["variable"] == "repair_duration_score"
    assert gen.GROUND_TRUTH["group_effect"]["group"] == "Model-D"
    assert gen.GROUND_TRUTH["missingness"]["parts_availability_score"] > 0
    assert gen.GROUND_TRUTH["missingness"]["facility_score"] > 0


# --- Zero-variance / single-observation edge case ---------------------------
#
# _zscore() divides by the input's standard deviation. Whenever that
# standard deviation is exactly 0 (guaranteed at n=1; theoretically possible
# for any constant array), the naive (x - x.mean()) / x.std(ddof=0) is a
# literal 0/0, which raises a RuntimeWarning and produces NaN. Because the
# numerator is identically 0 whenever the denominator is, the well-defined
# result is 0, not NaN -- these tests fail if that behavior regresses, or if
# a RuntimeWarning is emitted (promoted to an error via warnings.simplefilter).

def test_zscore_handles_single_observation_without_nan():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = gen._zscore(np.array([5.0]))
    assert result.shape == (1,)
    assert np.isfinite(result).all()
    assert result[0] == 0.0


def test_zscore_handles_constant_array_without_nan():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = gen._zscore(np.array([3.0, 3.0, 3.0]))
    assert np.isfinite(result).all()
    assert (result == 0.0).all()


def test_generate_single_row_has_no_nan_or_inf():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = gen.generate(seed=1, n=1)
    assert len(df) == 1
    assert np.isfinite(df["overall_satisfaction"].to_numpy()).all()
