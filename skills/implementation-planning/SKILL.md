---
name: implementation-planning
description: >-
  Plan a Revenue Cloud implementation from a customer's commercial source (a
  quoting or costing spreadsheet, a price list export, a public web store, written
  policies, a PRD or an RFP) before anything is built. Covers intake questions, inventorying the
  source, mapping each concept to Revenue Cloud, deciding for each rule whether a repo skill, the
  release's Help and developer-guide snapshot, or a live org settles it, golden tests from the
  source's own worked examples, an end-to-end acceptance chain, decisions, a cross-domain build
  order, phases and gates, the skills each phase reads, parallel build sessions, skill gaps, and a
  ledger that measures the plan's predictions against what the build finds. Use the domain skills
  (pricing-setup, pricing-procedures, constraint-models, sfdmu-data-plans, and so on) to build what
  the plan describes.
metadata:
  area: enablement
  title: "Implementation Planning"
  router: "Plan a Revenue Cloud implementation from a customer's commercial source (quoting spreadsheet, price list, web store, policies, PRD): mapping, knowledge sources, golden tests, build order, acceptance chain, phases, sessions, prediction ledger"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "none"
---

# Implementation Planning — From a Commercial Source to a Revenue Cloud Build Plan

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

Use this skill when someone hands you a description of how they sell, such as a
spreadsheet, a store, a price list or a requirements document, and wants it modeled
in Revenue Cloud. The output is a **plan for review**, not a build. It states
what "done" means, how every rule maps to Revenue Cloud, which source of knowledge
decides it, the golden tests and how the work is split, in the
[plan template](assets/plan-template.md)'s order. Any agent that can read repository files can use it.

## Quick Rules

1. **Ask before you plan.** Purpose and success criteria first, one question at a
   time, then where the build lives and the rest of the [intake questions](#1-intake).
2. **Inventory the source completely before mapping it.** For a workbook: every tab,
   named range, data validation and formula, with its cached value. For a store: every
   product, option, price and "not available with" state. Map from the inventory,
   never from memory of the source.
3. **Decide each rule's knowledge source explicitly.** A repo skill or the
   `docs/salesforce/<release>/` snapshot settles it, its build gate does (a custom
   computation), or a live org must. Having no
   skill is a gap to record, not a reason for a live spike. Use the
   rule in [knowledge-sources.md](references/knowledge-sources.md): the per-area table holds the
   evidence, and the per-rule decision record holds each rule's decision.
4. **Spike live only what the repo can't answer:** a rule that meets one of the four
   triggers in `knowledge-sources.md`. Everything else is modeled directly and proved at its build gate.
5. **Golden tests come from the source's own worked examples.** Every expected value
   traces to a cell, a page or a sentence in the source. Recompute calculated values
   from inputs (formula parity), then run every worked example through every rule
   (cross-rule parity) before trusting them.
6. **Test past the first placement.** Reprice, order, amend and renew, and read
   attributes as well as prices. A price that is right once can still drift.
7. **Name the skills each phase reads, and the gaps.** A phase that needed knowledge no skill held becomes a proposed
   skill or extension.
8. **The plan is reviewed before anything is built.** Present it, stop, and wait for
   approval.
9. **Measure the build against a frozen copy of the approved plan.** The copy keeps
   the predictions; `plan.md` is revised to as-built, each change citing its ledger ID
   ([step 9](#9-measure-the-build-against-the-plan)).
10. **Run the prediction checks before you predict.** Each check in
    `prediction-checks.md` is a step whose omission modified or
    refuted a prior plan's prediction, or sharpens a guard that build showed too weak; check 16 applies
    guidance, not a measured miss.

## DO NOT

- **DO NOT** start building (data plans, CML, procedures, org changes) before the plan
  is approved.
- **DO NOT** call something in the source an inconsistency until you have read the
  source's own notes on it. Real inconsistencies become decisions, not silent choices. When a note states a rule and a
  formula breaks it, recommend the stated rule, and keep the formula's cached values only to check the extraction. When a
  stated rule breaks a worked example's stated outcome, follow a resolution the source states itself; otherwise recommend
  a reading that keeps both (of several, the one that also keeps the examples' stated reasons), and if none does, the
  stated rule. Unless the source resolves it, put the recommended and the literal reading to the source's owner with their
  numbers and the examples the literal one breaks, and don't adopt either before the owner answers
  ([in full](references/intake-and-inventory.md#when-the-source-contradicts-itself)).
- **DO NOT** put customer, brand or third-party commercial data in the public repo.
  Decide where the plan and data live (Quick Rule 1). A private plan may name real
  data; this skill and anything public may not.
- **DO NOT** assert Revenue Cloud behavior from memory. Cite the skill or the
  snapshot article that says it, or mark the rule for live verification. While a
  release is pre-GA, a live org is ground truth (`AGENTS.md`).
- **DO NOT** plan a header discount to stand in for line or product-line discounts without a live
  test: it was measured applying twice on a 264 org with an active procedure plan and `skipOrgSttPricing` on
  (`transaction-line-editor` → `runtime-behavior.md`).
- **DO NOT** run direct CCI commands from a git worktree. The harness supports
  linked worktrees. Use isolated builds for concurrency and separate orgs and file ownership.
  (`session-orchestration.md` Rule 2).
- **DO NOT** let a test pass on configuration with rules off. Place quotes with
  configuration rules on, and assert each rejection's own message.
- **DO NOT** assume a source's lifecycle examples can run in the order it lists them. Replay them as
  a dated sequence first. Whether a change dated before an existing later change is refused is open, so an example that
  depends on it is a live check; on a ramped asset it's refused either way (traced, and measured with a future
  renewal), and that case is a decision
  ([evidence](references/intake-and-inventory.md#lifecycle-examples-as-a-dated-sequence)).

## Entry Conditions

| Situation | Use this skill? | Instead / also |
|---|---|---|
| "Model this spreadsheet / store / price list in Revenue Cloud"; "write a build plan for this demo" with an external source | Yes | — |
| Revising a plan after review | Yes | Keep the decision log and evidence log intact |
| Modeling or building the catalog | No | `product-catalog-modeling`, then `product-catalog-loading` |
| Building pricing | No | `pricing-setup`, `pricing-procedures`, `pricing-wiring`, `expression-sets` |
| Building configuration rules, or sizing quantities from answers | No | `constraint-models` → `quantities-from-attributes.md` |
| Building the approval matrix | No | `advanced-approvals` |
| Bid rounds as quote versions | No | `quote-negotiation-rounds` |
| Billing frequency, treatments, milestones, payment terms | No | `billing-setup` |
| Invoices, tax; payments, credits, ledger | No | `billing-operations`; `billing-payments` |
| Usage products, rate cards, rating | No | `usage-consumption` → `usage-setup.md`, `rate-management` |
| Contracts and generated documents | No | `salesforce-contracts`; `document-generation`, `odt-authoring` |
| Order fulfillment | No | `dro-plans` |
| Amend, swap, cancel and renew rules and their numbers | No | `asset-lifecycle-changes` |
| Configuring the line editor | No | `transaction-line-editor` |
| "Does Revenue Cloud support X?" | No | `revenue-cloud-docs`, then a live check if pre-GA |
| A demo walkthrough for an existing build | No | `qb-demo-script` |

## Sub-files

- [plan-template.md](assets/plan-template.md): read when writing the plan. Section order, what each section must hold,
  and a self-review checklist.
- [intake-and-inventory.md](references/intake-and-inventory.md): read for steps 1 and 2: what each intake answer changes,
  what to list per source type, a source that contradicts itself, lifecycle examples as a dated sequence.
- [concept-map.md](references/concept-map.md): read when mapping. Common commercial concepts, the feature to try first,
  the skill that covers it, and rounding.
- [knowledge-sources.md](references/knowledge-sources.md): read when deciding which rules need a live org. The decision
  rule, the coverage sweep commands, and how to record the result.
- [org-truth-probe.md](references/org-truth-probe.md): read when running the read-only
  [`org_truth.py`](scripts/org_truth.py) (step 4).
- [prediction-checks.md](references/prediction-checks.md): read before writing decisions, the rule decision record,
  spikes and goldens. Checks a prior build showed the planner must run.
- [golden-tests.md](references/golden-tests.md): read when writing the golden tests.
- [phases-and-repeat.md](references/phases-and-repeat.md): read for steps 6 and 7: decisions, phases, route
  prerequisites, and the pack or flag that repeats the build.
- [build-order.md](references/build-order.md): read when ordering phases. The cross-domain prerequisite graph, each edge
  cited or tagged `[inferred]`, refresh triggers, and a cross-check against `prepare_rlm_org`.
- [acceptance-chain.md](references/acceptance-chain.md): read when writing the end-to-end goldens, quote to renewal.
- [session-orchestration.md](references/session-orchestration.md): read when the build is split across sessions. Orgs,
  file ownership, integration gates and session briefs.
- [measuring-the-build.md](references/measuring-the-build.md): read for step 9 and its ledger,
  [`ledger.py`](scripts/ledger.py), and to test a plan's predictions.
- [worked-examples.md](references/worked-examples.md): read to see a workbook and a store worked through.

## Workflow

### 1. Intake

Ask [the intake questions](references/intake-and-inventory.md#1-intake), one at a time, and record
each answer as a decision with its date. Skip any the request already answers, and say what you assumed instead. They
cover purpose, where the build lives, scope (billing stated per line is in scope even if the answer didn't name it), one
read or kept in sync, runtime surface, how quantities are derived and overridden, session split, accuracy or polish, and
who answers what the source *means*.

### 2. Inventory the source

- List what Quick Rule 2 names; for a document (PRD or RFP), every priced item, rule and example, with page and section.
  Record the source's identity (file name, revision, date and checksum, or capture dates).
  [The list per source type](references/intake-and-inventory.md#2-inventory-the-source) adds a workbook's hidden state
  and legend colors, and how to capture a store: read it first.
- **Number the rules.** A rule is one behavior the source states and that can be tested on its own. Use the source's own
  IDs, or give each one an ID. The register goes in the plan's section 3.0 (`plan-template.md`);
  everything after it refers to these IDs, so the counts agree.

### 3. Map each concept to Revenue Cloud

Use `concept-map.md`. For every concept, write the feature to try first
and the skill that covers it, and keep the source's own numbers next to it. Write down the
source's order of application and where it rounds, decide where the build rounds, and add a golden case off the
source's own examples that would show a rounding difference
([how](references/concept-map.md#order-of-application-and-rounding)).

### 4. Decide each rule's knowledge source

Use `knowledge-sources.md`. Run the coverage sweep, then apply the
decision rule. The plan gets both records of Quick Rule 3. A rule can carry two decisions, for example
**Repo** on a new sale and **Live (c)** on an amendment.

Rules that need a live org become spikes, each with the source value it must hit. Run
prediction checks 1–4 first: a measurement covers only the shape and route it measured.

**Read the org first.** Before a plan relies on what an org has, read it:
`python3 "<skill_dir>/scripts/org_truth.py" --target-org <sf_alias>`. The script only reads.
`<skill_dir>` is the absolute path of the folder that holds this `SKILL.md`.
`unreadable` is not "none", and it does not judge freshness or index readiness: run `check_decision_table_freshness` and
`check_search_index_readiness`. More: `org-truth-probe.md`.

### 5. Golden tests

Read [golden-tests.md](references/golden-tests.md): the sets per area, and how they line up with the acceptance chain.

### 6. Decisions, phases, sessions, skills

Write these in the template's order ([full text](references/phases-and-repeat.md#6-decisions-phases-sessions-skills)).
- **Decisions:** each one decided or recommended, with the alternative; recommendations and fallbacks checked against
  the Quick Rules of the domain skills they touch. A decision that depends on a marker or flag names what sets it, on every path that creates the
  record. Run prediction checks 5–8.
- **Phases:** each with a gate and its skills, ordered by `build-order.md`. Record each
  `[inferred]` or unstated edge the order relies on as a decision.
- **Route prerequisites:** a spike that chooses between routes lists what each needs from the catalog and the model; the
  catalog phase waits for it or builds them all, and the dependency line shows that edge.
- **Sessions, skills and gaps:** `session-orchestration.md`, a phase-by-skill matrix, and each gap proposed as a skill
  or extension, drafted after the phase
  that exercises it, so it holds measured facts.

### 7. How the build repeats

Decide how the finished build is loaded again on a new org, and write it into the
plan. Read [the full text](references/phases-and-repeat.md#7-how-the-build-repeats) before planning the loader.
- **Overlay pack (private first):** one folder outside the public tree with the build's data plans, constraint models,
  procedure overlays, metadata and a manifest. The repo ships no pack format or
  loader: plan them as build work, to the contract in [overlay-pack](../overlay-pack/SKILL.md). **Write the loader at
  the end of the catalog phase and extend it at each later gate.** After every deploy, query the org for the
  components.
- **Feature flag (public):** the same content in the repo, behind a flag (`repo-integration`, `cci-orchestration`).
- **Flow or task only:** when the build is small enough to live in one task.

### 8. Review

Run the self-review in `plan-template.md`, present the plan with its
open decisions, and stop for approval. Record review changes as a revision with its
date, not by rewriting history.

When the build also measures how well the plan predicted it, review in three steps: blind generation, an independent
audit, and edits on a copy, with the blind plan kept unchanged
([how](references/measuring-the-build.md#reviewing-a-plan-that-will-be-measured)).

### 9. Measure the build against the plan

Keep a verification ledger with `ledger.py`, run from the
plan's folder. Read [the ledger rules](references/measuring-the-build.md#the-verification-ledger) first, and to score
a later blind
regeneration.
- **Freeze the plan at approval.** Copy it to `plan-as-approved.md` and commit the copy; `init --plan` reads that copy.
- Each row gets an origin and an outcome (`affirmed`, `modified`, `refuted`, `inconclusive`) with its evidence.
- Findings never go into `plan-as-approved.md`, so the predictions stay measurable. A refuted skill claim is fixed in
  that skill (`knowledge-sources.md` → After the build).

## Examples

**Example 1 — a pricing workbook** ([1 and 2 in full](references/worked-examples.md)).
- **Mapping:** bundles → configurable bundles with component groups; options → attributes or components; tiers → volume
  and tier discounts.
- **Knowledge sources:** sweep each area; don't carry a decision over from another plan or release.
- **Golden tests:** the calculator's lines and totals, once the parity check recomputes them, and every tier boundary.

**Example 2 — a public web store**.
- **Mapping:** one configurable root per model plus a root per preset; options as attributes with attribute-based price;
  service plans as bundle components with their own selling models, unless a plan must be renewed alone, or is
  required or evergreen and must be canceled alone (then it is its own line);
  option exclusions and dependencies as CML.
- **Golden tests:** every preset price, sample custom configurations, and allowed and disallowed options through the
  configure API with rules on.

**Example 3 — routing.** "Add volume tiers to the existing price book" is not this skill:
use `pricing-setup` and `pricing-procedures`. "We have a costing spreadsheet; can Revenue
Cloud do this?" is this skill, starting with the intake questions.

## Validation Checks

Before presenting the plan:

- Every skill named in the plan exists (this one may still be on an unmerged branch). Run from the Foundations repo
  root with `PLAN` set to the plan's path (it may be in a private repo). The first
  command lists every hyphenated name in backticks that is not a skill, to check by hand (single-word names by eye);
  the second lists
  every `.md` file named: look up the skill of any printed without one, then check it with `ls`.

  ```bash
  PLAN=<path to plan.md>; test -f "$PLAN" || echo "no plan at $PLAN"
  for s in $(grep -oE '`[a-z0-9]+(-[a-z0-9]+)+`' "$PLAN" | tr -d '`' | sort -u); do
    [ -f "skills/$s/SKILL.md" ] || echo "not a skill: $s"; done
  grep -oE '`[a-z0-9-]+` → `[^`]+\.md`|`[^` ]+\.md`|\]\([^)]+\.md\)' "$PLAN" | sort -u
  ```

- Every sub-file named exists under its skill.
- Every script the plan cites lives in the pack or the repo, never in a scratch or
  temporary folder: those paths are gone by the time someone re-runs the check.
- Every snapshot article cited exists under `docs/salesforce/<release>/`.
- Every golden value cites its place in the source, and both the formula and the
  cross-rule parity checks passed.
- Rule IDs and counts agree across the register, the rule decision record and the
  golden tests.
- Every area has a knowledge-source row, and every live spike has a value it must hit.
- Each prediction check that applies ran, and its result is in the decision, rule row, spike or golden it touches.
- Every decision is marked decided (with a date) or recommended (with the alternative).
- Nothing in a public file names customer, brand or third-party commercial data.
- The plan's self-review checklist (`plan-template.md`) passes.
