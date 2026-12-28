---
name: pricing-debug
description: >-
  Why a price is wrong, missing or stale in Revenue Cloud, and what pricing did at
  runtime: the price waterfall, price logs, the Operations Console, headless pricing
  checks, execution messages, delta pricing, Apex hook and runtime limits, and the Force,
  System and Skip pricing preference. Use when a line did not price, a price differs from
  the expected value, a reprice changes nothing, a deployed pricing change does not show,
  or dates and totals are empty after Skip. Not for building or changing a quote or order,
  or repricing one on request: use rlm-business-apis for one transaction and
  txn-data-harness for many. Use pricing-procedures to configure elements, their order,
  versions and plans, decision-tables for a stale lookup, and troubleshooting for build
  and deploy failures.
metadata:
  area: configuration
  title: "Pricing Debug"
  router: "Find out why a price is wrong, missing or stale: symptom table, waterfall, price logs, Operations Console, headless checks, Force/System/Skip, runtime limits"
  version: "1.0.5"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "none"
---

# Pricing Debug — Why a Price Is Wrong, and What Pricing Did

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

Use this skill to **explain a price** in any Revenue Cloud org: which procedure ran, what
each step did, whether a lookup was stale, and whether the line was priced at all. It
finds the cause; the skill that owns the cause makes the change. It is written for SEs,
partners and AI agents, and any agent can read it (Cursor, Claude Code, Copilot, Codex,
Windsurf, Aider).

> **Pinned to Release 264 / API v68.0.** The sub-files tag each claim with its source: [Help],
> [Dev guide], [Repo], [Platform behaviour, traced], or [Measured: date, release, org kind] for a
> live result. A live org of the target release beats every other source. Treat untagged or
> "inferred" claims as hypotheses until you have verified them.

## Quick Rules

1. **Read before you write.** Start from the stored line fields and the stored waterfall. A
   reprice changes the record you are trying to explain, so reprice a copy or a test quote.
2. **Find the procedure that actually ran** before you explain a price. The configured one
   may not be it: quotes and orders, headless calls and Product Discovery each have their own
   selection, and an active procedure plan adds another.
3. **Check the lookups before the procedure.** A stale decision table prices plausibly but
   wrongly, with no error ([`../decision-tables/SKILL.md`](../decision-tables/SKILL.md)).
4. **An element missing from the waterfall is not proof that it did not run.** Aggregate Price
   and Price Tracking results are not in the waterfall [Help], and the hover in the line editor
   shows less than the API returns. Read the Simulate JSON for those.
5. **Price headless to separate the procedure from the transaction,** and give the call the
   inputs it needs. Without the price book and currency on the header and on every line,
   `ListPrice` is empty and `NetUnitPrice` is 0.
6. **A price that did not move may not have been asked to.** `Skip` prices nothing, and under
   `System` delta pricing, when it applies, skips unchanged lines unless they depend on a
   changed line or the step always runs (aggregation, discount distribution, compound uplift).
   `Force` reprices every line.
7. **Change one thing at a time, on a clone,** and price the same lines through both
   procedures, with one line that should not change as the control.
8. **Hand the cause to its owner.** An element's settings, order, version or plan belong to
   [`../pricing-procedures/SKILL.md`](../pricing-procedures/SKILL.md); price books, schedules
   and recipes to [`../pricing-setup/SKILL.md`](../pricing-setup/SKILL.md).

## DO NOT

- **DO NOT** edit, deactivate or reorder the active procedure to see what happens. Work on a
  clone.
- **DO NOT** activate a procedure plan as a test. This repo leaves its plan inactive because an
  active one re-runs pricing (a doubled price revision or header discount) and truncates the
  waterfall [Repo].
- **DO NOT** point Revenue Settings at another procedure without noting the old value. It
  changes pricing for every transaction in the org.
- **DO NOT** send `Skip` to get past an error. On a direct order it left the end date and the
  line total empty [Measured: 2026-11-28, 264, scratch].
- **DO NOT** reprice a renewal or cancellation quote after its order is activated, and be as
  careful with other amendments and ramped quotes, which were not measured
  ([`../asset-lifecycle-changes/SKILL.md`](../asset-lifecycle-changes/SKILL.md)).
- **DO NOT** leave advanced price logs on after debugging; they slow pricing.
- **DO NOT** call a price fixed because the call succeeded. A line-level failure can sit inside
  a call that reports success. Query the stored fields.

## Entry Conditions

| Situation | Read |
|---|---|
| A price is wrong or missing, with or without an error; a stale lookup is suspected | [`symptoms.md`](references/symptoms.md) |
| What each step did: waterfall, price logs, Operations Console, execution messages | [`runtime-and-observability.md`](references/runtime-and-observability.md) → *Observability* |
| Price a line without a quote; compare two procedures | Same file → *Headless pricing inputs and the helper* |
| Only some lines repriced; pricing is slow or times out; an Apex hook misbehaves; limits | Same file → *Execution* |
| A reprice changed nothing; Force, System or Skip; dates or totals empty after Skip; read a saved line's waterfall | [`pricing-preference.md`](references/pricing-preference.md) |
| A deployed pricing change does not show | [`operations-and-troubleshooting.md` → *After a deploy*](../pricing-procedures/references/operations-and-troubleshooting.md#after-a-deploy-cycle-the-plan-version-then-refresh-the-tables) |
| Which procedure, version or plan is set to run | [The same file](../pricing-procedures/references/operations-and-troubleshooting.md), sections 1 to 3 |
| Refresh a decision table, or check that it is fresh | [`../decision-tables/SKILL.md`](../decision-tables/SKILL.md) |
| Blank prices, reset attributes or a doubled discount seen in the line editor | [`../transaction-line-editor/SKILL.md`](../transaction-line-editor/SKILL.md) first |
| Build, change or simply reprice a quote or order | Not this skill: [`../rlm-business-apis/SKILL.md`](../rlm-business-apis/SKILL.md), or [`../txn-data-harness/SKILL.md`](../txn-data-harness/SKILL.md) for many |
| A build step or a deploy failed | [`../troubleshooting/SKILL.md`](../troubleshooting/SKILL.md) |

## Diagnosis order

Steps 1 to 4 read only. Step 5 saves nothing on a quote, but the run is recorded in the
pricing API execution log.

1. **The stored line.** Compare it with the value you expect, and work out that value by hand.

   ```bash
   sf data query --target-org <sf_alias> -q "SELECT Id, Product2.StockKeepingUnit, ListPrice, UnitPrice, NetUnitPrice, TotalPrice, PriceWaterfallIdentifier FROM QuoteLineItem WHERE QuoteId = '<quote>'"
   ```

2. **The stored waterfall.** Split `PriceWaterfallIdentifier` at its last colon into `<ref>` and
   `<executionId>`. The line's record id does not work in place of `<ref>`. Waterfall persistence
   must be on.

   ```bash
   sf api request rest "/services/data/v68.0/connect/core-pricing/waterfall/<ref>/<executionId>" --target-org <sf_alias>
   ```

3. **The procedure and its lookups.** List the versions, confirm which procedure Revenue
   Settings selects (no query reads it: use the Setup page) and whether a plan version is
   active, then check that the decision tables it reads are fresh.

   ```bash
   python3 skills/expression-sets/scripts/list_expression_sets.py --target-org <sf_alias> --type PricingProcedure --versions
   sf data query --target-org <sf_alias> -q "SELECT Id, IsActive, Rank, ProcedurePlanDefinition.DeveloperName FROM ProcedurePlanDefinitionVersion"
   ```

4. **The symptom.** Look it up in [`symptoms.md`](references/symptoms.md).
5. **The procedure alone.** Price the same lines headless. If the headless price is right and
   the stored one is not, look at the transaction: its preference, plan, hooks and inputs.
   `run_headless_pricing.py` looks up the context definition `RLM_SalesTransactionContext`
   and its quote mapping; where an org names them otherwise, pass `--context-definition-id`
   and `--context-mapping-id`.

   ```bash
   python3 skills/expression-sets/scripts/run_headless_pricing.py --target-org <sf_alias> --procedure <name> --request <file> --pricebook <id>
   ```

6. **Hand over** the cause, with the step, the input value and the expected value, to the skill
   that owns the fix. Then reprice and read back (below).

## Examples

**A new list price does not reach the quote.** The price book entry changed but the line kept the
old price. The table that List Price reads is the first suspect: check its freshness, refresh it
(`decision-tables`), then clear the line's **Sales Price** and save, or add a new line: *Reprice All* alone
kept a saved line at its old sales price [Measured: 2026-12-27, 264, Enterprise scratch]. If the table was fresh, check whether the line was repriced at
all: `Skip`, or a `System` reprice that treated it as unchanged.

**A price revision is applied twice.** With a procedure plan active, the Revenue Settings
procedure also runs, unless "Exclude Default and Sales Transaction Type Pricing Procedures" is on. Check
the plan version's `IsActive`; the fix is in `pricing-procedures`.

**A changed procedure gives a different total.** Send one request file through both procedures
with `run_headless_pricing.py`, once per `--procedure`, and compare `NetUnitPrice` and `PricingTermCount` line by line.
Both need an active version, but neither has to be the default.

**One line fails and the rest price.** Failure is per line. Open the run in the Operations
Console, expand that line under *Debug Details*, and match the message in `symptoms.md` or in
`runtime-and-observability.md` → *API execution messages*.

## Validation Checks

Before you report a cause:

- [ ] The procedure that ran was found, not assumed.
- [ ] The decision tables it reads were checked for freshness.
- [ ] The cause explains the size of the difference, not only its direction.
- [ ] A line that prices correctly was checked the same way, as the control.

For an edit to this skill (no org needed), run the full PR gate:
`python scripts/ai/pr_gate.py --base origin/main`.

### Org read-back

Diagnosis itself writes nothing. A fix is read back by the skill that made it
(`pricing-procedures`, `pricing-setup` or `decision-tables` -> **Org read-back**). This skill
owns one read-back:

- **A reprice after the fix.** Wait for: any decision-table refresh that belongs to the fix
  (`decision-tables` -> **Org read-back**); pricing itself is synchronous. Reprice a real quote, then run
  `sf data query --target-org <sf_alias_or_username> -q "SELECT Product2.StockKeepingUnit, UnitPrice, NetUnitPrice, TotalPrice FROM QuoteLineItem WHERE QuoteId = '<quote>'"`
  (for an order, the same fields from `OrderItem WHERE OrderId = '<order>'`). Each corrected
  line equals the hand-computed value, and one line that should not change equals its value
  from before the reprice.

## Sub-files

- [`symptoms.md`](references/symptoms.md): the cross-element symptom table (cause and fix, with or
  without an error) and how pricing reads decision-table snapshots. Start here with a symptom.
- [`runtime-and-observability.md`](references/runtime-and-observability.md): headless and API checks,
  waterfall, price logs, decision explainer, Operations Console, batch jobs, execution messages,
  Place Sales Transaction order, delta pricing, parallel execution, Apex hooks, runtime
  guardrails and limits. Read it to see what a run did or how a run executes.
- [`pricing-preference.md`](references/pricing-preference.md): Force, System and Skip, on the call
  and on the transaction type, and the ways to read a saved line's waterfall. Read it when a
  reprice did nothing or left fields empty.
