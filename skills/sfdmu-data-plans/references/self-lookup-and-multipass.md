# Self-Lookup Edge Case and Multi-Pass Architecture

Moved from `SKILL.md`; text unchanged except links and todo references. Generic self-referencing lookups and the multi-pass layering pattern.

## Self-Lookup Edge Case (Generic)

For self-referential lookups (`Object.LookupToSameObject__c`), updates may be skipped when
the plan uses only traversal columns (`LookupToSameObject__r.Name`) in an `Update` pass.
SFDMU can reduce runtime source columns and treat rows as unchanged.

### Proven Working Pattern

For the update pass, include BOTH:
- the lookup ID field(s) (`LookupToSameObject__c`)
- the traversal reference field(s) (`LookupToSameObject__r.<ExternalIdField>`)

This combination helps SFDMU compute deltas and apply updates reliably for
self-referential lookups.

Example (Account self-lookups):
- `RLM_Primary_Distributor__c` + `RLM_Primary_Distributor__r.Name`
- `RLM_Primary_Reseller__c` + `RLM_Primary_Reseller__r.Name`

### Diagnostics

If lookup updates are unexpectedly skipped:
1. Check `source/*_source.csv` after a run. If expected lookup columns are missing there,
   SFDMU dropped them before processing.
2. Run with `simulation: true` to inspect pass-level behavior safely.
3. Compare SOURCE/TARGET query lines in task logs to confirm the effective field list.

### Related SFDMU Docs

- Basic examples (self-reference / circular references): https://help.sfdmu.com/examples/basic-examples
- Fields Mapping: https://help.sfdmu.com/full-documentation/advanced-features/fields-mapping
  - Important: field mapping applies only to direct fields and does not extend to
    reference-traversal query fields.

---

## Multi-Pass Architecture

Prefer one shape: top-level `objects` for a single pass, or `objectSets` for multiple
passes. If both arrays are nonempty, SFDMU prepends top-level `objects` as a new
first pass—it does not discard them in favor of `objectSets`. This changes pass
numbering and override-file selection. Do not declare the same target object twice
within one effective pass, including case variants; one intentional declaration
must express that pass's operation and fields. Across-pass repetition is valid as a declaration, but
not as a data source: without top-level `useSeparatedCSVFiles: true`, every pass reads the plan-root
CSV of that name (see [*Where a plan's CSVs live*](csv-locations-and-remedies.md#where-a-plans-csvs-live)).

Some plans use multiple objectSets (passes) to handle circular dependencies or activation ordering:
- **Pass 1**: Insert records in Draft/Inactive status
- **Pass 2**: Update records to Active status (after dependencies exist)
- **Pass 3**: Set cross-references that require both ends to exist

Example: `qb-billing` uses 4 passes: draft insert → activate treatment items → set `BillingTreatment.BillingPolicyId` → set `BillingPolicy.DefaultBillingTreatmentId`.

**Declare the parent in the pass that sets the lookup, without a status filter.** SFDMU finds a parent only among the records that pass
reads. When the parent is declared with `WHERE Status = 'Draft'`, one that is already Active is not found, SFDMU sends the lookup empty, which
also clears a value the record already had, and the load still succeeds (264, 2026-12-26). Add a `Readonly` declaration of the parent, and if the same pass also updates that parent,
move the update to a pass of its own.

**Splitting one object's rows across passes.** When some rows of an object need others loaded first
(a FreeTrial ramp segment after its Yearly one; a custom price book's entry after its Standard one),
declare the object in both passes over the same root CSV, each with a `sourceRecordsFilter` that picks
its rows. SFDMU 5.8.0 applies the filter to CSV rows with alasql (`SELECT * FROM ? WHERE <filter>`), so
quote a dotted or `$$` column in brackets: `[Pricebook2.$$Name$IsStandard] LIKE '%;true'`. A `WHERE` in
the query scopes only the target org, so add one when the passes must not match each other's rows
(q3-pricing's `Pricebook2.IsStandard`). On an extract the source is the org and SFDMU would merge the
filter into the SOQL, so `ExtractSFDMUData` drops every `sourceRecordsFilter` and extracts a split
object once, from its first live pass, with a `WHERE` that ORs each pass's `WHERE` (any pass without
one makes it unscoped): the extract covers exactly the rows the passes load together
(`scripts/sfdmu_id_lookups.py`, `strip_source_records_filters`). It refuses a split object whose
query has a subquery or a string literal in its `WHERE`. A later pass that re-declares parent objects with fewer fields also overwrites pass 1's extracted files, so extract such a plan with `object_sets: "[0]"` (q3-pcm). Examples: q3-pcm ProductRampSegment, q3-pricing PricebookEntry (todo 319).

