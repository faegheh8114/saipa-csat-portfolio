# Independent analysis (outside the application)

This folder is a separate, self-contained analytical exercise. It is **not**
part of the running FastAPI application, does not import from `app/`, and
does not use the official Q1–Q18 survey text (`app/question_bank.py`). It
exists to validate the application's statistical methodology against a
synthetic dataset with a known, documented answer — see `report.md` for the
full write-up and motivation.

## What's here

| File | What it is |
|---|---|
| `synthetic_data_generator.py` | Generates `data/synthetic_survey_data.csv` from a documented generative process; also writes `data/ground_truth.json` |
| `test_synthetic_data_generator.py` | Automated tests for the generator — schema, determinism, value ranges, missingness, and the documented driver/distractor/group-effect relationships; see the file's own docstring for the run command |
| `csat_drivers.ipynb` | The analysis itself — fully executed (not a template); correlation, regression, group comparison, trend, all validated against the known ground truth |
| `report.md` | A 4–6 page English report summarizing the notebook's question, data, methodology, findings, and limitations |
| `data/` | Generated CSV/JSON outputs, including `robustness_check.csv` (Breusch–Pagan / HC3-robust-SE comparison), `vif_table.csv` (multicollinearity check on the fitted regression), and `multiple_testing_sensitivity.csv` (Bonferroni correction scope check across family sizes 6/12/13) — all regenerable, not hand-edited |
| `figures/` | PNG charts exported from the notebook (regenerable) |
| `requirements.txt` | Dependencies for this analysis only, pinned to the exact versions it was run with |

## Reproducing this from scratch

```bash
cd saipa-mashayekh-3299-csat
python3 -m venv .venv-analysis
source .venv-analysis/bin/activate
pip install -r analysis/requirements.txt

python analysis/synthetic_data_generator.py        # regenerates data/*.csv + ground_truth.json
jupyter nbconvert --to notebook --execute --inplace analysis/csat_drivers.ipynb  # regenerates every number/figure
```

The random seed (`20261016`) is fixed in `synthetic_data_generator.py`, so
re-running produces byte-identical data, and re-executing the notebook
produces the same statistical results reported in `report.md`.

The notebook's data-path resolution does not assume a particular working
directory: it works whether run from inside `analysis/` (the normal
repository layout) or from a standalone copy of the `analysis/` folder with
`data/` alongside it — verified by executing it from scratch in both
layouts.

## What this is not

- Not a claim about real customers, a real dealership, or real satisfaction
  drivers — every figure describes the synthetic dataset only.
- Not a replacement for, or a change to, `app/analytics.py` or
  `app/seed.py`. The running application is untouched by anything in this
  folder.
- Not machine learning. Correlation, OLS regression, and non-parametric
  group tests only — the same statistical family the application itself
  already uses, applied independently here for validation.
