# schema_diff snapshots

`{260,262,264}-schema.json` are describe snapshots, one per release. The 260 and 262 files are kept as
captured; the 264 file is a fresh single-build capture from 2026-11-29, taken on a tax-off build (tax
fields and `QuoteItemTaxItem` are absent, so a tax-on later capture will report them as added).

**Key-casing edit to the 260 and 262 files (not a re-capture).** Three object keys were renamed to the
describe's canonical casing: `PriceBook2` to `Pricebook2`, `PriceBookEntry` to `PricebookEntry`, `PricingAPIExecution`
to `PricingApiExecution` (object describe is case-insensitive, so the wrong casing went unnoticed).
Verified against the pre-edit files at the base branch: the only differences in each of those
files are those three keys, with every value identical. Re-check with
`git diff --word-diff` or by loading both versions and comparing key sets and values.
