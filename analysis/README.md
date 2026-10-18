# Independent analysis (outside the application)

This folder is a separate, self-contained analytical exercise. It is **not**
part of the running FastAPI application, does not import from `app/`, and
does not use the official Q1–Q18 survey text (`app/question_bank.py`). It
checks how well the statistical methods the application relies on recover a
known answer from synthetic data. `report.md` is the write-up.

Results come in two layers, kept apart everywhere:

- **single-dataset illustration**: one generated dataset (seed `20261016`),
  analysed in `csat_drivers.ipynb`;
- **operating characteristics**: 5,000 independently generated datasets
  (seeds `700000`–`704999`), produced by `repeated_sampling.py`.

## What's here

| File | What it is |
|---|---|
| `synthetic_data_generator.py` | Generates `data/synthetic_survey_data.csv` from a documented model and writes `data/ground_truth.json`. `generate(group_effect=...)` overrides the Model-D shift (used only for the null arm of the repeated-sampling experiment); the default output is unchanged |
| `test_synthetic_data_generator.py` | Tests for the generator: schema, determinism, value ranges, missingness, and the documented driver/distractor/group-effect relationships |
| `csat_drivers.ipynb` | The single-dataset analysis, fully executed: correlation, regression, diagnostics, group comparison, trend; Section 8 reads the repeated-sampling results |
| `repeated_sampling.py` | The repeated-sampling experiment: false-positive rates, power, confidence-interval coverage and bias over 5,000 datasets |
| `test_repeated_sampling.py` | Tests for the experiment code (determinism, seeds, Wilson intervals, truth definition), byte-identity of the generator's default output, and the pre-set acceptance rule on the saved results |
| `report.md` | Short English report: question, data, methods, results, limitations |
| `data/` | Generated outputs, all regenerable, none hand-edited. Single dataset: `correlation_results.csv`, `regression_validation.csv`, `coefficient_recovery.csv`, `model_d_contrast.csv`, `robustness_check.csv`, `vif_table.csv`, `multiple_testing_sensitivity.csv`, `trend_results.csv`. Repeated sampling: `repeated_sampling_replicates.csv` (one row per dataset, with its seed), `repeated_sampling_summary.csv`, `repeated_sampling_config.json` |
| `figures/` | PNG charts: `01`–`04` from the notebook, `05_repeated_sampling.png` from `repeated_sampling.py` |
| `requirements.txt` | Dependencies for this analysis only, pinned to the versions it was run with (Python 3.11) |

## Reproducing this from scratch

```bash
cd saipa-csat-portfolio
python3.11 -m venv .venv-analysis
source .venv-analysis/bin/activate
pip install -r analysis/requirements.txt pytest

python analysis/synthetic_data_generator.py      # data/synthetic_survey_data.csv + ground_truth.json
python analysis/repeated_sampling.py             # data/repeated_sampling_*.csv/json + figures/05 (about 3 minutes)
jupyter nbconvert --to notebook --execute --inplace analysis/csat_drivers.ipynb   # single-dataset results + figures 01-04
python -m pytest analysis/ -v                    # generator and experiment tests
```

All three steps are deterministic: the seeds are fixed in the scripts, so
re-running reproduces the data and result files byte for byte (the notebook
differs only in execution timestamps).

The notebook does not assume a particular working directory: it looks for
`data/` relative to the current directory, so it runs from inside
`analysis/`, from the repository root, or from a standalone copy of the
`analysis/` folder.

## What this is not

- Not a claim about real customers, a real dealership, or real satisfaction
  drivers. Every figure describes synthetic data only.
- Not a change to `app/analytics.py` or `app/seed.py`. The running
  application is untouched by anything in this folder.
- Not machine learning. Correlation, OLS regression and non-parametric group
  tests only; no predictive model is trained or deployed.
