# Plan Template — Sections, Contents, Self-Review

Read this when writing or revising a plan with [implementation-planning](../SKILL.md).
The sections appear in this order. A section that doesn't apply says so in one line
rather than disappearing, so a reviewer can tell it was considered.

## Header

- Title: `<Source name> on Revenue Cloud — Build Plan`.
- Owner, drafted date, revision dates with what changed, and status (draft for
  review, approved, building, done).
- **Source identity:** file and revision with a checksum, or capture dates.
- **Base:** the org shape and build path (for example a QuantumBit build through the
  build harness), and the release and API version.
- **Tracker item,** when the work is tracked.
- **What the build optimizes for:** the user's stated priorities, quoted or closely
  paraphrased.
- **Blind plan,** when the build measures the planner: where the unedited blind plan is
  kept ([SKILL.md](../SKILL.md) → Review).
- **Plan as approved,** once approved: the frozen copy (`plan-as-approved.md`) the
  ledger measures; this file is then revised to as-built ([SKILL.md](../SKILL.md) step 9).

## 1. Goal and definition of done

One bullet per capability area, each phrased as something checkable. End with:
- the proof (golden tests on a fresh-org load),
- the record (rule decisions and knowledge sources),
- how it repeats (pack, flag or flow).

## 2. Decisions

The ledger reads every table in the plan whose first column is `#` and second column `Decision`
as decisions, so a copied chain or case table (`| # | Step | ...`) is not one. It reads only
table lines that start with `|`, in this and every other ledger table. Number
intake answers first, in the intake's order, so `ledger.py init --intake` takes one range.
Decisions a person settles after the blind plan keep their IDs and go to `--owner` as a
list (`D7,D9`). Later inits keep both; with `--rebuild`, pass both lists again.

| # | Decision | Recommendation |
|---|---|---|
| Dn | **DECIDED yyyy-mm-dd: \<answer\>.** \<the question\> | \<what it means for the build\> |
| Dn | \<open question, with the facts that make it a question\> | \<recommendation\>, and the alternative |

Include every inconsistency found in the source, with numbers showing what each choice
changes (which totals move, by how much, and whether any threshold or approval outcome
changes). Note who has to answer it: the source's owner or the build's owner.

## 3. Architecture: source mapped to Revenue Cloud

- **3.0 Source inventory and rule register,** first: the inventory's counts (tabs,
  named ranges, formulas, validations; or products and pages) and one row per rule
  with its ID, its place in the source, and its area. Every later section refers to
  these IDs.
- **Approach,** stated once. Native first, with a recorded fallback per rule, unless
  the user chose otherwise.
- **One subsection per area:**
    - catalog
    - configuration and rules
    - pricing
    - cost and margin
    - negotiation and approvals
    - lifecycle changes
    - billing
    - usage and rating
    - order fulfillment
    - contracts and documents
    - runtime surface
    - extraction
- Each subsection keeps the source's own numbers and its order of application.
- **Configuration and rules** gives every rule that rejects or warns its message, for
  the rules golden set: the source's wording, or the plan's own, marked as such.
- **Extraction** says what the converter (the script that reads the source) writes,
  and how it is accepted:
    - It writes the **design model and the golden values**, nothing else. The build
      sessions (laid out in section 6) write data plans, constraint models and procedure
      rows from the design model, so each file has one owner.
    - **Acceptance** (the P1 gate), as tests the converter ships with: it refuses a
      source whose checksum isn't the pinned one; formula parity has 0 mismatches; every
      cached value equals its recomputation; every value the plan states (an anchor in
      a decision, a spike or a golden) equals the computed one. A prior build ran these,
      with a changed source refused; it didn't also feed each comparison a wrong value
      to prove it can fail, which is recommended so none passes vacuously.
      A source without formulas (a store capture, a document) keeps the checks that
      apply to it.
- **Rule decision record:** one row per rule ID,
  with columns rule | decided by | native feature and fallback | exact vs source?, all
  set at planning time. A rule may carry two "decided by" values (new sale vs
  amendment), both in the one "decided by" cell. Build results go to the ledger; in
  `plan.md` an as-built revision of a row cites its ledger ID, and `plan-as-approved.md`
  keeps the row as predicted.
- **Knowledge source per area:** the table from
  [knowledge-sources.md](../references/knowledge-sources.md), with the decision rule stated above it.

## 4. Golden tests

| Set | Source location | Cases | Must match |
|---|---|---|---|

A case an open decision affects carries the recommended value, tagged with the decision
ID, and the alternative's value beside it (SKILL.md step 5).

A golden id is the set name and case number (Pricing-3). Lay the sets out on
[acceptance-chain.md](../references/acceptance-chain.md): each chain step the source needs cites its golden
ids.

Always include a **Reprice** set (price again, then order, amend and renew) and an **Attributes**
set (attributes unchanged through each step; on a bundle sized by configuration answers, the
unchanged answers through two answer changes in a row). Include each attribute's minimum and
maximum, every option the source allows that its worked examples don't use, and a check for anything
the source marks internal-only (for example a round that must never be presented). Billing cases
cover every order the plan creates (the new sale, each amendment, cancellation and renewal), not
only the first. The measured invoice routes invoiced through today, sending only schedules due by
then (`rlm-business-apis` → `backdated-asset-lifecycle.md`, Billing). A future target date is
measured too, for one swap, one price amendment and cancelled monthly assets
(`asset-lifecycle-changes` → `cancel-swap-and-linking.md`, What a cancelled group still bills). The swap (`asset-lifecycle-changes` → `verification.md`, Invoice values;
Term Defined, billed monthly, dated 2026-12-01) showed that a target before a future-dated swap's date was
refused, and one on the swap date gave a draft, with the swap's credit as one line for the whole
remaining term. The price amendment, on a monthly evergreen asset, was invoiced across its date: the old
price before it, the new one after (`asset-lifecycle-changes` → `lifecycle-recipes.md`). How the original schedule's later periods net
against the swap's credit isn't measured. So on a future-dated replay, check billing at schedule level,
and say which invoice values wait for the replay-dates decision ([SKILL.md](../SKILL.md), dated
replay). The smallest spike that would settle the netting is the same generate call with the
original schedule in the request; that run needs the existing draft permanently deleted first
[inferred]. Help
describes the target date in two places (`billing-operations` → `invoicing.md`): a scheduler picks
schedules whose next billing date is on or before it, and on-demand generation those before it; for
milestones it picks which accomplished milestones invoice, and usage schedules whose liable
summaries are Ready for Invoicing always invoice. Help doesn't say which applies to the generate
call (trigger (a)), so the spike's must-hits include a schedule whose next billing date equals
`targetDate`. For a milestone-billed service, state what a quantity an amendment adds is billed by,
and record milestone billing of a service an amendment adds as an open decision (`billing-setup`).
Read each amendment, cancellation and renewal quote's values before its order activates, and don't
reprice it afterward: a full reprice after activation set a renewal's totals to 0
([Repo: skills/asset-lifecycle-changes/SKILL.md], Quick Rule 1; `transaction-line-editor` Quick Rule 5, [Repo: skills/transaction-line-editor/SKILL.md]: the rule not to reprice after activation is traced in part
for every lifecycle quote; the zero total was measured by API call on an unramped renewal [Measured: 2026-11-12, 264, scratch org]
and an unramped cancellation [Measured: 2026-11-26, 264, ent-sb0 harness build], while an amend-add and an Evergreen-reduce amendment did not change; other
amendment shapes, ramped quotes and the button aren't measured, and why it returned 0 isn't traced).

## 5. Phases, gates, skills

Dependencies on one line, for example `P1 → P2 → P3a → (P3b ∥ P4) → P5 → P6 → P7 → P8 → P9`.
Each phase opens with a bold label naming it (P2's reads
**P2 Live spikes**), then bullets:
- the work items,
- **Skills:** the skills and sub-files to read first,
- the **Gate:** what must pass, and on which org.

The ledger finds a spike table by its header, wherever it sits: a first column starting
"Spike" and a "Must hit" column. A gate table (`| Check | Must hit |`) is not read as spikes.

The usual phases, ordered by the prerequisite graph in [build-order.md](../references/build-order.md):

| Phase | Typical content |
|---|---|
| P0 Environment | Integration org through the build harness, on a named scenario or shape, with a lifetime that covers the build (the shipped `ent` and `dev` scenarios use `days: 1`; see `build-harness` → Keep an org for a multi-day build); feature and enablement checks; tooling. A checklist of the org settings the plan relies on. Some have no known API (a 264 build found them in no settings metadata or sObject or Tooling describe): the Salesforce Pricing Setup default term counts (Evergreen, One Time) are read in Setup → Salesforce Pricing Setup → Proration Settings (a fresh 264 `ent-sb0` org showed Evergreen 1, One Time 0), or the plan adds a step that sets them. A default is used only by a line that reaches the Proration step; the shipped procedure sends no One Time line there and gives an Evergreen line with no transient end date, or with partial proration off, a constant 1 (`pricing-setup` → `proration-and-selling-models.md`). Copy each domain skill's settings checklist the plan relies on (for fulfillment, `dro-plans` → `authoring-and-deployment.md`), each marked on, off or n/a |
| P1 Extraction | Source → design model and golden values; the converter's acceptance tests (section 3, Extraction); an independent re-check: a fresh agent, without the converter, recomputes a sample of golden values weighted to derived ones (exercised in a prior build); user reviews the design |
| P2 Live spikes | Only the rules the rule decision record marks **Live**, in a table with columns spike ID, rules, must hit, smallest case, read first. Usually two waves, exercised in a prior build, in one table with the wave in a column after the spike ID (the first column), or under sub-labels **P2a** and **P2b**: **P2a**, spikes a probe product can answer (pricing routes, surface), beside or before P3; **P2b**, spikes whose must-hits need the real catalog, model and prices (amend, cancel, renew), run on an org the loader fills after the pricing gate's standard-price goldens pass |
| P3 Catalog, then configuration | Data plans derived from the base build's own plans, with units of measure before any usage product (`usage-setup.md` steps 1 to 3); CML, with the context definition and tags its rules read, or waiting for P4's; its configuration test places a quote and so first needs price book entries `[inferred]` and the refresh newly loaded products need ([build-order.md](../references/build-order.md)), or waits for P4; the route prerequisites of every P2a spike that touches them; the first loader (SKILL.md step 7) |
| P4 Pricing and cost | Price books, adjustments, the context definition, mappings and tags, procedure changes, cost wiring; the stage 6 items the source shows on the quote (estimated tax, usage rates) or that its lines' billing cadence needs (treatments for a cadence other than the pricing term, or for milestones), with their prerequisites, per [build-order.md](../references/build-order.md), or a decision that leaves them out of the P4 goldens. The gate prices only after the decision tables it reads are fresh (`decision-tables` Quick Rule 1) |
| P5 Negotiation, approvals, runtime surface | Quote rounds, approvals, Transaction Line Editor configuration; quote and order documents where the source produces them (`document-generation`); contract documents are built with contract setup in P6 |
| P6 Lifecycle, billing and fulfillment | Order, activate, amend, swap, cancel, renew; billing frequency, treatments and payment terms on the order; where the source shows invoices, tax or payments, the invoice runs and their read-backs, and the tax engine, tax policies and treatments, and legal entity P4 didn't build (`billing-operations` → `tax.md`; `billing-payments` → `accounting.md`); where it meters anything, the usage setup and rating P4 didn't build (`usage-consumption` → `usage-setup.md` steps 4 to 10, and step 11 after activation; `rate-management`); where it creates contracts, contract setup (`salesforce-contracts`); fulfillment, with its composition (lines, steps, dependencies) gated apart from its execution. Load and read back the fulfillment configuration before the first order of any chain whose fulfillment a gate counts: a submitted plan doesn't pick up later configuration, and a lifecycle order's fulfillment actions depend on what its earlier orders created (`dro-plans` → `authoring-and-deployment.md`). Read the order-activation prerequisites the domain skills record before the first order (`dro-plans` → `examples-and-grounding.md`, Recheck; for lifecycle orders, `rlm-business-apis` → `backdated-asset-lifecycle.md` and `asset-lifecycle-changes` → `verification.md`). Name how each gate and spike completes manual steps: in the plan, as Help documents, or the undocumented update of the step record, measured on one org and only for a test org, never a live order (`dro-plans` → `examples-and-grounding.md`, Recheck; `updates-and-runtime.md`, Dependency across order items); record that route as a decision, since `dro-plans` (Supported Runtime Actions) lists only the plan UI |
| P7 Pack and fresh-org load | Every gate in one run on a new org, with the loader extended since P3; reload changes nothing |
| P8 Walkthrough and sign-off | Independent verifier, then the user |
| P9 Promotion | Public repo through a pull request, if chosen; its own approval |

## 6. Session orchestration

The table and rules from [session-orchestration.md](../references/session-orchestration.md).

## 7. Evidence log

| Date | Phase | Check | Result | Notes |
|---|---|---|---|---|

Start it with the source read, and the coverage sweep with its counts. What the build
finds goes here and in the verification ledger ([SKILL.md](../SKILL.md) step 9). The
sections above are revised to as-built, each change citing its ledger ID, while
`plan-as-approved.md` keeps what was planned.

## 8. Risks

Include known platform behaviors that touch this build, with their workaround and
the condition for revisiting them.

## 9. Skills used, by phase

A matrix with skills as rows and phases as columns: ● used, ○ only if needed.

## 10. Gaps worth turning into skills

| Proposed skill | Gap today | Content from this build | After phase |
|---|---|---|---|

Then list **extensions to existing skills** separately.

## Self-review checklist

- [ ] No placeholder text, "TBD" or empty required section.
- [ ] Every number traces to the source, and calculated ones passed formula parity.
- [ ] Every worked example was run through every rule (cross-rule parity), and each
  violation is a decision.
- [ ] Lifecycle examples run in date order with rules on, or the order is a decision.
- [ ] Each register row states one testable behavior; a row that holds two is split
  before mapping, so neither drops out.
- [ ] Rule IDs and counts agree across the register, the decision record and the
  golden tests.
- [ ] Every rule in the source appears in the mapping, or is listed as out of scope by
  decision (in a table with no "decided by" column, or in the register: the ledger reads
  every table with a first column starting "Rule" and a "Decided by" column as rules).
- [ ] Every area has a knowledge-source row; every live spike has a must-hit value
  and the skills and articles to read first.
- [ ] Every skill, sub-file and snapshot article named exists.
- [ ] Every script the plan cites lives in the pack or the repo, not in a scratch or
  temporary folder.
- [ ] Where the source tabulates fulfillment steps, every column (for example who, step
  kind, at-risk window, point of no return, start date, scope, count) is mapped or decided
  ([concept-map.md](../references/concept-map.md), Order fulfillment), and where a later order must
  act on an item an earlier order created, its scope is a recorded decision
  ([prediction-checks.md](../references/prediction-checks.md) check 16).
- [ ] Every [acceptance-chain.md](../references/acceptance-chain.md) step the source needs cites its rule IDs and
  golden ids (except the build checks, steps 0, 1 and 15), every rule ID in the register maps to a
  chain step, each step the source or a recorded decision excludes is marked not applicable, citing
  which, every step the source is silent on (other than the build checks, which always apply) has a
  recorded scope decision, and the phase order follows [build-order.md](../references/build-order.md) or records
  why not.
- [ ] Every row of the rule decision record names its fallback, or says why none is
  needed; list any row that doesn't.
- [ ] Every rule that rejects or warns has its message in the plan.
- [ ] Goldens on platform-enforced behavior assert where the platform enforces it.
- [ ] Every spike that chooses a route lists each route's prerequisites
  ([SKILL.md](../SKILL.md) step 6), and the dependency line shows the phase that waits for it.
- [ ] Every spike's must-hit is the source's value (through a stated mapping where the platform
  measures differently, or a decision), with the fallback if native misses it; none lists guessed
  platform outcomes ([prediction-checks.md](../references/prediction-checks.md) check 3).
- [ ] Every structure was run against every lifecycle change in the source, and every
  recommendation names its mechanism (prediction-checks.md checks 5 and 6).
- [ ] Every native guard names where it is enforced and on which paths
  (prediction-checks.md check 7).
- [ ] Every golden an open decision affects carries both values and the decision ID.
- [ ] The extraction section gives the converter only the design model and goldens,
  and lists its acceptance tests.
- [ ] Decisions don't contradict each other or the mapping.
- [ ] Gates name the org they run on.
- [ ] Public and private boundaries match the hosting decision.
