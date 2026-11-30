# Promotions — Post-Spin Runbook (Apply and Revert)

How to set up one promotion on an existing org, prove it, and undo it. This is a manual step run once
per org after the spin. It is not part of `prepare_rlm_org`, any other flow, a feature flag, a dataset
or a build-harness step, and must not become one. [Repo: cumulusci.yml]
Calls and shapes: [create-apply-verify.md](create-apply-verify.md).
Rules: [matching-and-tie-rules.md](matching-and-tie-rules.md).

## Why setup stays out of builds

Policy: promotion setup stays out of every build. [Repo: cumulusci.yml] The first reason is measured: on a
fresh build the promotions rule library and the refresh action are absent (see Org prerequisites), so a
build step would have nothing to run against. [Measured: 2026-11-30, 264, partial fresh scratch build]

A second, weaker reason concerns template-based orgs. Populated rule libraries and `Promotion` rows are not
known to survive a spin or clone, so treat them as post-spin data:

| Item | Survives a spin or clone | Evidence |
|------|--------------------------|----------|
| Populated promotions rule library | Not known to (treat as post-spin data) | Below |
| `Promotion` rows and their compiled rules | Not known to (treat as post-spin data) | Below |
| `QuoteRecommendationSummary` and line recommendation rows | Not known to (results of a refresh) | [inferred] |
| The objects themselves (schema) | Depends on the org's licences and settings | Org prerequisites |

On a demo org the promotions rule library and the promotions were created weeks after the org was spun,
and the first recommendation rows weeks after that; a clone's other rule library was empty.
[Measured: 2026-11-10, 264, demo org record dates, not a clone test] Never read rule-library contents,
promotions or recommendation rows as evidence of what a build provisioned; compare schema, licences and
settings instead. [Open: spin an org from a template of an org with a populated promotions library and
count `RuleLibrary` and `Promotion` rows; control: the source org's counts]

## Org prerequisites

The task checks that `Promotion` and `RuleLibrary` are describable (and `QuoteLineItemRecommendation` when a
quote is given), and that exactly one rule library with `UsageType = 'GlobalPromotionsForRLM'` exists. It
creates no licence, setting or library.

Measured on one PARTIAL fresh build: the ent-sb0 build shape through the build harness, stopped at
`prepare_rlm_org` step 23 (`prepare_agents`, internal error, reproduced on one resume), so steps 24 onward
(numbered to 37) never ran. Promotions were never set up:

| Check | Result |
|-------|--------|
| `Promotion`, `RuleLibrary` describable | Present; `Promotion` has 0 rows |
| `RuleLibrary.UsageType` picklist | Includes `GlobalPromotionsForRLM`; only a `Dfo` library exists, no promotions library |
| Direct `RuleLibrary` insert with that usage type | Refused ("Cannot create record") |
| `QuoteLineItemRecommendation`, `QuoteRecommendationSummary`, `PromotionProduct` | Absent (not describable) |
| `GET .../global-promotions-management/promotions` | Resource exists (answers input validation, not 404) |
| `refreshQuoteRecommendations` action | Answers "Unsupported action type: REFRESH_QUOTE_RECOMMENDATIONS" |
| Licences | `GlobalPromotionsMgmtBasicPsl` and `RevPromotionsManagementPsl` active; only `PromotionViewer` permission set |

[Measured: 2026-11-30, 264, partial fresh scratch build, stopped at step 23]
That the unrun steps do not change these results is [inferred]: no step in `prepare_rlm_org`, nor any
flow or task it calls, names Revenue Insights or the recommendation objects (`rg -i 'revenue ?insight|
QuoteRecommendation|QuoteLineItemRecommendation'` over `cumulusci.yml`, `tasks/`, `robot/`, `unpackaged/`,
`templates/`, `force-app/` and `orgs/` finds only this task and its yml entry). Step 26 sets Revenue Settings
through browser automation, which that search cannot fully rule out. [Open: repeat the probes on a
complete build; control: the same probes on this partial build]
Given these probes, the task would stop on a fresh build, first at the missing promotions rule library and,
with a quote, at the missing recommendation objects, and report which. [inferred]
What provisions the promotions library and the recommendation objects is not established.
[Open: find the setting or licence that makes
QuoteLineItemRecommendation describable and the refresh action supported; control: the same probes
before and after enabling it] [Open: find how the `GlobalPromotionsForRLM` library is created; control:
RuleLibrary rows before and after]. The create-activate-refresh-verify chain was not run end to end on a
fresh build for these reasons.

## Apply

Run live without a quote on an org that has a promotions library: create (rule compiled into the library),
activate, rerun ("Reusing existing promotion", configuration unchanged), status, revert (promotion off,
existing promotions untouched) and a second revert ("Already reverted"). [Measured: 2026-11-30, 264, demo org,
no quote] The refresh, verify and match path (`quote_id`) was not run live: a new quote would not place on that
org ("procedure has no active version"). [Repo: tasks/rlm_promotions.py] [Open: run apply with `quote_id` and
revert with `quote_id`; control: each promotion's `IsActive` and the verify query before and after every step]

1. Pick a promotion-capable line. Refresh once and read the recommendations (matching file); note the
   product code and the selling model name of a line that says "Applied" or is a candidate.
2. Copy `scripts/promotions/promotion.example.json` to a working file outside the repo. Fill:

| Key | Value |
|-----|-------|
| `name`, `promotionCode` | Unique name and coupon for the new promotion |
| `productCode`, `sellingModel` | The line's `Product2.ProductCode` and `ProductSellingModel.Name` |
| `discountType`, `discountValue` | `AmountOff` or `PercentageOff`, and the amount |
| `deactivateOnApply` | Names of incumbent promotions to switch off (equal-discount ties) |
| `ruleLibraryName` | Only when the org has several promotions libraries |

3. Preview, then run:

```bash
cci task run manage_promotions --org <cci_alias> -o definition <file> -o quote_id <QuoteId> -o dry_run true
cci task run manage_promotions --org <cci_alias> -o definition <file> -o quote_id <QuoteId>
```

4. Pass: the log ends with `Applied: line ... | Recommended and applied promotion: <Name> ...`.
   A failure names the missing prerequisite, or that no Applied row names the new promotion.
5. Run it again: it reports "Reusing existing promotion" and makes no second row. A reused promotion's
   configuration is not changed; to change one, see the update path in the create file.
   [Repo: tasks/rlm_promotions.py]

Without `quote_id` the task creates and activates only, and says so. `-o operation status` prints the
promotion row and, with a quote, the applied recommendations. [Repo: tasks/rlm_promotions.py]

## Revert

```bash
cci task run manage_promotions --org <cci_alias> -o definition <file> -o operation revert -o quote_id <QuoteId>
```

Apply writes `<definition>.<org id>.state.json` (gitignored), one file per org, updated after each step:
whether apply itself activated the promotion, and the incumbents it deactivated. A definition reused on
another org never reads this org's file. Revert deactivates the promotion only when apply activated it,
reactivates only the recorded incumbents (also when the promotion was deleted by hand), then resets the file
to nothing recorded and refreshes the quote so the engine falls back to the incumbent. A second revert
reports "Already reverted" and, with `-o quote_id`, still refreshes the quote. A corrupt state file, or one
recorded for another promotion name, stops both operations (fix or delete it). Without a state file revert
refuses when the promotion exists; pass `-o reactivate "<names>"` (or `-o reactivate none`), which
reactivates only the named incumbents and leaves the promotion on unless `-o deactivate_promotion true` is
also given. `-o reactivate` is refused when the state file records an apply. With neither a promotion nor a
state file there is nothing to revert. Dry run lists what each operation would change.
[Repo: tasks/rlm_promotions.py]

Deactivate and reactivate both matter: reverting only the new promotion leaves a line with no promotion when
the incumbent was switched off. [Measured: 2026-09-08, 264, demo org, not a fresh build] The `Promotion`
row stays; delete it by hand for a full teardown. [Open: delete a promotion and its compiled rule; control:
the rule library after the delete]

## Run record

Keep, per org: the definition file, the promotion id, the quote id and the verify row. Do not commit them.

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| "Not available on this org: ..." | Feature objects absent | Prerequisites above |
| "Expected exactly one promotions rule library" | None or several | Create or name it; set `ruleLibraryName` |
| Active, but no Applied row names it | Line not capable, or an equal or larger discount wins | Matching file |
| Refresh answers success, nothing applied | Refresh success is not a match | Read the verify query |
| Create answers an error naming the library | Library missing or wrong usage type | Prerequisites |
