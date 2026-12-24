# Final Round to Order — Sync, Create Order and What Was Traced

Read this before syncing or ordering the final round on an org you have not done it on, when Create Order
refuses a quote ("currently syncing", or another precondition), when an order's `EffectiveDate` is not the one
you expected, or when deciding what must stop an unapproved or internal round from being ordered. Parent:
[quote-negotiation-rounds](../SKILL.md); the short form of these steps is its
[Final round to order](../SKILL.md#final-round-to-order).

## Order of operations

Write the status (Accepted, if your process sets it) and any other quote
edit first, sync last, then create the order [inferred from the traced rule in *Step 1*; this order
was not itself run]. A quote write after the sync can make Create Order refuse it as "currently
syncing" (*Step 1*). On that refusal, retry about 15 s later or sync again; the 15 s retry created
the order without a second sync on one quote (sync, then Accepted, then Create Order); the traced
rule doesn't explain that [Measured: 2026-11-12, 264, scratch; one quote].

## Step 1: sync the final round

### Which action to use

Sync after any status write: Start Sync on the quote [Help:
`ind.qocal_considerations_syncing_quotes_and_opportunities_in_revenue_cloud`]. Per Help, sync runs
quote to opportunity only, flattens bundles and drops attributes (same article); with async off, an automated change to an
opportunity product can still write back ([`opportunity-sync-and-order-split.md`](opportunity-sync-and-order-split.md)). With
Asynchronous Opportunity Sync on, flows call `syncQuoteOpportunity`
[Dev guide: `actions-obj-sync-quote-opportunity`].

The repo's quote page has the
`SyncQuote` action [Repo: `templates/flexipages/base/RLM_Quote_Record_Page.flexipage-meta.xml`],
but the platform hides it while Asynchronous Opportunity Sync is on, which `post_utils`
(flag `utils`, on by default) turns on: the record actions API offered it with the setting off and not with it on, on the same org
[Measured: 2026-11-12, 264]. In the UI, use the repo's Sync to Opportunity action, which calls
`syncQuoteOpportunity` [Repo: `unpackaged/post_utils/flows/RLM_SyncQuoteToOpportunity.flow-meta.xml`];
a build with `utils` off has neither that action nor the setting turned on.

Headlessly, call `syncQuoteOpportunity` with `quoteId`. Measured: it returned no `aotId`, and
the opportunity had its products when read after the call (no timing recorded). Writing
`Opportunity.SyncedQuoteId` instead left `IsSyncing` true with no opportunity products, and
`createOrdersFromQuote` then refused the quote as "currently syncing with its opportunity
and has uncommitted changes" [Measured: 2026-11-12, 264]. The Start Sync button was not
measured.

### What the field write and the action do

Traced: with Asynchronous Opportunity Sync on, the field write marks the quote
`IsSyncing` and skips the line copy, which only the action performs. For a standard quote the
action copies inline (no tracker id) and stamps the opportunity's last sync time; for a large
transaction it returns a tracker id and you must wait for the job
[Platform behaviour, traced].

### When Create Order refuses the quote

Create Order refuses the quote while it is marked
`IsSyncing` and was changed after that last sync time (or the opportunity has none). Measured:
after a priced Place Sales Transaction edit to a quote the action had synced,
`createOrdersFromQuote` refused it ("…currently syncing with its opportunity and has
uncommitted changes. Wait for the sync to complete, then try again."), and accepted it after
another `syncQuoteOpportunity` call [Measured: 2026-11-13, 264]. Despite the wording, nothing
in this repo re-syncs the quote by itself, and an order-activation sync can't help, because
no order exists yet.

The quote
stays marked `IsSyncing` after a good sync (a code comment says this is intended; not
otherwise confirmed); completion is "last sync time is not
earlier than the quote's last modified time", not `IsSyncing` false. So any later edit to the
quote, including a system or pricing save, needs another sync before ordering by the traced rule
(a retry about 15 s later without a re-sync worked once; the rule doesn't explain it). Which saves
change the quote's last modified time was not established
[Platform behaviour, traced in part].

### The setting

The check applies only with Asynchronous Opportunity
Sync on; without it the field write runs an older inline sync, which created the opportunity
products [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build], and order
creation is expected not to check sync state [inferred: only the order-side guard was read]. The setting is declared with no default-on attribute [Platform behaviour, traced], so it
is expected to be off until set; whether a fresh 264 org ships it on was not established. The
`syncQuoteOpportunity` action's access check is that same setting. This repo's `post_utils`
settings bundle turns it on (`enableAsynchronousQuoteOpportunitySync`); on an org built
another way, read that setting.

### What reaches the opportunity

Sync carries term-defined lines and bundle children to the opportunity as flat OpportunityLineItems
[Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]; the Product List Page accepts only Quote,
Order or None as its target object, so products are chosen on the quote, then synced. With async on, a
`SyncedQuoteId` write alone copies no lines. Which fields sync, what is locked and how to carry custom fields:
[`opportunity-sync-and-order-split.md`](opportunity-sync-and-order-split.md).

## Step 2: create the order

Create Order [Help: `ind.qocal_create_orders_from_a_quote`], or
`createOrdersFromQuote` with `quoteId` [Dev guide: `actions-obj-create-orders-from-quote`].
`createOrderFromQuote` is deprecated from API 65.0 [Dev guide: `actions-obj-create-order-from-quote`].

### The order's EffectiveDate

The order `createOrdersFromQuote` created was Draft with `EffectiveDate` = the day it ran,
not the quote's start date (a start date in the future) [Measured: 2026-11-12, 264]. Traced
in the header-creation logic for a single order: `EffectiveDate` is the earlier of the
creation time and the earliest line start date on the quote, so a future start gives today
and a past start gives that earlier date; lines with no start date are ignored, and with none
it is the run date [Platform behaviour, traced in part]. The request schema and the
split-order processors were not read, so with split orders each order may take its own
earliest date (measured with future line starts only: each split order got the run date
[Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]); industry-specific order creation and time-zone conversion were not checked.
Help says the start date defaults to the current date and that a future-dated contract
errors, while the measured future start gave today with no error. To backdate an order, set
past line start dates before creating it; read the date back before activating.

### What Create Order checks, and what it does not

The standard create-order validations traced do not check `Quote.Status` (not run against
a Draft or Rejected quote); this differs from the Help wording about converting an accepted
quote [Platform behaviour, traced in part; split-order and industry paths not read]. The
refusals traced are other preconditions (sync
state above, pending revenue async operations, a failed validation result, a calculation
status in progress or failed, unmet required-to-enter lines, an invalid configuration, the
maximum orders per quote, bundle/ramp/usage/group integrity checks, the large-transaction
restriction). A declarative flow or validation rule on Quote or Order, or an approval you
wired, can still stop it.

### Guards you add

A Quote validation rule refusing `Quote.Status` Presented or Accepted while
`RLM_Approval_Level__c` is above 0 and `RLM_Approval_Status__c` isn't Approved refused an unapproved quote
[Measured: 2026-11-17, 264, scratch, one org]. It covers presenting and accepting; ordering isn't a status change, so it
doesn't stop an order [inferred; create order not run against it]. It reads the current
status, so a quote approved and then repriced higher still passes ([`advanced-approvals`](../../advanced-approvals/references/matrix-modeling.md) →
*Freshness*). A guard on ordering itself needs its own rule or flow on Quote or Order,
or a recorded decision: an Order validation rule on a Quote flag made `createOrdersFromQuote`
return the rule's message with no order created ([`internal-round.md`](internal-round.md))
[Measured: 2026-11-17, 264, scratch]; the same shape on the approval status was not run [inferred].

## Step 3: close out the other rounds

Recall open submissions; set customer-facing rounds that
lost to Denied if your process tracks that.
