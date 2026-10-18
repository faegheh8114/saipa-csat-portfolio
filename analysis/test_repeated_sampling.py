"""Tests for repeated_sampling.py and the generator's group_effect parameter.

Three kinds of check:

* deterministic - the generator's default output is byte-identical to the
  committed CSV; the runner is deterministic; seeds and truth are defined as
  documented; Wilson intervals match an independent implementation;
* consistency - the committed summary is exactly what summarize() produces
  from the committed per-replicate file, and the single-dataset replicate
  reproduces the notebook's committed regression and Model-D results;
* acceptance - the rule fixed before the 5,000-replicate run: every null
  rejection rate, group-test size and CI-coverage rate contains its nominal
  value inside its 99% Wilson interval.

The 5,000-replicate run itself is not repeated here (about 3 minutes); the
committed outputs are checked instead. Run from the repository root:

    pytest analysis/ -v
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from statsmodels.stats.proportion import proportion_confint

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import repeated_sampling as rs  # noqa: E402
import synthetic_data_generator as gen  # noqa: E402

DATA = HERE / "data"
DEFAULT_CSV_SHA256 = "d658864e1a207bc396bf102e0ea0f1cec2a719e7ab3a0373a8f154229792ae27"


# --- generator: default output unchanged by the group_effect parameter -----

def test_default_generator_output_is_byte_identical_to_committed_csv():
    generated = gen.generate().to_csv(index=False).encode()
    committed = (DATA / "synthetic_survey_data.csv").read_bytes()
    assert generated == committed
    # Pinned hash; depends on the pinned pandas/NumPy versions in requirements.txt.
    assert hashlib.sha256(generated).hexdigest() == DEFAULT_CSV_SHA256


def test_explicit_default_group_effect_equals_implicit_default():
    a = gen.generate(seed=123, n=500)
    b = gen.generate(seed=123, n=500, group_effect=gen.GROUND_TRUTH["group_effect"]["effect"])
    pd.testing.assert_frame_equal(a, b)


def test_group_effect_changes_only_model_d_repair_scores_and_the_outcome():
    with_shift = gen.generate()
    no_shift = gen.generate(group_effect=0.0)
    is_d = with_shift["vehicle_model"] == "Model-D"
    unchanged = [c for c in with_shift.columns if c not in ("repair_duration_score", "overall_satisfaction")]
    pd.testing.assert_frame_equal(with_shift[unchanged], no_shift[unchanged])
    repair_a, repair_b = with_shift["repair_duration_score"], no_shift["repair_duration_score"]
    assert (repair_a[~is_d] == repair_b[~is_d]).all()
    assert (repair_a[is_d] <= repair_b[is_d]).all()


@pytest.mark.parametrize("effect, expected", [(0.0, 0.0), (-0.6, -0.6)])
def test_group_effect_parameter_sets_the_model_d_shift(effect, expected):
    df = gen.generate(seed=1, n=200_000, group_effect=effect)
    is_d = df["vehicle_model"] == "Model-D"
    diff = df.loc[is_d, "repair_duration_score"].mean() - df.loc[~is_d, "repair_duration_score"].mean()
    assert abs(diff - expected) < 0.03


# --- runner: deterministic and defined as documented ------------------------

def test_runner_is_deterministic():
    a = rs.run(n_replicates=10, base_seed=900000)
    b = rs.run(n_replicates=10, base_seed=900000)
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_frame_equal(rs.summarize(a), rs.summarize(b))


def test_seed_block_excludes_the_single_dataset_seed():
    block = range(rs.BASE_SEED, rs.BASE_SEED + rs.N_REPLICATES)
    assert gen.RANDOM_SEED not in block
    with pytest.raises(ValueError):
        rs.run(n_replicates=3, base_seed=gen.RANDOM_SEED - 1)


@pytest.mark.parametrize("k, n", [(0, 10), (5, 10), (10, 10), (259, 5000), (4416, 5000)])
def test_wilson_matches_independent_implementation(k, n):
    expected = proportion_confint(k, n, alpha=0.05, method="wilson")
    assert rs.wilson(k, n) == pytest.approx(expected, abs=1e-12)


def test_true_coefficients_use_each_dataset_own_sd():
    df = gen.generate(seed=42, n=1000)
    truth = rs.true_coefficients(df)
    for v, w in gen.GROUND_TRUTH["driver_weights"].items():
        assert truth[v] == pytest.approx(w / df[v].std(ddof=0))
    for v in gen.GROUND_TRUTH["distractor_weights"]:
        assert truth[v] == 0.0


def test_single_dataset_replicate_reproduces_notebook_results():
    row = rs.run_replicate(gen.RANDOM_SEED)
    regression = pd.read_csv(DATA / "regression_validation.csv").set_index("variable")
    for v in rs.PREDICTORS:
        assert round(row[f"{v}__coef"], 3) == regression.loc[v, "regression_coef (raw units)"]
        assert round(row[f"{v}__p"], 4) == regression.loc[v, "regression_p"]
    model_d = pd.read_csv(DATA / "model_d_contrast.csv").set_index("quantity")["value"]
    assert round(row["effect__kruskal_wallis_4_groups__p"], 4) == model_d["Kruskal-Wallis p (pre-specified)"]
    assert round(row["effect__welch_t_d_vs_rest__p"], 4) == model_d["Welch t p (post hoc)"]
    assert round(row["effect__d_minus_rest"], 3) == model_d["mean difference, Model-D minus Models A-C"]


# --- committed outputs: consistent with each other and with the code -------

@pytest.fixture(scope="module")
def replicates():
    return pd.read_csv(DATA / "repeated_sampling_replicates.csv")


@pytest.fixture(scope="module")
def summary():
    return pd.read_csv(DATA / "repeated_sampling_summary.csv")


def test_committed_replicates_cover_the_documented_seed_block(replicates):
    assert replicates["seed"].tolist() == list(range(rs.BASE_SEED, rs.BASE_SEED + rs.N_REPLICATES))


def test_committed_config_matches_the_code():
    config = json.loads((DATA / "repeated_sampling_config.json").read_text(encoding="utf-8"))
    assert config["base_seed"] == rs.BASE_SEED
    assert config["n_replicates"] == rs.N_REPLICATES
    assert config["single_dataset_seed_excluded"] == gen.RANDOM_SEED
    assert config["generator_default_csv_sha256"] == DEFAULT_CSV_SHA256


def test_committed_summary_is_reproduced_from_committed_replicates(replicates, summary):
    recomputed = rs.summarize(replicates)
    assert list(recomputed[["arm", "quantity", "target"]].itertuples(index=False)) == \
        list(summary[["arm", "quantity", "target"]].itertuples(index=False))
    numeric = ["k", "n", "estimate", "ci95_low", "ci95_high", "ci99_low", "ci99_high", "nominal"]
    np.testing.assert_allclose(recomputed[numeric].to_numpy(float), summary[numeric].to_numpy(float),
                               rtol=1e-8, atol=1e-12, equal_nan=True)


# --- acceptance rule, fixed before the run ---------------------------------

def test_acceptance_rule_every_checked_rate_contains_its_nominal_value(summary):
    checked = summary[summary["nominal"].notna()]
    # 2 nulls x 2 thresholds + 6 coverage rates + 4 group-test sizes
    assert len(checked) == 14
    failures = checked[~((checked["ci99_low"] <= checked["nominal"]) & (checked["nominal"] <= checked["ci99_high"]))]
    assert failures.empty, failures[["quantity", "target", "estimate", "ci99_low", "ci99_high", "nominal"]]


def test_null_rates_are_reported_against_the_right_nominal_levels(summary):
    nulls = summary[summary["target"].isin(rs.DISTRACTORS) & summary["quantity"].str.startswith("reject")]
    expected = {"reject_uncorrected": rs.ALPHA, "reject_bonferroni6": rs.ALPHA / rs.FAMILY_SIZE}
    for _, row in nulls.iterrows():
        assert row["nominal"] == pytest.approx(expected[row["quantity"]])
