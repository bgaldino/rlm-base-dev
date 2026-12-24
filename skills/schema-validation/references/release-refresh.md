# Refresh the ERD after a release upgrade

Read this before you run Workflow A of [`schema-validation`](../SKILL.md), or when a figure in the ERD docs disagrees
with `erd-data.json`. It holds every command of the refresh in order, with the 262 → 264 run as the worked example, and
the sweep of the counts the docs restate. How `--patch` decides a field, and why a
snapshot is captured from an org with no custom objects, is in [`reconcile-behaviour.md`](reconcile-behaviour.md).

## The commands, in order

Worked example: the 262 → 264 refresh as run on 2026-08-15, with placeholder org aliases
(substitute your own; the committed snapshot is now a later single-build capture). The SF CLI
aliases `<merged-org-alias>` and `<fresh-org-alias>` are `rlm-base__<merged-cci-alias>` and
`rlm-base__<fresh-cci-alias>`, where each CCI alias is the `org_alias` the build harness
records for the build below, in `.harness/runs/<run_id>/scenarios/<scenario_id>/checkpoint.json`
(for the first build, `.harness/runs/erd-merged/scenarios/ent-default/checkpoint.json`).
`diff_schemas.py` needs **Python 3.10+** (it uses `X | None` annotations), so run these with
the interpreter CumulusCI is installed under, not a 3.9 system Python.

```bash
# 1. Build TWO scratch orgs of the SAME shape on the target release.
#    Same shape is what step 2 needs: it is an equality check on the extraction, and
#    it is only meaningful if both orgs expose the same feature set.
#    Step 5 (orphan classification) wants the opposite — see the note there. The two
#    checks have genuinely different requirements; a same-shape pair satisfies one.
#    Build through the harness (AGENTS.md DO NOT 10): one scenario twice, each with its
#    own --run-id, so the two orgs get distinct aliases.
python scripts/build_harness/harness.py run --scenario ent-default --run-id erd-merged --keep-orgs
python scripts/build_harness/harness.py run --scenario ent-default --run-id erd-fresh --keep-orgs

# 2. Extract from both, then confirm they agree field-for-field before trusting either.
#    Pass no object flag: the default reads the list from erd-data.json. Do NOT pass
#    --all-objects — it fails with EXCEEDED_ID_LIMIT (EntityDefinition has no queryMore).
#    Only ONE snapshot is committed per release; the second stays in /tmp by design.
python scripts/erd/schema_diff/extract_schema.py --org <merged-org-alias> \
  --output scripts/erd/schema_diff/264-schema.json
python scripts/erd/schema_diff/extract_schema.py --org <fresh-org-alias> \
  --output /tmp/264-crossval.json
# any object/field difference between the two is org noise, not schema — resolve it first
# 264 result (2026-08-15): 254 objects / 3,913 fields each, 0 differences; the committed
# snapshot is a later single-build capture (2026-11-29): 256 objects / 3,958 fields

# 3. Diff against the PREVIOUS release's committed snapshot (not a live old org)
python scripts/erd/schema_diff/diff_schemas.py \
  --baseline scripts/erd/schema_diff/262-schema.json \
  --target scripts/erd/schema_diff/264-schema.json \
  --report scripts/erd/schema_diff/262-vs-264-diff.md \
  --json scripts/erd/schema_diff/262-vs-264-diff.json \
  --impact

# 4a. Additions: patch what the org has and the ERD lacks
python scripts/erd/validate_erd_against_org.py --org <merged-org-alias> --patch \
  --report docs/erds/validation-report.md

# 4a'. New objects: the ERD only ever gains objects through this, never by hand.
#     Find candidates offline: `diff_schemas.py` lists `objects_discovered_added` (names
#     other objects point at via `referenceTo` in the target snapshot and not in the
#     baseline; a lower bound). Confirm the object in the live org, then:
python scripts/erd/validate_erd_against_org.py --org <sf username> \
  --add-objects QuoteLineItemRecipient,OrderItemRecipient \
  --add-domain "Transaction Management (Core Object)"
#     It describes the objects, writes entries and edges in the ERD's shape and keys
#     them by the platform's own spelling. Run the --patch pass over them afterwards
#     (a compound address field is picked up that way), then build_erds.py and the
#     count test. Scope is the owner's call: an object that belongs to an adjacent
#     cloud is recorded in the diff report, not added.

# 4a''. Offline repair/gate with no org (reconciles existing fields from the snapshot):
#     python scripts/erd/validate_erd_against_org.py --snapshot scripts/erd/schema_diff/264-schema.json --patch \
#       --uncovered-file scripts/erd/schema_diff/264-uncovered-objects.txt
#     python tests/test_erd_field_gate.py

# 4b. Removals: --patch will NOT do these. Take the diff's `removed` list, delete
#     those fields AND their `relationships` rows, and recompute `stats`.
#     Back up first — `docs/erds/erd-data.json.bak*` is gitignored.

# 5. Orphans across both orgs — expect the previous release's documented
#    feature-gated/cross-cloud set to still be listed. Only entries that appear in
#    the diff's `removed` list are this release's doing.
#
#    Unlike step 2, this wants COMPLEMENTARY shapes. Orphans are unioned across orgs
#    (`present_in_any`), so the step-1 same-shape pair cannot disagree about a field
#    gated out of that shape — it produces a list, not a corroborated one. Either add
#    a differently shaped org of the same release, or treat the output strictly as
#    candidates and confirm each against the release diff / the platform's schema definitions. The 264 pass
#    did the latter: both orgs were Enterprise, so it removed only the 8 fields the
#    release diff independently showed gone and kept all 58 remaining candidates.
python scripts/erd/cleanup_orphan_erd_fields.py \
  --orgs <merged-org-alias>,<fresh-org-alias> \
  --dry-run --report docs/erds/orphan-candidates.md

# 6. Rewrite the whole `metadata` block (release, apiVersion, baseline*, source,
#    lastRefreshedOn, note), then regenerate the HTML
python scripts/erd/build_erds.py

# 7. Re-run step 4a WITHOUT --patch. Done means: gaps 0, missing fields 0,
#    missing relationships 0, and orphans reduced by exactly the release's removals.
```

## Sweep the counts the docs restate

Then sweep the figures out of the **four** docs that restate them —
`docs/erds/README.md`, `skills/revenue-cloud-data-model/SKILL.md`,
`scripts/ai/README.md`, and
`skills/schema-validation/SKILL.md` (both skills' `references/` too, but not dated history:
`verification-history.md`, and the dated passes in the data model's
`release-history.md`, whose lines about the committed snapshot do
change). All four carry object and field counts with no
generator behind them, so they go stale silently. The 262→264 refresh swept the first
two and `skills/schema-validation/SKILL.md` and **missed `scripts/ai/README.md`**, leaving `query_erd.py stats`
printing 264 figures while its own README described 262 — so sweep by grepping the
outgoing numbers, not by walking a list from memory.

**Then run `python tests/test_erd_doc_counts.py`, which now gates part of that sweep.**
It pins the headline triple *and* the per-domain counts — the Domain Overview table in
`revenue-cloud-data-model/SKILL.md` and every `references/domains/*.md` headline — to
`erd-data.json`, plus `erd-data.json` against its own `stats` block so a stale
generator cannot certify the docs. The per-domain layer is what the manual sweep never
reached: at 264 the headline triple was correct in all seven places while 15 per-domain
counts under it were wrong — and not merely stale, since those counts are byte-identical at
`release/262`, so the refresh did not move them. Grepping the outgoing numbers could not
have caught that. Full account:
[`doc-consistency/references/erd-count-drift.md`](../../doc-consistency/references/erd-count-drift.md).

All four docs above are covered (of `schema-validation`, `SKILL.md` only), `scripts/ai/README.md` included — its citation wraps
mid-phrase (`263` / `objects, 4,292 platform fields, 1,050 verified relationship edges`),
so the check matches over a sliding window rather than per line, and **each site must
still state a triple**: asking only whether *any* site matched let that file carry wrong
numbers behind a reworded phrase and still pass. The Statistics bullet block in
`docs/erds/README.md` is covered too, in a separate layer, because bullets do not match
the triple pattern. What it does **not** cover is the other figures those files carry:
the org-describe pair (256 objects / 3,958 fields in the committed snapshot), the 1,148
reference-field total, and the orphan and gap baselines. Those still need the grep.

⚠ **A domain's object count and a diagram's entity count are different numbers.** The
mermaid inventories in `docs/erds/README.md` and `docs/erds/erd-quickstart.md` quote
entities *drawn* in a `.mermaid` file, which may fall short of its domain, match it
exactly, or exceed it where a diagram pulls in a node the data tags elsewhere. No fixed
ratio holds, so the inventories are gated against those files, not `erd-data.json`.
Conflating the two is what let both inventories keep the stale **domain** counts through
the very sweep that fixed those numbers elsewhere, in files that sweep already had open.

The count definition it enforces: a domain's objects are all objects carrying that
domain **including** the `(Core Object)` variants (the only reading that sums to the
headline), with `Advanced Approvals` folded into `Approvals` as `get_short_domain` does.
That definition is also why the tally is 15 and not the 13 first published: reading
Usage Mgmt's 22 as correct requires excluding the core variants, which contradicts it.

It reads only `erd-data.json` and the docs, so it is order-independent with respect to
re-validation — anywhere after `build_erds.py` is fine. `docs/erds/README.md` therefore
lists it at its step 5, one before re-validate, rather than last as here.
