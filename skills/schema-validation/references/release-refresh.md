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

# 3. Diff against the PREVIOUS release's committed snapshot (not a live old org).
#    --report overwrites its file. The committed 262-vs-264-diff.md carries hand-written
#    caveats the script cannot derive (the tax one below is among them), so this writes to
#    /tmp: compare it with the committed report, and move only generated changes across.
#    The .json holds no hand edits, so copy it over the committed one.
#    For a pair with no committed report, write
#    scripts/erd/schema_diff/<old>-vs-<new>-diff.md and .json, then add your caveats by hand.
python scripts/erd/schema_diff/diff_schemas.py \
  --baseline scripts/erd/schema_diff/262-schema.json \
  --target scripts/erd/schema_diff/264-schema.json \
  --report /tmp/262-vs-264-diff.md \
  --json /tmp/262-vs-264-diff.json \
  --impact

# 4. Before a script writes the ERD, set `release`, `releaseLabel`, `apiVersion` and `lastRefreshedOn` in the
#    `metadata` of docs/erds/erd-data.json to this refresh. The first write then brings the stamp of every
#    shard in docs/erds/data/ to them, changed or not: a stamp names the release a shard was last verified against.

# 4a. Additions: patch what the org has and the ERD lacks. The committed
#     docs/erds/validation-report.md opens with a hand-written block ("What this reflects"),
#     so write to /tmp here and in step 7. To commit a new report, copy it over and
#     write that block again for the new run.
python scripts/erd/validate_erd_against_org.py --org <merged-org-alias> --patch \
  --report /tmp/264-erd-validation.md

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
#     python tests/erd/test_erd_field_gate.py

# 4b. Removals: --patch will NOT do these. The diff's `removed` list holds CANDIDATES:
#     a field whose feature the target build has off is in it beside the retired ones.
#     Test each one first ("Tell a retired field from one the capture lacks", below)
#     and keep any you cannot settle. Then delete only the confirmed retirements AND
#     their `relationships` rows, and recompute `stats`.
#     Back up first — `docs/erds/erd-data.json.bak*` is gitignored.
#     262 -> 264: of 14 candidates, 8 are retired (deleted already) and 6 tax fields stay.

# 5. Orphans across both orgs — expect the previous release's documented
#    feature-gated/cross-cloud set to still be listed. The fields deleted in 4b
#    are no longer in the ERD, so they do not appear; the ones 4b kept do.
#    Delete a confirmed entry by hand, as in 4b. `--aggressive --apply` has no field
#    selector: it removes EVERY orphan listed, the kept ones included, so use it only
#    when every listed field is confirmed.
#
#    Unlike step 2, this wants COMPLEMENTARY shapes. Orphans are unioned across orgs
#    (`present_in_any`), so the step-1 same-shape pair cannot disagree about a field
#    gated out of that shape — it produces a list, not a corroborated one. Either add
#    a differently shaped org of the same release, or treat the output strictly as
#    candidates and confirm each by step 4b's test or the platform's schema definitions. The 264 pass
#    did the latter: both orgs were Enterprise, so it removed only 8 fields the
#    diff listed (since confirmed as retired) and kept all 58 remaining candidates.
python scripts/erd/cleanup_orphan_erd_fields.py \
  --orgs <merged-org-alias>,<fresh-org-alias> \
  --dry-run --report docs/erds/orphan-candidates.md

# 6. Write the rest of the `metadata` block (baseline*, source, note; the other keys
#    are set since step 4). Put the fields step 4b kept in the new `note`, with any
#    earlier caveat that still applies. Then write the hand edits of 4b and 6 to the
#    per-domain shards, bring the copy of the data in the revenue-cloud-data-model skill up to date, and
#    regenerate the HTML
python scripts/erd/erd_shards.py split
python scripts/erd/erd_shards.py check   # names a shard whose stamp has another release or API version
python scripts/ai/sync_skill_copies.py
python scripts/erd/build_erds.py

# 7. Re-run step 4a WITHOUT --patch, to a second /tmp report. Done means: gaps 0, missing fields 0,
#    missing relationships 0, and orphans reduced by exactly the fields you deleted
#    (those step 4b kept stay listed).
```

## Tell a retired field from one the capture lacks

A `removed` entry says only that the old capture described the field and the new one did not. That is absence from
one org, which `SKILL.md` DO NOT 1 says is never proof. A field the release retired and a field whose feature was off
in the target build look the same: the JSON (`scripts/erd/schema_diff/262-vs-264-diff.json`) marks neither, and the
report's field rows print **ACTION REQUIRED** on both. Before you delete anything, settle each entry:

1. **Ask what gates it.** Read the field's `description` in `erd-data.json`, the caveats in the committed report and
   `metadata.note`. Read the list as a whole too: fields of one feature missing from several objects usually have one
   cause, either a setting that was off or one design change, so find out which. A description may not name the gate
   (`QuoteLineItem.TotalTaxAmount` says only "Total Tax Amount"), so judge it with its siblings.
2. **Keep it** when any org of the target release describes it. Keep it too when its feature or setting was off in the
   target build, or you cannot tell, unless item 3 has evidence for deleting it. Keeping is the default: a field kept
   wrongly is one more listed orphan, while a field deleted wrongly loses its description, and `--patch` adds it back
   only from an org that has the feature on.
3. **Delete it** only when no org of the release describes it and there is positive evidence, which is one of these:
   - The platform's schema definitions for the release do not declare it.
   - The release notes or the developer guide say that field **is removed** in this release or an earlier one.
   - The release notes say only that it is deprecated or will be removed, the developer guide's page for the object
     listed it in the previous release, **and** it no longer does. Deprecated alone is not enough: the 264 guide marks
     `ProductUsageGrant.DrawdownOrder` as deprecated, and the capture describes it.

   With none of these, keep it. Two things a describe shows are not evidence:
   - An object being described does not prove that a field's own setting is on. The tax-off capture describes
     `TaxEngine`, whose `ShouldCaptureTaxesAtHeader` stays.
   - A similar field is not a replacement until a source says so. The capture describes `Quote.Tax` and lacks
     `Quote.TotalTaxAmount`, which stays.
4. **Record what you kept** as a caveat in the report now, and in `metadata.note` when step 6 rewrites it, so that the
   next reader of the list does not delete it.

By itself, whether the developer guide lists a field does not settle it: the 264 guide's `RatingFrequencyPolicy` page still lists
the retired `ProductId` (marked as deprecated), and its `QuoteLineItem` pages list none of the three tax fields
that stay.

The 262 → 264 list by this test:

| `removed` in the diff | Verdict | Why |
|---|---|---|
| `ProductUsageGrant.OverageChargeable`; `RatingFrequencyPolicy.ProductId`, `.UsageResourceId`; `TransactionUsageEntitlement.ChargeForOverage`, `.DrawdownOrder`, `.RatingFrequencyPolicyId`, `.UsageAggregationPolicyId`; `UsageResource.UsageResourceBillingPolicyId` | **Retired (8), already deleted** | The 264 release note [*New and Changed Objects in Usage Management*](../../../docs/salesforce/264/release-notes/articles/release-notes.rn_um_new_and_changes_objects.htm.md) names all eight, and the 264 capture describes none of them. It says four are removed in API 67.0 and later. It says the four on `TransactionUsageEntitlement` are deprecated and will be removed, and the guide's page for that object lists them in 262 and not in 264. [`release-history.md`](../../revenue-cloud-data-model/references/release-history.md#262--264-delta) says where each binding lives now |
| `Quote.TotalTaxAmount`, `.TotalPriceWithTax`; `QuoteLineItem.TotalTaxAmount`, `.TotalPriceWithTax`, `.TaxTreatmentId`; `TaxEngine.ShouldCaptureTaxesAtHeader` | **Keep (6)** | The target is a tax-off build. The `Quote` descriptions name the setting (*Add Estimated Tax to Quotes and Orders*), the committed report's tax caveat covers all six, and no 264 release note or guide page names any of them as removed or deprecated |

So nothing on that list is left to delete. The same caveat keeps `QuoteItemTaxItem`, which the diff lists under
`objects_discovered_removed`, as a `refersTo` target.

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

**Then run `python tests/erd/test_erd_doc_counts.py`, which now gates part of that sweep.**
It pins the headline triple *and* the per-domain counts — the Domain Overview table in
`revenue-cloud-data-model/SKILL.md` and every `references/domains/*.md` headline — to
`erd-data.json`, plus `erd-data.json` against its own `stats` block so a stale
generator cannot certify the docs. The per-domain layer is what the manual sweep never
reached: at 264 the headline triple was correct in all seven places while 15 per-domain
counts under it were wrong — and not merely stale, since those counts are byte-identical at
`release/262`, so the refresh did not move them. Grepping the outgoing numbers could not
have caught that. Full account:
[`doc-consistency/references/erd-count-drift.md`](../../doc-consistency/references/erd-count-drift.md).

All four docs above are covered (of `schema-validation`, `SKILL.md` only), `scripts/ai/README.md` included — its
citation is the combined viewer total (the base plus the Contracts CLM extension), so it is checked against both
datasets. A citation may wrap mid-phrase, so the check matches over a sliding window rather than per line, and
**each site must still state a triple**: asking only whether *any* site matched let that file carry wrong
numbers behind a reworded phrase and still pass. The Statistics bullet block in
`docs/erds/README.md` is covered too, in a separate layer, because bullets do not match
the triple pattern, and so is the combined reference-field total in `scripts/ai/README.md`.
What it does **not** cover is the other figures those files carry: the org-describe pair
(256 objects / 3,958 fields in the committed snapshot) and the orphan and gap baselines.
Those still need the grep.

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
