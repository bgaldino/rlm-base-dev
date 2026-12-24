# Golden Tests

Moved from `SKILL.md`; text unchanged. Golden tests (workflow step 5).

### 5. Golden tests

- One set per area, in the template's section 4, split where useful: sizing or configuration, rules
  (each with its message, template section 3), standard pricing, programs and edges (every band
  boundary), currency, policies, cost and margin, negotiation, approvals, lifecycle changes,
  billing, usage and rating, fulfillment, contracts and documents, plus the template's Reprice and
  Attributes sets.
- Lay the end-to-end order out on [acceptance-chain.md](acceptance-chain.md): each chain
  step the source needs cites its rule IDs and golden ids (the build checks, steps 0, 1
  and 15, need none), every rule ID maps to a step, and a step the source or a recorded
  decision excludes is marked not applicable, citing which; where the source is silent,
  record a scope decision first (the build checks always apply).
- Each expected value cites where it comes from in the source. A value the source
  doesn't show but its rules determine (a band edge, a second example of a formula) is
  allowed: mark it **derived** and cite the rule's cells.
- Recompute calculated values from inputs and match them to the source's own results
  (formula parity). A mis-read rule fails here instead of in the org.
- **A golden an open decision affects asserts the recommended value,** tagged with the
  decision ID, with the alternative's value beside it, and names the gate that needs the
  owner's answer. The build proceeds on the recommendation. When the owner answers, the
  converter regenerates the goldens; nobody edits them by hand.
- Run the golden checks in [prediction-checks.md](prediction-checks.md) (9–16): derived
  quantities at each answer's maximum, proration by day, rounding only where the source
  rounds, line inputs, where a refusal's message appears, answers carried across
  changes, fresh decision tables, and a counted fulfillment.
- **Assert platform-enforced behavior where the platform enforces it.** Where the
  platform accepts a change and enforces the rule later (at order, activation or
  amendment), the golden asserts at that later step.
- **Cross-rule parity.** Run each worked example through every rule in the register,
  not only its own formula: guards, dependencies and thresholds. A source's summary
  formulas often skip a rule its policy text states (a per-line floor-margin guard, a
  never-below-cost rule). Each violation is a decision, not a silent choice. Run worked
  examples against each other too: in the dated replay each one starts from the state
  the one before left, and an example that ignores that state is a decision. A golden
  listed under a quote-level switch ([concept-map.md](concept-map.md), policies not yet
  applied) is computed with everything that switch turns on, and checked against any
  validation the plan adds for it.
- **Replay lifecycle examples in date order,** with configuration rules on. Anchor
  the timeline first: the contract start, and whether the replay's dates are in the
  future of the build. The choice is a decision:
    - **Keep the source's dates** (future-dated): exercised in a prior build, where rules
      ran on future-dated amendments as on current-dated ones (`asset-lifecycle-changes`
      Quick Rule 7). Add a current-dated contract for any case that must be shown today.
    - **Shift the replay back by whole years** (backdated): not exercised. It adds a
      backdated new sale; read `rlm-business-apis` → `backdated-asset-lifecycle.md` first.
    - Either way, partial periods prorate by day on the shipped policy, not by month
      ([prediction-checks.md](prediction-checks.md) check 10).
    - At each step, run the running totals through every rule as well as the end state:
      a threshold the contract crosses part way through (a deal-size approval level,
      a band) is a decision too.
    - An example that breaks a sizing rule, or that runs a change dated before an
      existing later one, is a decision. Whether the platform refuses the second case
      follows a traced but unconfirmed gate in `asset-lifecycle-changes`, so plan a live
      check for it; on a ramped asset it's refused either way, so that case is a decision.
- Where the source and Revenue Cloud measure different things, write the mapping into
  the test rather than forcing equality. Example: the source counts an until-canceled
  monthly line over the whole contract term, while the platform counts it for one
  pricing term (the shipped procedure's `EvergreenPricingTermCountConstant`, 1, and the
  Pricing Setup default; check both, per `pricing-setup` →
  [Default term counts](../../pricing-setup/references/proration-and-selling-models.md#default-term-counts)).

