"""Repeated-sampling (Monte Carlo) experiment on the synthetic generator.

Question: across many independently generated datasets, how often do the
methods used in csat_drivers.ipynb (OLS regression with a 6-test Bonferroni
family; four group tests for the Model-D shift) reject a true null, detect a
true effect, and cover the true coefficient with their 95% interval?

Every number this script produces describes the behaviour of statistical
methods on data from analysis/synthetic_data_generator.py. None of it is a
finding about a real dealership, real customers, or real vehicles.

Three layers are kept separate throughout the report:
  1. ground truth         - the generator's parameters (ground_truth.json)
  2. single-dataset       - seed 20261016, analysed in csat_drivers.ipynb
  3. operating characteristics - this script: rates over N_REPLICATES datasets
     from a seed block that does not include seed 20261016.

Design
------
* Seeds: BASE_SEED, BASE_SEED+1, ..., BASE_SEED+N_REPLICATES-1 (contiguous).
* Each seed produces two datasets with the same random draws:
    - effect arm: the documented generator (Model-D shift = -0.6);
    - null arm:   generate(seed, group_effect=0.0), used only to check the
      size (false-positive rate) of the four group tests.
* Regression (effect arm only): overall_satisfaction ~ six scores +
  vehicle_model dummies (reference Model-A), listwise deletion -- the same
  model as the notebook.
* Truth for coverage and bias is computed per replicate: the generator
  z-scores each driver with that dataset's own SD (ddof=0), so the true
  raw-unit coefficient is weight / SD of that replicate's column. The CSV
  values are rounded to 2 decimals, so this truth is approximate to about
  0.1% of the coefficient; distractors have true coefficient 0 exactly.
* Every rate gets a Wilson score interval at 95% and 99%. Rates are
  estimates, not hypothesis tests, so they are not multiplicity-corrected;
  instead the acceptance rule (fixed before the run, checked in
  test_repeated_sampling.py) is that a nominal value must lie inside the
  rate's 99% Wilson interval.

Run from the repository root (about 2-3 minutes for 5,000 replicates):

    python analysis/repeated_sampling.py
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

import synthetic_data_generator as gen

BASE_SEED = 700000
N_REPLICATES = 5000
ALPHA = 0.05
FAMILY_SIZE = 6  # same per-stage Bonferroni family as the notebook

DRIVERS = list(gen.GROUND_TRUTH["driver_weights"])
DISTRACTORS = list(gen.GROUND_TRUTH["distractor_weights"])
PREDICTORS = DRIVERS + DISTRACTORS
GROUP_TESTS = [
    "kruskal_wallis_4_groups",
    "mann_whitney_d_vs_rest",
    "welch_t_d_vs_rest",
    "pairwise_mann_whitney_bonferroni6",
]
FLOAT_FORMAT = "%.10g"


def wilson(k: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion k/n."""
    if n <= 0:
        raise ValueError("n must be positive")
    z = stats.norm.ppf(1 - (1 - conf) / 2)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def true_coefficients(df: pd.DataFrame) -> dict[str, float]:
    """Per-replicate true raw-unit coefficient for each predictor."""
    truth = {v: 0.0 for v in DISTRACTORS}
    for v, w in gen.GROUND_TRUTH["driver_weights"].items():
        truth[v] = w / df[v].std(ddof=0)
    return truth


def fit_regression(df: pd.DataFrame):
    complete = df.dropna(subset=PREDICTORS)
    dummies = pd.get_dummies(complete["vehicle_model"], drop_first=True, dtype=float)
    X = sm.add_constant(pd.concat([complete[PREDICTORS], dummies], axis=1))
    return sm.OLS(complete["overall_satisfaction"], X).fit(), len(complete)


def group_test_pvalues(df: pd.DataFrame) -> dict[str, float]:
    x = df["repair_duration_score"]
    is_d = df["vehicle_model"] == "Model-D"
    groups = [x[df["vehicle_model"] == m] for m in gen.VEHICLE_MODELS]
    pairwise = [
        stats.mannwhitneyu(groups[i], groups[j], alternative="two-sided").pvalue
        for i in range(len(groups)) for j in range(i + 1, len(groups))
    ]
    return {
        "kruskal_wallis_4_groups": stats.kruskal(*groups).pvalue,
        "mann_whitney_d_vs_rest": stats.mannwhitneyu(x[is_d], x[~is_d], alternative="two-sided").pvalue,
        "welch_t_d_vs_rest": stats.ttest_ind(x[is_d], x[~is_d], equal_var=False).pvalue,
        "pairwise_mann_whitney_bonferroni6": min(1.0, min(pairwise) * len(pairwise)),
    }


def d_minus_rest(df: pd.DataFrame) -> float:
    x = df["repair_duration_score"]
    is_d = df["vehicle_model"] == "Model-D"
    return float(x[is_d].mean() - x[~is_d].mean())


def run_replicate(seed: int) -> dict:
    df = gen.generate(seed=seed)
    null_df = gen.generate(seed=seed, group_effect=0.0)
    model, n_complete = fit_regression(df)
    ci = model.conf_int(alpha=ALPHA)
    truth = true_coefficients(df)
    row = {"seed": seed, "n_complete_cases": n_complete}
    for v in PREDICTORS:
        row[f"{v}__coef"] = model.params[v]
        row[f"{v}__ci_low"] = ci.loc[v, 0]
        row[f"{v}__ci_high"] = ci.loc[v, 1]
        row[f"{v}__p"] = model.pvalues[v]
        row[f"{v}__true"] = truth[v]
        row[f"{v}__sd"] = df[v].std(ddof=0)
    for name, p in group_test_pvalues(df).items():
        row[f"effect__{name}__p"] = p
    for name, p in group_test_pvalues(null_df).items():
        row[f"null__{name}__p"] = p
    row["effect__d_minus_rest"] = d_minus_rest(df)
    row["null__d_minus_rest"] = d_minus_rest(null_df)
    return row


def run(n_replicates: int = N_REPLICATES, base_seed: int = BASE_SEED) -> pd.DataFrame:
    seeds = range(base_seed, base_seed + n_replicates)
    if gen.RANDOM_SEED in seeds:
        raise ValueError("seed block must not include the single-dataset seed")
    return pd.DataFrame([run_replicate(s) for s in seeds])


def _rate_row(arm, quantity, target, hits, nominal=np.nan):
    k, n = int(np.sum(hits)), len(hits)
    lo95, hi95 = wilson(k, n, 0.95)
    lo99, hi99 = wilson(k, n, 0.99)
    return dict(arm=arm, quantity=quantity, target=target, k=k, n=n, estimate=k / n,
                ci95_low=lo95, ci95_high=hi95, ci99_low=lo99, ci99_high=hi99, nominal=nominal)


def _mean_row(arm, quantity, target, values):
    values = np.asarray(values, dtype=float)
    m, se = values.mean(), values.std(ddof=1) / np.sqrt(len(values))
    z95, z99 = stats.norm.ppf(0.975), stats.norm.ppf(0.995)
    return dict(arm=arm, quantity=quantity, target=target, k=np.nan, n=len(values), estimate=m,
                ci95_low=m - z95 * se, ci95_high=m + z95 * se,
                ci99_low=m - z99 * se, ci99_high=m + z99 * se, nominal=np.nan)


def summarize(rep: pd.DataFrame) -> pd.DataFrame:
    rows = []
    bonf = ALPHA / FAMILY_SIZE
    for v in PREDICTORS:
        is_null = v in DISTRACTORS
        p = rep[f"{v}__p"]
        rows.append(_rate_row("regression", "reject_uncorrected", v, p < ALPHA,
                              ALPHA if is_null else np.nan))
        rows.append(_rate_row("regression", "reject_bonferroni6", v, p < bonf,
                              bonf if is_null else np.nan))
        covered = (rep[f"{v}__ci_low"] <= rep[f"{v}__true"]) & (rep[f"{v}__true"] <= rep[f"{v}__ci_high"])
        rows.append(_rate_row("regression", "ci95_coverage", v, covered, 1 - ALPHA))
        err = rep[f"{v}__coef"] - rep[f"{v}__true"]
        rows.append(_mean_row("regression", "bias", v, err))
        rows.append(dict(arm="regression", quantity="rmse", target=v, k=np.nan, n=len(err),
                         estimate=float(np.sqrt(np.mean(err ** 2))), ci95_low=np.nan, ci95_high=np.nan,
                         ci99_low=np.nan, ci99_high=np.nan, nominal=np.nan))
    null_p = rep[[f"{v}__p" for v in DISTRACTORS]]
    rows.append(_rate_row("regression", "fwer_uncorrected", "both_distractors", (null_p < ALPHA).any(axis=1)))
    rows.append(_rate_row("regression", "fwer_bonferroni6", "both_distractors", (null_p < bonf).any(axis=1)))
    std_est = np.column_stack([rep[f"{v}__coef"] * rep[f"{v}__sd"] for v in DRIVERS])
    true_order = np.argsort([-gen.GROUND_TRUTH["driver_weights"][v] for v in DRIVERS])
    rows.append(_rate_row("regression", "driver_rank_order_recovered", "all_4_drivers",
                          (np.argsort(-std_est, axis=1) == true_order).all(axis=1)))
    for name in GROUP_TESTS:
        rows.append(_rate_row("group_effect", "power", name, rep[f"effect__{name}__p"] < ALPHA))
        rows.append(_rate_row("group_null", "size", name, rep[f"null__{name}__p"] < ALPHA, ALPHA))
    rows.append(_mean_row("group_effect", "mean_difference", "d_minus_rest", rep["effect__d_minus_rest"]))
    rows.append(dict(arm="group_effect", quantity="sd_difference", target="d_minus_rest", k=np.nan,
                     n=len(rep), estimate=float(rep["effect__d_minus_rest"].std(ddof=1)),
                     ci95_low=np.nan, ci95_high=np.nan, ci99_low=np.nan, ci99_high=np.nan, nominal=np.nan))
    single = d_minus_rest(gen.generate())
    rows.append(dict(arm="group_effect", quantity="share_of_replicates_with_stronger_effect_than_single_dataset",
                     target="d_minus_rest", k=int((rep["effect__d_minus_rest"] < single).sum()), n=len(rep),
                     estimate=float((rep["effect__d_minus_rest"] < single).mean()),
                     ci95_low=np.nan, ci95_high=np.nan, ci99_low=np.nan, ci99_high=np.nan, nominal=np.nan))
    return pd.DataFrame(rows)


LABELS = {
    "repair_duration_score": "repair\nduration", "admission_process_score": "admission\nprocess",
    "staff_behavior_score": "staff\nbehaviour", "cost_satisfaction_score": "cost\nsatisfaction",
    "parts_availability_score": "parts\navailability", "facility_score": "facility",
    "kruskal_wallis_4_groups": "Kruskal-Wallis\n4 groups", "mann_whitney_d_vs_rest": "Mann-Whitney\nD vs rest",
    "welch_t_d_vs_rest": "Welch t\nD vs rest", "pairwise_mann_whitney_bonferroni6": "6 pairwise MW\nBonferroni",
}


def plot(summary: pd.DataFrame, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, grid = "#0b0b0b", "#52514e", "#e4e3df"
    blue, orange = "#2a78d6", "#eb6834"  # categorical slots 1 and 2
    plt.rcParams.update({"font.size": 9, "font.family": "DejaVu Sans", "axes.edgecolor": muted, "axes.labelcolor": ink,
                         "xtick.color": muted, "ytick.color": muted, "text.color": ink})
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), gridspec_kw={"width_ratios": [4, 2, 4]})
    reg = summary[summary.arm == "regression"]

    def dots(ax, targets, quantities, colors, names, offsets):
        for q, c, name, off in zip(quantities, colors, names, offsets):
            sub = reg[reg.quantity == q].set_index("target").loc[targets]
            x = np.arange(len(targets)) + off
            ax.errorbar(x, sub.estimate, yerr=[sub.estimate - sub.ci95_low, sub.ci95_high - sub.estimate],
                        fmt="o", ms=6, color=c, ecolor=c, elinewidth=2, capsize=0, label=name)
        ax.set_xticks(np.arange(len(targets)), [LABELS[t] for t in targets])

    ax = axes[0]
    dots(ax, DRIVERS, ["reject_uncorrected", "reject_bonferroni6"], [blue, orange],
         ["alpha = 0.05", "alpha = 0.05/6 (Bonferroni)"], [-0.12, 0.12])
    ax.set_ylim(0, 1.05)
    ax.set_title("Power\n(true drivers)", loc="left", fontsize=10)
    ax.set_ylabel("share of datasets where the test rejects")
    ax.legend(frameon=False, loc="lower left")

    ax = axes[1]
    dots(ax, DISTRACTORS, ["reject_uncorrected", "reject_bonferroni6"], [blue, orange],
         ["alpha = 0.05", "alpha = 0.05/6"], [-0.12, 0.12])
    for level in (ALPHA, ALPHA / FAMILY_SIZE):
        ax.axhline(level, color=muted, lw=1, ls="--")
    ax.text(-0.45, ALPHA, "0.05", va="bottom", ha="left", color=muted, fontsize=8)
    ax.text(-0.45, ALPHA / FAMILY_SIZE, "0.0083", va="bottom", ha="left", color=muted, fontsize=8)
    ax.set_ylim(0, 0.08)
    ax.set_xlim(-0.5, 1.5)
    ax.set_title("False positives\n(distractors, true effect 0)", loc="left", fontsize=10)

    ax = axes[2]
    grp = summary[summary.quantity == "power"].set_index("target").loc[GROUP_TESTS]
    x = np.arange(len(GROUP_TESTS))
    ax.errorbar(x, grp.estimate, yerr=[grp.estimate - grp.ci95_low, grp.ci95_high - grp.estimate],
                fmt="o", ms=6, color=blue, ecolor=blue, elinewidth=2, capsize=0)
    for xi, est in zip(x, grp.estimate):
        ax.text(xi + 0.12, est, f"{est:.3f}", va="center", fontsize=8, color=ink)
    ax.set_xticks(x, [LABELS[t] for t in GROUP_TESTS])
    ax.set_ylim(0.8, 1.0)
    ax.set_title("Power to detect the Model-D shift\n(-0.6 on repair_duration_score)", loc="left", fontsize=10)

    for ax in axes:
        ax.grid(axis="y", color=grid, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    n = int(grp.n.iloc[0])
    fig.suptitle(f"Repeated sampling on synthetic data: {n:,} generated datasets of N = {gen.N} "
                 f"(dots = rate, bars = 95% Wilson interval)", x=0.01, ha="left", fontsize=11)
    fig.tight_layout(w_pad=3)
    fig.savefig(path, dpi=150, metadata={"Software": None})
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--replicates", type=int, default=N_REPLICATES)
    parser.add_argument("--base-seed", type=int, default=BASE_SEED)
    args = parser.parse_args()

    here = Path(__file__).resolve().parent
    data_dir, fig_dir = here / "data", here / "figures"
    rep = run(args.replicates, args.base_seed)
    summary = summarize(rep)
    rep.to_csv(data_dir / "repeated_sampling_replicates.csv", index=False, float_format=FLOAT_FORMAT)
    summary.to_csv(data_dir / "repeated_sampling_summary.csv", index=False, float_format=FLOAT_FORMAT)
    config = {
        "description": "Repeated-sampling experiment on synthetic data only; not real dealership data.",
        "base_seed": args.base_seed,
        "n_replicates": args.replicates,
        "seeds": f"{args.base_seed}..{args.base_seed + args.replicates - 1}",
        "single_dataset_seed_excluded": gen.RANDOM_SEED,
        "n_per_dataset": gen.N,
        "alpha": ALPHA,
        "bonferroni_family_size": FAMILY_SIZE,
        "group_effect_arm": gen.GROUND_TRUTH["group_effect"]["effect"],
        "group_null_arm": 0.0,
        "acceptance_rule": "nominal value inside the 99% Wilson interval of each null rejection rate, "
                           "group-test size, and CI coverage rate",
        "generator_default_csv_sha256": hashlib.sha256(
            gen.generate().to_csv(index=False).encode()).hexdigest(),
    }
    (data_dir / "repeated_sampling_config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    plot(summary, fig_dir / "05_repeated_sampling.png")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
