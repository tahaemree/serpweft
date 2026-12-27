# Tracking a release with a coding agent

Use a separate, private absolute `GSC_EXPERIMENTS_DIR` for each project. Set the same directory and `GSC_ALLOWED_SITES` in the terminal and the MCP host. A snapshot also needs the normal read-only Google login. Restart the host after changing its environment.

## Before publication

Ask the agent to run `preview_seo_change` for the exact URL. A shared template needs checks on sibling pages and locale variants. Inspect the rendered output and the source diff. Keep a baseline and a rollback commit. Use two complete static builds for link checks.

```sh
serpweft-verify --before old --after new --base https://example.org/ --graph candidate.json --sitemap new/sitemap.xml
```

The graph path must be new. Exit 1 calls for review, exit 2 indicates an input problem. Use the actual file path for your public page and substitute the verified values below.

## After publication

```sh
serpweft record --site sc-domain:example.org --page https://example.org/ --id home-01 --deployed-on 2026-01-05 --kind title --issue ctr --commit a1b2c3d --actor editor --note "Homepage title" --html new/index.html
```

Commit, actor, note and HTML are optional. Use a lowercase commit hash (7 to 64 hex characters). The file must be local UTF-8 and no larger than 500,000 bytes. A single title and description become lengths and SHA-256 digests. No markup is saved. Records are limited to 8 KiB and never overwritten.

Call `track_seo_experiment` with site_url, experiment_id and days. Check data completeness and overlapping changes. Once the period settles, save the corresponding result locally.

```sh
serpweft snapshot --site sc-domain:example.org --id home-01 --days 7
```

Repeat with 14 and 28 as those windows settle. These are explicit commands, not scheduled jobs. `saved_milestones` distinguishes unmeasured, invalid, up, down and flat results. A pending result is never recorded as zero. Read `seo_history` before repeating a change.

## Türkçe

Her proje için ayrı ve özel bir `GSC_EXPERIMENTS_DIR` kullanın. Terminalde ve MCP istemcisinde aynı mutlak yolu ve izinli mülkleri belirtin. Üstteki örnek alan adını, tarihi ve commit’i gerçek yayın bilgileriyle değiştirin. Açıklamaya müşteri verisi veya parola yazmayın. Ölçümler kesinleştiğinde `snapshot` komutunu 7, 14 ve 28 gün için ayrı ayrı çalıştırın. Bu işlem kendiliğinden zamanlanmaz.

## Revision evidence

See the [v5 workflow](WORKFLOW.md) for trusted review digests, rollback IDs and repeated milestone collection.
