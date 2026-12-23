# Statistical test suite

The unit tests in `tests/` check that each function does what it says. This folder checks
something different: **that the release gate gives the right answer as a statistical
decision rule**. These tests run thousands of simulated releases where the correct answer is
known, and measure how often apoptosis gets it wrong.

They run with every `pytest` call, including CI, so a future change can't quietly break a
statistical guarantee.

```bash
uv run pytest                          # everything, including this suite (~2 min)
uv run pytest tests/statistical        # only this suite
uv run pytest -m "not statistical"     # fast local loop without it (CI still runs it)
```

## How the tests work

- **Simulated releases.** Each test generates champion/challenger data with a known truth
  (for example "the two models are identical" or "the challenger is worse by exactly the
  margin"), runs the gate hundreds of times, and counts the verdicts.
- **Deterministic.** Every simulation uses a fixed seed, so a test either always passes or
  always fails for a given version of the code. There is no flakiness.
- **Tolerances.** A target like "SHIP at most 2.5% of the time" is checked with a tolerance
  of 3 standard errors of the simulated rate (`upper_bound` / `lower_bound` in
  `stat_helpers.py`). That separates real defects (for example 7% or 20%) from simulation
  noise (for example 2.9%).
- **Data shapes.** Simulations cover normal, skewed (lognormal), heavy-tailed (Student t,
  2.5 df), binary and rare-event (2%) metrics, from n=5 up to 300,000 rows.

The suite was validated against release `v0.2.0a1`, which had the defects listed in the
history table below: **25 of its tests fail on that version and all pass on 0.2.0.**

## What is tested

### `test_paired_calibration.py`: paired superiority test (Scenarios 1, 3, 14, 16)

| Test | Property | Target |
|---|---|---|
| `test_identical_models_rarely_ship` | With identical models, SHIP is rare for every data shape and sample size (n=5 to 300) | SHIP ≤ 2.5% |
| `test_ci_coverage_normal` | The 95% confidence interval contains the true difference | ≈ 95% at n=10, 30, 100 |
| `test_ci_coverage_heavy_tails` | Coverage on heavy-tailed data stays acceptable | ≥ 89% |
| `test_real_power_at_reported_mde_large_n` / `_small_n` | At a true effect equal to the reported MDE, the gate ships about 80% of the time | ≈ 80% at n=200 and n=15 |
| `test_clear_improvement_ships` | A large real improvement is detected (the gate isn't over-conservative) | SHIP ≥ 95% |
| `test_clear_regression_never_ships` | A large real regression is never shipped | SHIP = 0% |

### `test_non_inferiority_and_slices.py`: safeguards (Scenario 15) and slices (Scenario 16)

| Test | Property | Target |
|---|---|---|
| `test_non_inferiority_never_ships_at_the_margin` | Challenger truly worse by exactly the margin | SHIP ≤ 2.5% |
| `test_non_inferiority_ships_when_unchanged_and_well_powered` | No change, enough data | SHIP ≥ 90% |
| `test_non_inferiority_underpowered_is_inconclusive_not_ship` | No change, too little data | INCONCLUSIVE ≥ 90%, SHIP = 0% |
| `test_slices_identical_models_rarely_block` | Family-wise false alarm across 30 slices (Holm-Bonferroni) | DO NOT SHIP ≤ 5% |
| `test_slices_heavy_tails_rarely_block` | Same, with heavy-tailed data | DO NOT SHIP ≤ 5% |
| `test_slice_regression_is_caught_and_never_shipped` | 0.3 SD drop in 1 of 10 slices | DO NOT SHIP ≥ 90%, SHIP = 0% |
| `test_small_regression_in_many_slices_is_never_shipped` | 0.3 SD drop in 1 of 50 small slices | SHIP = 0% |
| `test_drop_inside_margin_does_not_block_at_scale` | A 0.02 drop with margin 0.05 and lots of data is tolerated | DO NOT SHIP = 0%, SHIP ≥ 80% |

### `test_unpaired_calibration.py`: shadow traffic (Scenario 19)

| Test | Property | Target |
|---|---|---|
| `test_equal_means_rarely_ship` | Equal means with unequal group sizes and spreads (200 vs 200, 500 vs 50, 1000 vs 20, 8 vs 8) | SHIP ≤ 2.5% |
| `test_equal_means_skewed_rarely_ship` | Same with skewed data | SHIP ≤ 2.5% |
| `test_equal_rates_binary_rarely_ship` | Same with a binary metric | SHIP ≤ 2.5% |
| `test_real_improvement_is_detected` | +0.3 SD improvement, 200 vs 200 | SHIP ≈ 85% (power) |

### `test_reference_values.py`: exact formulas

Holm-Bonferroni, Cohen's κ, Fleiss' κ and Krippendorff's α (nominal) are compared with
independent from-scratch implementations on hundreds of random inputs. They must agree to
1e-12.

### `test_robustness.py`: determinism, inputs and data-type traps

- Same data gives the same result, and **reordering rows doesn't change the p-value or
  verdict**, even for borderline data with p ≈ alpha.
- Invalid inputs (NaN, infinity, empty, n=1, length mismatch, 2D arrays) raise clear errors.
- pandas Series are **paired by index, not position**, and misaligned indices raise.
- Exact-match scoring treats `"1"`, `1`, `1.0` and `np.int64(1)` as equal, so it doesn't
  depend on how a CSV reader typed each column. Missing values never match.
- Slice labels `1` and `"1"` stay separate. NaN, None and blank slice labels raise.
- The paired bootstrap on **300,000 rows stays under 400 MB** of memory.

### `test_cli_contract.py`: exit codes CI pipelines rely on

| Situation | Exit code |
|---|---|
| Clear improvement, all slices fine | 0 (SHIP) |
| Regression in one slice | 1 (DO NOT SHIP) |
| Slices too small to rule out a drop of the margin | 3 (INCONCLUSIVE) |
| Missing column, missing data file, config typo, unsupported scenario | 2 (error) |

## Known limitations (marked `xfail`)

These tests describe the behaviour we want but don't have yet. They're marked
`xfail(strict=False)`, so they don't break the build, and they show up as `XPASS` once
fixed. When that happens, remove the marker so the fix is protected.

| Test | Current behaviour | Wanted |
|---|---|---|
| `test_ci_coverage_very_skewed_known_limitation` | 95% CI covers ~87–89% on very skewed (lognormal) data | ≈ 95% |
| `test_tiny_samples_do_not_ship_known_limitation` | `min_n` only warns, so n=2 can SHIP | Block small samples by default |

## Defects this suite would have caught

| Defect (found in v0.2.0a1) | Caught by |
|---|---|
| Unpaired test shipped 15–28% of the time with unequal group sizes and spreads | `test_equal_means_rarely_ship` |
| n=5–10 shipped identical models up to 7% of the time; CI coverage 88% at n=10 | `test_identical_models_rarely_ship`, `test_ci_coverage_normal` |
| Drops inside the margin blocked releases at scale | `test_drop_inside_margin_does_not_block_at_scale` |
| Verdict flipped when rows were reordered | `test_row_order_does_not_change_result` |
| Numeric-looking labels scored every row 0 | `test_exact_match_normalizes_numeric_looking_labels` |
| 250k rows ran out of memory | `test_paired_bootstrap_memory_is_bounded` |
| Config errors exited 1 (same as DO NOT SHIP); pre-computed scores ran nothing | `test_cli_contract.py` |

## Adding a new test

1. Put it in the matching file, or a new `test_*.py` in this folder with
   `pytestmark = pytest.mark.statistical`.
2. Use a fixed seed (`np.random.default_rng(<unique number>)`) and the helpers in
   `stat_helpers.py`.
3. State the target rate and check it with `upper_bound` / `lower_bound`, rather than a
   hand-picked number.
4. Check that the test **fails** on code with the defect it guards against. A statistical
   test that can't fail isn't testing anything.
5. Keep the whole suite under ~3 minutes: use `SIM_CFG` (500 bootstrap resamples) and
   100–400 repetitions.
