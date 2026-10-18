"""Synthetic customer-satisfaction dataset with a DOCUMENTED, KNOWN generative
model — built specifically so the analysis in this folder can be validated
against ground truth ("did the statistical method recover the drivers that
were actually built into the data?"), rather than asserting that correlations
found in it are real business findings.

This is intentionally NOT the app's own demo-seed data (app/seed.py is
untouched and still drives the running application) and does NOT reuse the
official Q1-Q18 question wording from app/question_bank.py. The six service
indicators below are generic, self-explanatory synthetic variables invented
for this analysis only.

------------------------------------------------------------------------
GROUND TRUTH (the actual data-generating process, specified in this file and
in data/ground_truth.json; the analysis checks how well it can be recovered.
The repository history does not independently timestamp when these values
were fixed relative to the analysis):

  overall_satisfaction (0-10) is generated as:
      5.3                                        baseline
    + 0.35 * z(repair_duration_score)             STRONG driver
    + 0.25 * z(admission_process_score)           MODERATE driver
    + 0.15 * z(staff_behavior_score)               WEAK driver
    + 0.10 * z(cost_satisfaction_score)            WEAK driver
    + 0.00 * z(parts_availability_score)           NO EFFECT (distractor)
    + 0.00 * z(facility_score)                     NO EFFECT (distractor)
    + 0.18 * month_index_centered / n_months       small upward trend over time
    + Normal(0, 0.9) noise
  then clipped to [0, 10].

  z(x) = (x - mean(x)) / std(x) computed on the pre-noise driver score.

  Model-D vehicles get an additional -0.6 (0-10 scale) penalty on
  repair_duration_score only (a deliberate, documented group effect for the
  group-comparison section of the analysis to try to recover).

  ~5% of values in parts_availability_score and facility_score are set to
  missing (MCAR) to mimic real survey non-response; overall_satisfaction and
  the four real drivers are never missing (respondents who finish the
  overall question are assumed to have answered the core items).
------------------------------------------------------------------------

Run directly to regenerate analysis/data/synthetic_survey_data.csv and
analysis/data/ground_truth.json:

    python analysis/synthetic_data_generator.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

RANDOM_SEED = 20261016  # fixed for reproducibility
N = 800
MONTHS = ["2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09"]
VEHICLE_MODELS = ["Model-A", "Model-B", "Model-C", "Model-D"]

GROUND_TRUTH = {
    "n_rows": N,
    "random_seed": RANDOM_SEED,
    "baseline": 5.3,
    "driver_weights": {
        "repair_duration_score": 0.35,
        "admission_process_score": 0.25,
        "staff_behavior_score": 0.15,
        "cost_satisfaction_score": 0.10,
    },
    "distractor_weights": {
        "parts_availability_score": 0.0,
        "facility_score": 0.0,
    },
    "month_trend_weight": 0.18,
    "noise_sd": 0.9,
    "group_effect": {
        "variable": "repair_duration_score",
        "group": "Model-D",
        "effect": -0.6,
        "note": "Model-D vehicles score 0.6 points lower on repair_duration_score on average, before noise.",
    },
    "missingness": {
        "parts_availability_score": 0.05,
        "facility_score": 0.05,
        "mechanism": "MCAR (missing completely at random)",
    },
}


def _zscore(x: np.ndarray) -> np.ndarray:
    sd = x.std(ddof=0)
    if sd == 0:
        # Zero variance means every element already equals the mean, so the
        # numerator (x - mean) is identically 0 too -- the standardized
        # contribution is well-defined as 0, not undefined (avoids a 0/0
        # RuntimeWarning/NaN for degenerate inputs such as n=1).
        return np.zeros_like(x, dtype=float)
    return (x - x.mean()) / sd


def generate(seed: int = RANDOM_SEED, n: int = N, group_effect: float | None = None) -> pd.DataFrame:
    """Generate one synthetic dataset.

    group_effect overrides the documented Model-D shift on
    repair_duration_score (default: GROUND_TRUTH["group_effect"]["effect"]).
    It exists so the repeated-sampling experiment can calibrate the group
    tests under a true null (group_effect=0.0). The shift is a deterministic
    addition and consumes no random numbers, so the default call produces
    byte-identical output to the version without this parameter.
    """
    if group_effect is None:
        group_effect = GROUND_TRUTH["group_effect"]["effect"]
    rng = np.random.default_rng(seed)

    month = rng.choice(MONTHS, size=n)
    month_index = np.array([MONTHS.index(m) for m in month], dtype=float)
    month_index_centered = month_index - month_index.mean()

    vehicle_model = rng.choice(VEHICLE_MODELS, size=n, p=[0.30, 0.28, 0.27, 0.15])

    def score(mean: float, sd: float) -> np.ndarray:
        return np.clip(rng.normal(mean, sd, size=n), 0, 10)

    repair_duration_score = score(6.6, 1.6)
    repair_duration_score = np.where(
        vehicle_model == "Model-D",
        np.clip(repair_duration_score + group_effect, 0, 10),
        repair_duration_score,
    )
    admission_process_score = score(7.0, 1.4)
    staff_behavior_score = score(7.6, 1.3)
    cost_satisfaction_score = score(6.3, 1.7)
    parts_availability_score = score(6.8, 1.9)  # distractor
    facility_score = score(7.2, 1.5)             # distractor

    weighted_sum = (
        GROUND_TRUTH["driver_weights"]["repair_duration_score"] * _zscore(repair_duration_score)
        + GROUND_TRUTH["driver_weights"]["admission_process_score"] * _zscore(admission_process_score)
        + GROUND_TRUTH["driver_weights"]["staff_behavior_score"] * _zscore(staff_behavior_score)
        + GROUND_TRUTH["driver_weights"]["cost_satisfaction_score"] * _zscore(cost_satisfaction_score)
        + 0.0 * _zscore(parts_availability_score)
        + 0.0 * _zscore(facility_score)
    )
    month_trend = GROUND_TRUTH["month_trend_weight"] * month_index_centered / (len(MONTHS) - 1)
    noise = rng.normal(0, GROUND_TRUTH["noise_sd"], size=n)

    overall_satisfaction = np.clip(
        GROUND_TRUTH["baseline"] + weighted_sum + month_trend + noise, 0, 10
    )

    df = pd.DataFrame({
        "response_id": np.arange(1, n + 1),
        "month": month,
        "vehicle_model": vehicle_model,
        "repair_duration_score": repair_duration_score.round(2),
        "admission_process_score": admission_process_score.round(2),
        "staff_behavior_score": staff_behavior_score.round(2),
        "cost_satisfaction_score": cost_satisfaction_score.round(2),
        "parts_availability_score": parts_availability_score.round(2),
        "facility_score": facility_score.round(2),
        "overall_satisfaction": overall_satisfaction.round(2),
    })

    # Inject MCAR missingness into the two distractor columns only.
    for col in ("parts_availability_score", "facility_score"):
        rate = GROUND_TRUTH["missingness"][col]
        mask = rng.random(n) < rate
        df.loc[mask, col] = np.nan

    return df


def main():
    out_dir = Path(__file__).parent / "data"
    out_dir.mkdir(exist_ok=True)

    df = generate()
    csv_path = out_dir / "synthetic_survey_data.csv"
    df.to_csv(csv_path, index=False)

    gt_path = out_dir / "ground_truth.json"
    with open(gt_path, "w", encoding="utf-8") as f:
        json.dump(GROUND_TRUTH, f, indent=2, ensure_ascii=False)

    print(f"Wrote {len(df)} rows to {csv_path}")
    print(f"Wrote ground truth to {gt_path}")


if __name__ == "__main__":
    main()
