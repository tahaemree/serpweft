# Pre-registered SEO studies

`gsc_study.py` freezes a treatment-control URL-pair study *before* deployment and later evaluates linked aggregate exports through `gsc_ops.cohort(data)`. All outputs are **observational only** and never establish causality.

For the underlying cohort rules and standalone `serpweft-ops cohort` format, see [MEASURE.md](MEASURE.md).

## Storage and immutability

Use a private, existing absolute directory via `--dir` (or `GSC_STUDY_DIR` / `GSC_EXPERIMENTS_DIR`).

- Studies are written once to `study-<id>.json` using exclusive private creation (`O_CREAT | O_EXCL`, mode `0o600`).
- Each record stores a canonical SHA-256 `digest` over its frozen registration fields (`id`, `site_url`, `locale`, `device`, `template`, `search_type`, `commit`, `primary_metric`, `registered_on`, `deployed_on`, `horizon_days`, `pairs`, and optional `rollback_of`, `note`, `power_plan`).
- There is no edit, update, or delete command. An accidental edit fails digest verification. Keep the original digest independently in trusted deployment logs. A writer who controls local records could also replace a digest.
- Duplicate study IDs, duplicate digests, and duplicate `(site_url, locale, device, template, search_type, commit, horizon_days, pairs)` registrations are rejected.
- Optional saved evaluation snapshots (`--save`) are written once to `study-<id>.<horizon>.eval.json` without modifying the study file.
- Symlinked study files, input files, and oversized records are refused.

## 1. Power and sample-size guidance

Plan your pair count before freezing a study using `power`. It uses a two-sided normal approximation assuming independent pairs.

Save `power.json`:

```json
{
  "metric": "relative",
  "sd": 0.12,
  "mde": 0.10,
  "alpha": 0.05,
  "power": 0.80,
  "baseline_clicks": 100
}
```

```sh
python gsc_study.py power power.json
```

You can supply `pairs` and `sd` to compute the minimum detectable effect (`mde`), or `mde` and `sd` to compute `required_pairs`, or all three to also see `achieved_power` and `underpowered`.

## 2. Register before deployment

Freeze the exact property, single `locale`, single `device`, single `template`, `search_type` (defaults to `"web"`), lowercase commit SHA, immutable `primary_metric` (`"absolute"` or `"relative"`), `deployed_on`, chosen `horizon_days` (`7`, `14`, or `28`), and disjoint `[treatment_url, control_url]` pairs inside `site_url`.

Registration fails if `registered_on > deployed_on`. Use one study per property, locale, device, template, and search type.

Save `study.json`:

```json
{
  "id": "product-title-01",
  "site_url": "sc-domain:example.org",
  "locale": "en-US",
  "device": "mobile",
  "template": "product",
  "search_type": "web",
  "commit": "deadbee",
  "primary_metric": "relative",
  "registered_on": "2026-01-01",
  "deployed_on": "2026-01-02",
  "horizon_days": 14,
  "note": "Product title pattern test",
  "power_plan": {
    "alpha": 0.05,
    "power": 0.80,
    "target_mde": 0.10
  },
  "pairs": [
    ["https://example.org/t/1", "https://example.org/c/1"],
    ["https://example.org/t/2", "https://example.org/c/2"],
    ["https://example.org/t/3", "https://example.org/c/3"],
    ["https://example.org/t/4", "https://example.org/c/4"],
    ["https://example.org/t/5", "https://example.org/c/5"],
    ["https://example.org/t/6", "https://example.org/c/6"],
    ["https://example.org/t/7", "https://example.org/c/7"],
    ["https://example.org/t/8", "https://example.org/c/8"],
    ["https://example.org/t/9", "https://example.org/c/9"],
    ["https://example.org/t/10", "https://example.org/c/10"]
  ]
}
```

```sh
python gsc_study.py register study.json --dir /path/to/private/studies --registered-on 2026-01-01
```

For `deployed_on: "2026-01-02"` and `horizon_days: 14`, launch day is excluded and the three consecutive equal windows are:

- `pre1`: `2025-12-05` to `2025-12-18`
- `pre2`: `2025-12-19` to `2026-01-01`
- `post`: `2026-01-03` to `2026-01-16`

Inspect or list stored studies (digest verified on every read):

```sh
python gsc_study.py show product-title-01 --dir /path/to/private/studies
python gsc_study.py list --dir /path/to/private/studies --site sc-domain:example.org
```

## 3. Evaluate linked aggregate data

Once the post window settles with `final` data, save `eval.json`. Each page entry holds `[pre1_clicks, pre2_clicks, post_clicks]` (use `null` for missing windows).

Evaluation is **refused** (exit code `2`) if any of the following occur:

- Missing required fields (`site_url`, `locale`, `device`, `template`, `commit`, `days`, `overlap`, `pages`, or `search_type` for non-`"web"` studies).
- Mismatched `study_id`, `study_digest`, `site_url`, `locale`, `device`, `template`, `search_type`, `commit`, `days`, or `windows`.
- `overlap` is missing, `null`, `true`, or anything other than explicit `false`.
- `data_state` is supplied and is not `"final"`.
- `as_of` is supplied and is earlier than the end of `post`.
- `pairs` is supplied and does not match the frozen registered pairs exactly (order and URLs).
- `confounded_controls` includes a treatment URL, duplicate URL, or unknown URL.

```json
{
  "site_url": "sc-domain:example.org",
  "locale": "en-US",
  "device": "mobile",
  "template": "product",
  "search_type": "web",
  "commit": "deadbee",
  "days": 14,
  "overlap": false,
  "data_state": "final",
  "as_of": "2026-01-20",
  "windows": {
    "pre1": ["2025-12-05", "2025-12-18"],
    "pre2": ["2025-12-19", "2026-01-01"],
    "post": ["2026-01-03", "2026-01-16"]
  },
  "pages": {
    "https://example.org/t/1": [100, 100, 128],
    "https://example.org/c/1": [100, 100, 105],
    "https://example.org/t/2": [100, 100, 132],
    "https://example.org/c/2": [100, 100, 105],
    "https://example.org/t/3": [100, 100, 130],
    "https://example.org/c/3": [100, 100, 105],
    "https://example.org/t/4": [100, 100, 129],
    "https://example.org/c/4": [100, 100, 105],
    "https://example.org/t/5": [100, 100, 131],
    "https://example.org/c/5": [100, 100, 105],
    "https://example.org/t/6": [100, 100, 130],
    "https://example.org/c/6": [100, 100, 105],
    "https://example.org/t/7": [100, 100, 127],
    "https://example.org/c/7": [100, 100, 105],
    "https://example.org/t/8": [100, 100, 133],
    "https://example.org/c/8": [100, 100, 105],
    "https://example.org/t/9": [100, 100, 130],
    "https://example.org/c/9": [100, 100, 105],
    "https://example.org/t/10": [100, 100, 130],
    "https://example.org/c/10": [100, 100, 105]
  }
}
```

```sh
python gsc_study.py evaluate product-title-01 eval.json --dir /path/to/private/studies --save
```

The report always delegates cohort screening and absolute click difference-in-differences to `gsc_ops.cohort(data)` (included verbatim under `cohort`).

- When `primary_metric` is `"absolute"`, `effect_per_pair` and `bootstrap95` come directly from `cohort` (`(c - b) - (z - y)` clicks per pair).
- When `primary_metric` is `"relative"`, `effect_per_pair` and `bootstrap95` report the paired relative change difference `((c - b) / b) - ((z - y) / y)` using the same seeded 2,000-resample percentile bootstrap (`seed=42`, percentiles `49`/`1949`).

## 4. Built-in checks and safeguards

- **Placebo preperiods**: Always checks `pre1 -> pre2` using the study's primary metric. Supply optional `placebo_periods` (`[{"label": "t-1", "pages": {...}}]`) for earlier historical preperiods. A placebo 95% interval excluding zero adds `placebo_failed` and sets `status` to `"inconclusive"`.
- **Manual confounded controls**: Pass optional `"confounded_controls": ["https://example.org/c/3"]` (and optional `"confounded_note"`) in `eval.json` without editing the frozen study. Affected pairs are excluded from the primary clean evaluation, compared side-by-side against all pairs under `sensitivity.confounded_comparison`, and flagged with `confounded_controls_excluded`. If exclusion flips the status, `sensitivity_unstable` sets `status` to `"inconclusive"`.
- **Sensitivity analysis**: Reports median paired effect, 10% trimmed mean (`n >= 10`), sign counts, leave-one-out min/max and most influential pair, and cross-metric direction agreement (absolute vs relative). A leave-one-out sign flip sets `sensitivity_unstable` and forces `"inconclusive"`.
- **Power check at evaluation**: Uses observed paired SD (when `n >= 2`) to compute MDE, required pairs (if `power_plan.target_mde` was frozen), achieved power, and warns `underpowered` when `n < 10` or `n < required_pairs`.
- **Rollback tracking**: Record a revert as its own fresh immutable study with `rollback`:

  ```sh
  python gsc_study.py rollback product-title-01 rollback.json --dir /path/to/private/studies --registered-on 2026-01-08
  ```

  `rollback.json` uses the same registration schema with a new `id`, `commit`, and `deployed_on >=` the original study's `deployed_on` (matching `site_url`, `locale`, `device`, `template`, and `search_type`). When evaluating the original study, any rollback registered in the store (or supplied via `"rollback_on"`) during `[deployed_on, post_end]` adds `rolled_back` and forces `"inconclusive"`; later rollbacks add warning `post_window_rollback`.

## Limitations

- Every report sets `"causal_claim": false` and `"evidence_level": "observational_only"`.
- Passing placebo, sensitivity, and `gsc_ops.cohort` checks reduces obvious noise and drift, but cannot rule out shared shocks, seasonality, algorithm updates, selection bias, or correlated pages sharing templates or internal links.
- Do not change `primary_metric`, URL pairs, or horizon after viewing outcomes.
- Never pool overlapping follow-ups as independent studies.
- Do not include credentials, tokens, or personal data in `note`, `confounded_note`, or private exports.

Run `serpweft-study --help` after installation. If relative and absolute effects disagree on direction or interval classification, `scale_sensitive` keeps the final assessment inconclusive. The study uses relative fractions (0.10 = ten percentage points).
