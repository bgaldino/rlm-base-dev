---
name: quote-negotiation-rounds
description: >-
  Clone a quote for a new bid round, revised offer or internal what-if, and pick the
  round that becomes the order. Use when a deal has several pricing rounds, when cloning
  quotes in Revenue Cloud (UI action, Clone Sales Transaction API,
  deepCloneSalesTransaction), or when asking what a clone carries over, how to name and
  relate rounds, how discounts and approvals work per round (what a clone does to
  approval status, resubmission vs Smart Approvals), how to keep an internal round from
  being presented or ordered, or which version syncs to the opportunity. Also use to split one quote into several
  orders (by group, by field, by site) or to carry custom fields across the quote to
  opportunity sync. Line editing:
  transaction-line-editor. Approval design: advanced-approvals. Ramp segments:
  ramped-quotes.
metadata:
  area: transactions
  title: "Quote Negotiation Rounds"
  router: "Model **negotiation or bid rounds** as quote versions: deep clone a quote, what carries over, an internal-only round, per-round discounts and approvals, which round syncs and becomes the order; split a quote into several orders; custom fields across the opportunity sync"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
  org_needs: "none"
---

# Quote Negotiation Rounds — Rounds as Quote Versions

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

Use this skill when a deal moves through pricing rounds ([the round model](#the-round-model)) and each round needs its own discounts and approval, with
one round becoming the order. Each round is a quote on the same opportunity, made by deep
cloning the previous round. Claims are tagged: `[Help: <article>]` and
`[Dev guide: <article>]` from `docs/salesforce/264/`, `[Repo: <path>]`, and
`[Measured: <date>, 264]` for a live run on one scratch org on that date.
`[Platform behaviour, traced]` marks a rule read from the platform's own logic;
`[Platform behaviour, traced in part]` marks one whose mechanism was read but whose scope,
path or consequence was not established (the text says what is missing).

## Quick Rules

1. **One round = one quote, deep cloned from the previous round, on the same opportunity.**
   The clone keeps the opportunity, groups, lines and line discounts, and starts in Draft
   [Help: `ind.qocal_clone_quotes_and_orders`; Measured: 2026-11-10, 264]. Measured
   carry-over table: [deep-clone.md](references/deep-clone.md).
2. **Clone headlessly with the Connect API**, `POST /connect/rev/sales-transaction/actions/clone`
   [Dev guide: `connect-resources-clone-sales-transaction`]. For a whole quote, pass the quote
   id as both `recordIds[0]` and `salesTransactionId`; the invocable
   `deepCloneSalesTransaction` was not available on the org measured [Measured: 2026-11-10, 264].
3. **Check the clone before you edit it.** Wait for `CalculationStatus` to leave its clone
   and saving states, then compare the header fields and attributes the round depends on, and write back
   every round header field that differs from the source. `Description` and `ExpirationDate` came
   over blank and a line with no attribute row gained one holding the default [Measured: 2026-11-10, 264]; a custom
   header picklist and checkbox came back at their defaults [Measured: 2026-11-12, 264]. A field
   the quote's context definition does not map is expected to come back at its default (one unexplained
   exception) [Platform behaviour, traced in part]
   ([deep-clone.md](references/deep-clone.md) → What carries over).
4. **Rename every clone.** It arrives as "<source name> Copy" [Measured: 2026-11-10, 264]. No
   documented field links a clone to its source, so the opportunity and the name carry the
   round order ([deep-clone.md](references/deep-clone.md) → Relating a clone).
5. **Every round is approved from scratch.** Approval work items aren't copied
   [Help: `ind.qocal_clone_quotes_and_orders`], and submitting the clone created a new submission
   while the source's stayed in progress [Measured: 2026-11-10, 264]. Smart Approvals skips
   steps only on a resubmission of the same record ([Approvals per round](#approvals-per-round)).
6. **One round syncs at a time, and only the final round becomes the order.** Keep the current
   customer-facing round synced. One quote syncs per opportunity: setting
   `Opportunity.SyncedQuoteId` to a new round unsynced the previous one
   [Measured: 2026-11-10, 264]. With Asynchronous Opportunity Sync on (this repo's default and the
   measured case; it applies only to quotes with the Revenue Cloud pricing type), sync with
   `syncQuoteOpportunity`, not that field write: the write only marks the quote as syncing, no
   completion step was found in the logic read, so waiting does not help, and `createOrdersFromQuote` refused the quote
   ([Final round to order](#final-round-to-order)) [Measured: 2026-11-12, 264;
   Platform behaviour, traced in part]. Help converts
   an accepted quote into an order [Help: `ind.qocal_create_orders_from_a_quote`].
7. **An internal round needs a gate you build and test.** The docs have no internal-only
   quote; see [internal-round.md](references/internal-round.md).

## DO NOT

- **DO NOT** edit a round's quote in place to make the next round. That overwrites the
  previous round's numbers, which are the history the rounds exist to keep. (Smart Approvals
  is the exception that needs the same record; weigh it in
  [Approvals per round](#approvals-per-round).)
- **DO NOT** assume a clone is a byte copy. Check header fields, attributes and the round's
  flags after every clone ([deep-clone.md](references/deep-clone.md)).
- **DO NOT** use `ISCLONE()` to detect a deep clone; it isn't supported for these clones
  [Help: `ind.qocal_clone_quotes_and_orders`].
- **DO NOT** rely on a clone of an internal round staying internal. A custom internal flag
  came back `false` on the clone [Measured: 2026-11-12, 264]; set it again on a clone that
  must stay internal, and check it on one that mustn't ([internal-round.md](references/internal-round.md)).
- **DO NOT** leave two rounds in approval at once by accident. Recall or cancel the earlier
  round's submission when a new round supersedes it (actions in `advanced-approvals` →
  `actions-and-objects.md`).
- **DO NOT** use `/connect/pcm/deep-clone` for quotes; it clones products
  [Dev guide: `connect-resources-deep-clone`].
- **DO NOT** restate line-editor or approval mechanics here. Link `transaction-line-editor`
  and `advanced-approvals`.

## Entry Conditions

| Task | Use |
|---|---|
| A source runs several pricing rounds per deal and you are mapping them to Revenue Cloud | This skill |
| Clone a quote, through the UI, the Connect API or the invocable; what carries over; what Create quote from deal copies | This skill → [deep-clone.md](references/deep-clone.md) |
| A round must never be presented, synced or ordered | This skill → [internal-round.md](references/internal-round.md) |
| Edit discounts on many lines, header discounts, Group By, filters | `transaction-line-editor` → `runtime-behavior.md` |
| Design the approval matrix, submit, recall, Smart Approvals eligibility | `advanced-approvals` |
| Clone a group-ramp segment (`lineScope`) | `ramped-quotes` |
| The MCP `cloneSalesTransaction` tool and its Apex | `mcp-integration` |
| Amendment, renewal or cancellation quotes | `asset-lifecycle-changes` |

## The round model

| Round | How it starts | Customer sees it | Approval | Syncs / orders |
|---|---|---|---|---|
| First offer | New quote on the opportunity | Yes | Its own submission | Synced while it is current |
| Each later customer-facing round | Deep clone of the previous customer-facing round, renamed | Yes | New submission | Sync moves to it |
| Internal what-if round (optional) | Deep clone of any round, renamed and marked internal | **No** | Its own submission if policy needs sign-off on that price | **Never** |
| Final | Deep clone of the round the customer accepted (or an internal round whose numbers match it), renamed | Yes | New submission | Set to Accepted; synced last; Create Order |

- **Naming:** "<Opportunity> — R<n> <label>", for example "Example Corp renewal — R2 What-if
  (internal)".
- **Relating:** if reports need a
  round number or the source round, add custom fields; the repo ships none.
- **Final from the internal round?** If the final matches the internal round's numbers, clone the internal round and
  check the clone's internal marker is clear after it settles ([internal-round.md](references/internal-round.md)).

## Discounts per round, per line

A clone starts with the previous round's line discounts [Measured: 2026-11-10, 264]. Change them in the line
editor: `transaction-line-editor` → `runtime-behavior.md` covers bulk edit, column filters and TLE-only Group By (sections 2, 3)
and a header discount applied twice with an active procedure plan and `skipOrgSttPricing` on (section 5). The repo's approval level is set from each line's discount
on every reprice, so reprice each round before submitting it.

## Approvals per round

- **What a clone does:** it has no submission (Quick Rule 5). It shows an
  approval level (`RLM_Approval_Level__c`, a roll-up of the cloned lines) and a blank `RLM_Approval_Status__c`
  until it is submitted [Help: `ind.qocal_clone_quotes_and_orders`; Measured: 2026-11-10, 264].
- **Resubmission vs Smart Approvals.** Smart Approvals compares a resubmission of the same quote with the
  *previous submission* and skips a step whose condition still holds [Help: `ind.approvals_smart_approvals`], but
  only if the new value is no further past the limit than the approved one [Measured: 2026-11-12, 264, scratch; Number
  `>` and `<` only]. The first submission of a new quote, and the next one after a full
  approval, is a new request [the first is inferred].
  - Use **clone per round** when each round's numbers must be kept.
  - Use **revise and resubmit the same quote** within a round to get Smart Approvals, before the round is fully approved. Its
    earlier submission must be Rejected or Recalled after 2+ steps, 1+ approved, same flow version.

Which steps are skipped, and what qualifies: [discounts-and-approvals.md](references/discounts-and-approvals.md#approvals).

## Final round to order

Order of operations: write the status (Accepted, if your process sets it) and any other quote
edit first, sync last, then create the order [inferred from the traced rule in step 1; this order
was not itself run]. A quote write after the sync can make Create Order refuse it as "currently
syncing"; then retry about 15 s later (worked once, unexplained by the traced rule
[Measured: 2026-11-12, 264, scratch; one quote]) or sync again.

1. **Sync the final round**, after any status write. Products reach the opportunity by being added on the
   quote and synced (bundles flatten, attributes drop). With Asynchronous Opportunity Sync on (the `utils` flag, on by
   default, turns it on; on an org built another way, read
   `enableAsynchronousQuoteOpportunitySync`), call `syncQuoteOpportunity` with `quoteId`
   headlessly or in a flow, or use the repo's Sync to Opportunity action in the UI (with it off, Start Sync, or headlessly write `Opportunity.SyncedQuoteId`); a large
   transaction returns a tracker id, so wait for the job. With it on, Create Order refuses a quote that is marked `IsSyncing` and was changed after the
   opportunity's last sync time (or the opportunity has none), so any later edit, a system or
   pricing save included, needs another sync. `IsSyncing` stays true after a good sync; done means the last sync
   time is not earlier than the quote's last modified time [Platform behaviour, traced in part].
2. **Create Order**, or `createOrdersFromQuote` with `quoteId` (`createOrderFromQuote` is deprecated from API
   65.0). A single order's `EffectiveDate` is the earlier of the creation time and the earliest line start
   date, so a future start gives today; to backdate, set past line start dates first. Read the date
   back before activating. The validations traced do not check `Quote.Status` (not run against a Draft or Rejected
   quote) [Platform behaviour, traced in part]. A guard on ordering needs its own rule or flow on Quote or Order, or a
   recorded decision; a rule refusing Presented or Accepted at level 1+ unless approved doesn't stop an order [inferred], and passes an approved quote repriced higher.
3. Close out the other rounds: recall open submissions; set customer-facing rounds that
   lost to Denied if your process tracks that.

Evidence, split-order dates, preconditions and guards: [final-round-to-order.md](references/final-round-to-order.md).

## Examples

### Example 1 — Map a multi-round source

Source: each deal has several rounds, each with its own line discounts and an approval level;
one round is internal only.

1. First offer = a new quote. Load lines and discounts; reprice; submit.
2. Each later customer-facing round = Connect clone of the previous one; rename; change discounts
   with bulk edit; reprice; recall the previous round's submission if still open; submit.
3. The internal round = clone of the round it models; rename "(internal)"; set the flag; never sync.
4. Final = clone of the accepted round; rename; clear any internal flag; submit; Accepted;
   sync; Create Order (retry on "currently syncing").
5. Check: each round's totals match the source's figures for that round.

### Example 2 — Headless clone

```bash
sf api request rest "/services/data/v68.0/connect/rev/sales-transaction/actions/clone" \
  -X POST --target-org <sf_alias_or_username> \
  -b '{"recordIds":["<QUOTE_ID>"],"salesTransactionId":"<QUOTE_ID>"}'
# response .salesTransactionId = the new quote; then:
sf data query --target-org <sf_alias_or_username> -q "SELECT Name, Status, CalculationStatus, \
  OpportunityId, IsSyncing FROM Quote WHERE Id = '<NEW_QUOTE_ID>'"
```

## Validation Checks

After each clone, on the new quote:

```sql
SELECT Name, Status, CalculationStatus, OpportunityId, IsSyncing, ExpirationDate, Description
  FROM Quote WHERE Id = '<NEW>'
SELECT Id, Name FROM QuoteLineGroup WHERE QuoteId = '<NEW>'
SELECT Id, LineNumber, Product2Id, QuoteLineGroupId, Quantity, Discount, NetUnitPrice, TotalPrice
  FROM QuoteLineItem WHERE QuoteId = '<NEW>' ORDER BY LineNumber
SELECT QuoteLineItemId, AttributeDefinition.Name, AttributeValue
  FROM QuoteLineItemAttribute
 WHERE QuoteLineItemId IN (SELECT Id FROM QuoteLineItem WHERE QuoteId = '<NEW>')
SELECT Id, Status FROM ApprovalSubmission WHERE RelatedRecordId = '<NEW>'
```

- Run the same queries on the source and compare: line counts, discounts, totals, groups,
  attributes, and every header field the round depends on.
- `CalculationStatus` is a success value before any edit (values and stops: Org read-back).
- Only one round has `IsSyncing = true`, and it is the current customer-facing round; the
  opportunity has `OpportunityLineItem` rows from it (none means the sync didn't finish).
- The internal round has its marker and no Presented or Accepted status.
- For skill edits: `python scripts/ai/analyze_agent_tooling.py check`.

### Org read-back

- **Clone (and edits to the clone):** wait (poll up to about 5 minutes) until `Quote.CalculationStatus` is
  `CompletedWithPricing` (`CompletedWithTax`, which some describes list as `TaxCalculationSuccess`, when estimated tax runs); any value containing `Failed` (such as
  `CloneFailed`), `QuoteRequestPartiallySaved`, `PartialSaveSuccess`, or still pending at the timeout is a failed clone (settled values: `ramped-quotes` -> `verify-and-discover.md`; [deep-clone.md](references/deep-clone.md)). Then run
  the Validation Checks queries on `<NEW>` and the source with `--target-org <sf_alias_or_username>`.
  Match each clone line to its source line by `Product2Id` (and `LineNumber` where a product repeats), and
  each attribute row to its line by `QuoteLineItemId`. Compare line count (missing or extra lines),
  `Discount`, `Quantity`, `TotalPrice`, group names and attribute rows against the source, and write back any header field that differs (Description,
  ExpirationDate and unmapped custom fields come over blank or default). Record `SELECT COUNT() FROM Quote WHERE OpportunityId = '<OppId>'` before and read it after: one new
  quote per clone, so a retry that made two shows.
- **Sync and create order:** `syncQuoteOpportunity` is inline for a standard quote and a tracked job for a
  large one; when the action returns an `aotId`, poll `AsyncOperationTracker WHERE Id = '<aotId>'` until `Completed` (`Failure`, `CompletedWithFailures` or no end state in
  about 5 minutes is a stop; `Submitted` and `InProgress` are still running; with no `aotId` the sync ran
  inline), then read `Opportunity.SyncedQuoteId` and the OpportunityLineItem rows, comparing `Product2Id`, `Quantity` and `TotalPrice` per line with the quote's (bundles may flatten), and read `SELECT Id, IsSyncing, OpportunityId FROM Quote WHERE OpportunityId = '<OppId>'` and
  `SELECT COUNT() FROM OpportunityLineItem WHERE OpportunityId = '<OppId>'` (zero means the sync did not
  land; it does not prove the lines match the quote). After `createOrdersFromQuote`
  for a single order: `SELECT Id, Status, EffectiveDate FROM Order WHERE QuoteId = '<FINAL>'` must return exactly
  one Draft order (more means a duplicate; for a split, use the read-back in
  [`opportunity-sync-and-order-split.md`](references/opportunity-sync-and-order-split.md#read-back)), with `EffectiveDate` equal to the date the final section predicts.
- **Round name, status and internal flag:** read the same Quote row back; Name, Status and the flag must
  equal what you set, and a clone of a flagged round must be re-flagged (it comes back `false`).

## Sub-files

- [deep-clone.md](references/deep-clone.md): read before cloning a quote or automating clones. Routes,
  completion, what carries over, relating a clone.
- [internal-round.md](references/internal-round.md): read when a round must never be presented,
  synced or ordered. Options, which are documented, which are design and what was measured,
  and a recommended combination.
- [opportunity-sync-and-order-split.md](references/opportunity-sync-and-order-split.md): read when synced
  opportunity products need custom fields, when a change does not cross the sync, or when one
  quote becomes several orders (by group, by field, by site).
- [final-round-to-order.md](references/final-round-to-order.md): read before the first sync or order on
  an org, when Create Order refuses a quote, or when an order's date or guard is in question.
- [discounts-and-approvals.md](references/discounts-and-approvals.md): read when changing a round's discounts, when a clone's approval
  fields look wrong, or when choosing between a new round and a resubmission.
- [open-questions.md](references/open-questions.md): clone, sync and order behaviour not settled yet; check it on a
  live org before relying on it.
