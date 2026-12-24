# Open Questions on Rounds, Clones and Ordering

Read this before a plan relies on clone, sync or order behaviour that the other files here do not state as
measured. Parent: [quote-negotiation-rounds](../SKILL.md).

Not settled yet; check them on a live org before relying on them:

- Whether Asynchronous Opportunity Sync is on by default in a fresh 264 org. After this repo's
  build it read on [Measured: 2026-11-13, 264, scratch, one org], which the `post_utils` settings
  bundle explains, so it says nothing about the default. [Open: read
  `enableAsynchronousQuoteOpportunitySync` on a newly created scratch org, before any build step
  deploys settings]
- Why one custom header field copied although no context plan in this repo maps it (the org's
  active definition was not read; a mapping there is the first thing to check).
- Whether a mapped but non-editable, formula or output-only field survives a clone, and how a
  large (async) transaction clone carries fields ([deep-clone.md](deep-clone.md) → What carries over).
- The standard create-order validations traced do not check the quote Status, so a Draft or
  Rejected quote is expected to be orderable if it passes the other traced preconditions
  ([final-round-to-order.md](final-round-to-order.md#what-create-order-checks-and-what-it-does-not), step 2; for example, with Asynchronous Opportunity Sync on, not
  marked `IsSyncing` with edits after its last sync or no sync time recorded; priced; valid
  configuration), unless a flow, validation rule or approval you wired stops it. Guard with
  your own validation rule or Flow [Platform behaviour, traced in part; split-order and
  industry paths not read]. Not run live.
- Whether the `deepCloneSalesTransaction` invocable needs anything beyond
  `enableTransactionCloning`, and whether it behaves like the Connect API.
- Whether `options.recordTypeId` sets the clone's record type.
- Whether an object state definition can govern `Quote.Status`.
- What a clone does to static or nested bundles, ramp segments, header discounts and `QuoteLinePriceAdjustment`
  rows.
