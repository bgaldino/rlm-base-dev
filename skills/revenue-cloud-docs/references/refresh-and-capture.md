# Refreshing a corpus: capture guard, release steps, site guides

Read this before you capture or refresh a Help area or a developer guide, when a run refuses a page, or when you need to
know why a page still carries its atlas text. It holds the tool background, the retention sweep, the capture guard, the
release steps, the state of the 264 site guides and the cross-release diff. Install steps, modes and options are in the
[snapshot tool README](../../../scripts/doc_snapshot/README.md).

## Why the snapshot exists

The Salesforce Help portal renders in the browser, so `WebFetch`, `curl`, and simple scrapers get back an empty page shell. The PDF compendiums Salesforce publishes each release are huge, hard to grep, and can't be meaningfully diffed. The snapshot replaces them with one markdown file per Help article. Each file's YAML frontmatter carries the article ID, title, release, source URL, area, and fetch date. The files are small, easy to grep, diffable across releases, and precise enough for agents to cite one article at a time.

The snapshot tool (`scripts/doc_snapshot/`) drives a real Chromium through Playwright to render the portal and read each article's text. Each Help area or developer guide it captures is a preset in `scripts/doc_snapshot/presets.yaml`.

## Which releases are captured and kept

**Which releases and areas are captured.** Run `PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot list` to see every preset, and open the corpus's `index.md` for what has actually been captured. On the active release, a Help preset with a floor (`min N` in `list`) has been verified and captured; one without a floor hasn't been verified yet, so don't treat its text as current-release content. Pre-GA, Salesforce publishes Help one area at a time, and an area can keep serving the previous release's text after the new release's pages appear.

**Retention.** The repo keeps the current and previous release's corpora in-tree (today 264 and 262). Older corpora are removed. Help and dev-guide snapshots can be recaptured with `PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot` where a preset exists. Hand-curated files (feature indexes, pre-tool release notes) stay in git history. When a new release is captured, remove the oldest corpus in the same change and repair its referrers (`rg -n --hidden -g '!.git' 'salesforce/<release>'`, which also catches relative links).

**To refresh or extend a corpus**, use the standalone snapshot tool, `PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot`. It needs no org and no CumulusCI. Install steps, modes, options, how to read a discovery result, and the add-an-area and add-a-release recipes are in [`scripts/doc_snapshot/README.md`](../../../scripts/doc_snapshot/README.md). The `revenue-cloud-docs` skill covers only what matters for grounding.

## Capture guard

**Capture guard.** A refresh refuses a capture that is the portal's not-found page or a truncated stub of the prior capture (under 50% of its characters and 60% of its words), keeps the prior file, records the page as `error` with a `refused:` reason, and lists it at the end of the run (a multi-preset summary shows the count on that preset's FAILED row). A failed fetch also keeps the prior file. Thresholds, evidence and the per-page `--accept-shrinkage ID[,ID...]` override are in the tool README, **Capture guard**. Treat a refused page as a lead, not a failure to silence: read the live page before overriding, because a real upstream cut and a bad source look the same to the tool.

## Refresh workflow

When Salesforce publishes a new release (for example 266), the snapshot tool's README has the full recipe, under **Add a release**. In outline:

1. `bootstrap --from <current> --to <new> --release-name "<name>"` copies the presets into a new release block; then `help --release <new> --area all --mode discover` discovers every Help area.
2. Read each area's `Discovered N unique articles` line (see **Reading the result** in the README). Before capturing an area, compare a few of its articles with the previous release's corpus. If no article IDs are new and the shared articles' text is unchanged, the area is probably still serving the previous release, so wait.
3. Capture the areas that are ready, and set an `expect_min_articles` floor on each one you verify. Set `doc_version` on atlas dev-guide presets (or `api_version` on site ones, see **Developer guides on the new sites** below) once the new guide is published.
4. Run `check --release <new>` and resolve any hits (see [`known-limitations.md`](known-limitations.md)). Resolve every page the run listed as refused (not-found: the id moved, so find its new id by title; stub: confirm at the live source, then `--accept-shrinkage <id>` or keep the prior capture) and every errored page reported as no longer in the TOC (retire it or mark it moved).
5. Commit the corpus and the `presets.yaml` change together. `.gitattributes` marks the corpus trees `linguist-generated`, so GitHub collapses them in PR diffs.
6. **Developer guides on the new sites.** The revenue, industries and CLM (Contracts) guides moved off atlas to server-rendered sites (`source: site`; README **Site guides**). The 264 revenue corpus (`rlm`, `docs/salesforce/264/dev-guide/`) was switched in place on 2026-11-25: 1,408 pages captured under their site slugs, with `legacy_id_map` (old atlas id to slug) and `unmapped_legacy_ids` in its manifest and the 1,407 replaced atlas files removed. The 264 industries corpus (`industries`, `docs/salesforce/264/dev-guide-industries/`) was switched the same day, sectioned: 560 pages captured, 545 replaced atlas files removed, a coverage guard (`--accept-uncovered`) naming the 19 atlas-only pages that stay (the Metadata API types are not on the site, so ground those on the atlas text under their `.htm` ids). Five pages stayed on atlas because the site shows only a stub (`connect_resources_data_mapper_execution`, `connect_resources_decision_table_definition_details_patch`/`_post`, `connect_resources_integration_procedure`, `discovery_framework_standard_objects`). The site serves only the current release and has no version selector. A capture refuses unless the guide's `<guide>-pdf-archive.html` page lists the preset's release (and API version) as its newest row, the release number taken from the PDF link (`resources.docs.salesforce.com/264/...`); only when that page is unreadable does it fall back to the example URLs, where it refuses when any `/services/data/vNN.0` it sees is newer than the preset's `api_version` (older ones are "available since" notes: they pass only when the preset's version is also present, else the `probe_page` is fetched once, and with none, or a probe that does not show it, the capture refuses; this applies to every run that saves a manifest, discover-only included), or when none shows the preset's version. The 264 CLM corpus (`contracts`, `docs/salesforce/264/dev-guide-contracts/`, site `docs/revenue/clm-developer/guide/`) was switched in place on 2026-11-29: 199 pages captured, all 198 atlas ids mapped by rename, none unmapped, the 198 replaced atlas files removed. Capture a release's guides **before** the next GA moves the site; after it, older text exists only as PDFs on the guide's `*-pdf-archive.html` page. Set `api_version` on the new release's site presets (bootstrap drops it), read the manifest's `unmapped_legacy_ids` (old atlas ids with no new slug, never guessed) and `legacy_id_map` when re-pointing citations, and delete the replaced atlas articles in the same change. **Held atlas pages (264 revenue guide, checked 2026-11-25):** two pages stayed on their atlas capture because the live site dropped content the atlas text has, and the shrinkage guard refused the replacement: `billing_apex_interface_TaxEngineAdapter_Example.htm` (the site omits the `StandardTaxAdapter` code listing) and `connect_requests_invoice_ingestion_input.htm` (the site omits the JSON examples). Their atlas files are the only copy, are not in `superseded_files`, and stay until the site restores the content (then rerun with `--mode refresh`). The 56 `unmapped_legacy_ids` (32 Apex class/enum/interface pages, 23 `sforce_api_objects_*` pages and `connect_resources_rating_waterfall_post.htm`, which had no atlas file) are retired or moved on the site (their redirect targets return 404); the 55 that have an atlas file keep it, as the only copy.

To compare releases once both are captured, run `diff -u` on the same article ID in each (see **Cross-release diff** below).

## Refresh a developer guide

To refresh the whole guide or a single section, for example after a doc update. These commands write into the copy of the repository that holds the tool, so run them in a clone: the next update of a plugin install replaces what they wrote.

```bash
PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot dev-guide --release {release} --guide rlm
PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot dev-guide --release {release} --guide rlm --section "Constraint Modeling Language"
```

## Cross-release diff

When a release ships, snapshot the matching area, then:

```bash
OLD=262; NEW=264   # the prior and the newly captured release
diff -u "<skill_dir>/../../docs/salesforce/$OLD/help/articles/ind.billing.htm.md" \
        "<skill_dir>/../../docs/salesforce/$NEW/help/articles/ind.billing.htm.md"
```

This surfaces every wording change, rename, or new content. Particularly useful for catching product renames (Revenue Cloud → Agentforce Revenue Management was visible in nearly every 260→262 article diff).

## Commands

To capture an area when a release ships: `PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot help --release {release} --area {area}`. The command writes into the copy of the repository that holds the tool, so run it in a clone: the next update of a plugin install replaces what it wrote.

After a capture, `PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot check --release <release>` and the snapshot tests pass; install
`scripts/doc_snapshot/requirements.txt` first:

```bash
python "<skill_dir>/../../tests/doc_snapshot/test_snapshot_guard.py"
python "<skill_dir>/../../tests/doc_snapshot/test_snapshot_help.py"
python "<skill_dir>/../../tests/doc_snapshot/test_snapshot_site_guide.py"
```
