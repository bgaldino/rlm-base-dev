# Front Matter: Discovery, Index and Org Needs Metadata

Read this before writing or changing any front matter key of a `SKILL.md`, choosing a skill's
doors, or adding an org need. It has an example of each block, what every key accepts, and what
the generator refuses. The short form is in [`SKILL.md`](../SKILL.md#discovery-metadata); this
text moved from there.

## Discovery metadata

Every top-level `SKILL.md` must start with YAML frontmatter containing `name`
and `description`, following the [Agent Skills specification](https://agentskills.io/specification):

```yaml
---
name: skill-name
description: >-
  Describe the capability and when an agent should select this skill.
---
```

- **`name`**: match the parent directory exactly; use 1–64 lowercase letters,
  digits, or hyphens, with no leading, trailing, or consecutive hyphens.
- **`description`**: a non-empty string of at most 1,024 characters. Describe
  both the capability and concrete task triggers. Distinguish adjacent skills
  where their scopes overlap; keep detailed procedures in the body.
  **Put what sets the skill apart in the first 90 characters**, in the words a user
  would use: a client with many skills installed may cut the rest, "Use when" included.
  Don't spend them on "Revenue Cloud" or a list of verbs. Keep the other trigger words
  after them: where the full text is shown, dropping them sends requests to the wrong skill.
  Apply this when you write or edit a description; older ones need no sweep.
- The stdlib-only repository gate accepts plain or quoted single-line strings
  and folded/literal blocks (`>`, `>-`, `|`, `|-`, with `+` also accepted).
  Use JSON-compatible double quotes or YAML single quotes; use a block for
  multiline text; folded blocks use one uniformly indented paragraph, and literal
  blocks support paragraph breaks. Required discovery fields must be unique top-level keys.
  Other YAML types, aliases and complex scalar syntax are outside this portable
  subset. This is a repository authoring constraint, not the full YAML specification.
- Preserve existing skill names and directories when adding metadata. Put
  frontmatter on the entry point; reference sub-files do not need it.
- Frontmatter enables metadata-based discovery in compatible tools. It does
  not replace the indexes and manifest or configure native discovery
  paths for every agent.

## Index metadata

The `AGENTS.md` Skill Index and the router in `skills/README.md` are
generated from a `metadata` map in each top-level `SKILL.md`'s frontmatter, after
`name` and `description`:

```yaml
metadata:
  area: transactions
  title: "Quote Negotiation Rounds"
  router: "Model **negotiation or bid rounds** as quote versions: ..."
  min_door: "knowledge"
  full_doors: "workstation"
  index_note: "Python tasks: `cci-orchestration/references/custom-task-authoring.md`"
  version: "1.0.0"
  writes_org: "true"
  org_needs: "usage-tools,qb-catalog"
```

- **`area`**: the router section: `knowledge`, `configuration`, `transactions`,
  `builds`, `enablement`, `maintenance` or `integrations`.
- **`title`**: the skill's display name in the router.
- **`router`**: the "I need to..." cell; markdown allowed. Name a sub-file as a
  code span, not a link.
- **`min_door`**: what a person needs to read the skill and plan from it, one of the
  four doors: `knowledge` (these skill files), `mcp` (a Salesforce MCP Server
  connector on a prepared org), `workstation` (the `sf` CLI or Python, and the
  repository files a step names (plugin or clone)) or `build` (a full clone with the
  build toolchain (the `toolchain` skill)).
- **`full_doors`**: the doors the skill works fully in, comma-separated with no
  spaces and on one line (`"workstation,mcp"`). `build` implies `workstation`,
  so never list both; nothing implies `mcp`. `min_door` may not rank above every
  entry (`knowledge` < `mcp` = `workstation` < `build`), and unless it is `knowledge`
  it must be a door the list opens (`build` opens `workstation`; `mcp` and
  `workstation` are separate routes, so `min_door: workstation` with
  `full_doors: "mcp"` is refused). `knowledge` stands alone:
  never list it with another door. The router's *Needs* column shows
  `min_door → full_doors`, or the one door when they are equal. The Needs line joins
  several full doors with " or " in the order `full_doors` lists them, so list them in
  the order to read them.
- **Choosing doors**: `python scripts/ai/propose_skill_doors.py` prints a first-pass
  `full_doors` for every skill from the commands it names; read the skill and correct
  it. `full_doors` is `build` when any step needs `cci`, the build harness or another
  build-only tool with no stated alternative; `workstation` when every such step has a
  stated non-`cci` alternative, or the skill needs only `sf`, Python or repository
  files; `knowledge` when it needs none of them. A step that tells the reader to follow
  a `build` skill (such as `doc-consistency`) or to run `scripts/ai/pr_gate.py` is itself
  a build step: label it `build` unless the step names an alternative. A "see also"
  pointer that is not a step does not count. `min_door` is what a person needs to
  read the skill and plan from it: usually `knowledge`, raised to `workstation` when the
  skill is a procedure over a script toolkit or a private repository and has nothing to
  plan without them, and to `build` when it is about running builds. Add `mcp` only with
  a dated measurement (`mcp_measured`). Labels never overstate.
- **`mcp_measured`**: `"YYYY-MM-DD"`, required when `full_doors` lists `mcp`: the
  date of the live check that showed the skill works through the MCP Server.
  Omit it otherwise: the generator refuses it on a skill with no `mcp` door. It copies
  the date into the skill's manifest entry.
- **`index_note`** (optional): a parenthetical after the skill's name in the
  `AGENTS.md` list.
- **`version`**: `"MAJOR.MINOR.PATCH"`, required when the skill's manifest entry
  has a non-empty `consumed_by_pmos`. The generator copies it into the manifest
  entry. Bump MINOR when the guidance changes in substance, MAJOR when you remove
  or rename something a consumer may rely on, PATCH for fixes. The bump is your
  call; no check enforces it.
- **`writes_org`** (optional): `"true"` when the skill guides writes to an org; it
  then needs an `### Org read-back` under Validation Checks (see
  [Validation Checks and the org read-back](org-read-back.md#validation-checks-and-the-org-read-back)).
  Omit it for a skill that only reads, plans or edits local files; there is no
  `"false"`. The generator checks it (see the section linked above) but does not copy
  it into the indexes or the manifest.
- **`destructive`** (optional): `"true"`, beside `writes_org`, when a script of the skill deletes data in an
  org or overwrites data that cannot be restored. The DO NOT section then names that script. The generator
  checks the value; `check_script_contract.py` checks that both are there for a script that says it deletes.
  The key comes with the script: add it in the PR that moves the script into the skill, not before. The lint
  reads only Python, so for an Apex script that deletes, add it by hand.
- **`org_needs`** (required beside `writes_org`, optional elsewhere): what an org must already
  hold before the skill's commands and scripts run: need ids from `config/org_needs.json`, comma-separated with no spaces, or
  `"none"`, which stands alone. See [Org needs](#org-needs).
- Quote `title`, `router`, `min_door`, `full_doors`, `mcp_measured`, `index_note`,
  `version`, `writes_org`, `destructive` and `org_needs` with double quotes, each on one line, escaping only `"` and `\` (as `\"` and `\\`); `area` may
  be plain.

The generator also keeps a **Needs** line in each `SKILL.md`, between
`<!-- BEGIN GENERATED: needs -->` and `<!-- END GENERATED: needs -->` on the lines
after the first `# ` heading. It inserts the region when absent and rewrites it
from `min_door` and `full_doors`. When a command on a page of the skill names the repository root
as `<skill_dir>/../..` (in double quotes), the line says so. Never edit between the markers. A skill with no
`# ` heading, or with only one marker, is refused. `version`, `min_door`, `full_doors`, and
`mcp_measured` and `org_needs` (when set) are also copied into the skill's manifest entry.

`python scripts/ai/generate_skill_manifest.py` rewrites both indexes, the
per-skill Needs lines and org needs files, and the manifest; `--check`, and `skill_manifest.py --check`
in the PR gate, fail when any of them is stale. The router sorts by `title`, the `AGENTS.md` list by id.

## Org needs

Doors say what the workstation must have; `org_needs` says what the org must already hold.
Something is a need when both are true:

1. A command or script of the skill reads or calls it. A prose example is not a need. Nor is
   a component that metadata the skill deploys refers to, when no command of the skill reads
   or calls it: say once, beside the deploy, what the org must hold first.
2. No step of the skill creates it on the org the skill is used against. A step that runs only
   inside a full build, or only when a build flag is on, does not count as creating it. Nor
   does a step of the build that the skill names as the way to get the thing, when the
   skill's other commands assume the thing is already there. A skill that is itself the full
   build, with no command meant for an org it did not build, does create what that build
   deploys: what its read-back reads afterwards is the build's result, not a need.

A platform license or feature the skill is about is a need when one query can show it. Applied
state (an overlay applied, a job patched, a procedure active) and a setting no query shows stay
in the skill's own steps. Keep a need coarse: about one per part of a build that skills lean on,
with one to three things to look for. It is a spot check that the part is there, not a list of
its contents. `"none"` says you read the skill for this and found nothing; no key says nobody
has looked. The generator refuses a skill with `writes_org: "true"` and no key. No skill is
let off: `ORG_NEEDS_NOT_DECLARED_YET` in `generate_skill_manifest.py` is empty; add none. It checks the key, not the prose: a misspelled `writes-org` is an unrelated key to it, and passes unless the skill also has an Org read-back.
A skill that only reads an org (no `writes_org`) may declare the key too, by the same two
rules. Most such skills run nothing against an org and need not.

Three kinds of case come up that the two rules do not settle on their own. They are
judgments. When you cannot tell which kind a case is, say so in the pull request and have it
decided there. Do not write `"none"` to get past the generator: it says that you looked.

- **A feature the skill is about.** A license or feature the skill is about is a need when
  one query can show it, whether or not a step of the skill checks for it. A skill about
  Billing needs the Billing license: without it the skill's queries fail. Declare one need
  per feature, shared by the skills about it. This does not reach a license of Revenue Cloud itself
  (below).
- **A default that a flag overrides, and a helper the skill does not depend on.** Neither
  is a need. A script whose default names a sample product or one of this repository's
  components, and takes a flag that names another, works on any org once the flag is passed.
  A helper that a sub-file offers as one way to get something to test with, or to check a
  result, is not something the skill's own steps depend on. In both cases say, where the
  command is given, what it assumes and which flag changes it. An input the reader would have
  to rewrite is not a flag: the scenario files of `txn-data-harness` name sample products,
  and that is a need.
- **Named variants.** A skill whose named plans, tasks, recipes or API domains each lean on a
  different optional bundle or feature declares what the skill as a whole needs, which is
  often `"none"`, and says, where it names a variant, what that variant needs. A need is one
  spot check for the whole skill, not one per variant.

Revenue Cloud itself is never declared, with the one exception named below, which is an
object and not a license. Every skill in this library is for a Revenue Cloud org, and a need
every skill shares tells a reader nothing. Revenue Cloud itself is this
core: the product catalog, pricing, the configurator, Transaction Management (the setting
behind quotes, orders and assets), Dynamic Revenue Orchestrator, creating a contract from a
quote or order, Context Service and Advanced Approvals. It is what an org has with the
Revenue Cloud Growth license or the Revenue Cloud Advanced license, the pair Help gives for a
pricing element [Help: ind.pricing_add_aggregate_price_element]. No skill declares a license
for a part of the core. A part of the core can still
need a setting turned on, which is applied state and stays in the skill's own steps. One
part of the core has a need all the same, and it is an object, never a license: scratch orgs
with the base feature and the orchestrator's switch on lacked the orchestrator's objects, so
those cannot be assumed on every org (`dro-plans` below, with what was measured). That is no
opening for licenses: a license for a part of the core is never declared, whatever turns out
to bring the objects. Rate
Management comes only with the Advanced license [Help: ind.rm_create_a_rate_card], so it is a
need. Whether any other part outside the core is licensed apart from Revenue Cloud is not
something this reference settles or a scratch org shows.
Where a part outside the core has a license of its own, that license is a need of the skills
about it when one query can show it (the first kind above). Every need declared so far is in
`config/org_needs.json`, and the table below gives the reason for most of them.

What is core comes from the list above, not from what a scratch org holds. A scratch org made with
the base feature `CoreCpq` alone lacks the Billing Advanced, Usage Management, Contracts AI
and Global Promotions Management licenses, for which the org definitions under `orgs/` name a
scratch feature each (`BillingAdvanced`, `UsageManagement`, `ContractsAI`,
`GlobalPromotionsMgmtBasic`), and the Collections and Recovery license
[Measured: 2026-12-27, 264, Developer scratch org with the base feature alone].
That same org holds 64 permission set licenses, among them the Billing, document generation
designer, OmniStudio, contract management and Data Processing Engine licenses and both rating
licenses
[Measured: 2026-12-27, 264, Developer scratch org with the base feature alone].

So such an org shows one thing only: whether a need's unmet side can be measured there. A
license it lacks can be read on both sides, there and on an org that holds it. A license it
holds can be read only as met: that
every scratch org holds a license is a fact about scratch orgs, and says nothing about
whether a Revenue Cloud org can be without it. For a need on such a license, record
`measured` from an org that holds it; this paragraph says the rest for all of them, so a pull
request need not. Before you declare a part outside the core that no need covers yet, read
such an org to learn which case it is.
[Open: on that org the objects `FulfillmentStepDefinition`, `UsageSummary`, `RateCard` and
`BillingSchedule` are absent too, although it holds the Fulfillment User, rating and Billing
licenses (`ApprovalSubmission`, of the core, is present). So a license that org
holds did not bring all of its part's objects, in three cases: the orchestrator, Billing
(only `LegalEntity`, `Invoice` and `CreditMemo` are there), and Rate Management (both rating
licenses held, `RateCard` absent). In each case the need therefore looks for an object,
with the license or, for the orchestrator, alone (the `dro-plans`, billing and
`rate-management` rows below). That org's
definition asked for the orchestration setting, which reads back true, and for no usage or
billing setting, and a setting left off can hide an object. So this does not show which
feature or setting brings those objects; for the first, the `dro-plans` row below says what
was ruled out. The document generation license, `DocumentTemplate` and, through
the Tooling API, `McpServerDefinition` are present without the scratch features `DocGen` and
`SalesforceHostedMCP`, so what those two add is not measured]
[Open: whether the `rate` command of `txn-data-harness` also needs Rate Management, which the harness reads no
object of]

Measure before you declare. Run each query of a new need on an org of the active release that
holds the thing, and on one that does not where such an org exists, and record the first in
`measured`. A platform thing no file here provides is always `measured` (the generator
refuses it otherwise). `derived` is for a need a folder or a scratch feature of this
repository provides when no org you can reach holds it yet; say why in the pull request.

| Skill | `org_needs` | Why |
|---|---|---|
| `usage-consumption` | `"qb-catalog,usage-tools,billing-license,usage-management-license,rate-management-license"` | Its asset builder and usage script name sample products, its orchestration calls an Apex class of an optional bundle or the flow, and it records, rates and validates usage on the rate card entries that its audit reads. `billing-license` is a need: its asset builder reads the active billing treatments and stops when the account's currency has none. Its backdated billing verifier, a named variant, posts invoices, which needs Billing too. `build-support` is left out: the skill names the decision table refresh in an example line, without a command |
| `txn-data-harness` | `"qb-catalog,usage-tools,billing-license,usage-management-license"` | Its scenario files name sample products, and its rating stage calls an Apex class from an optional bundle, which starts a flow. Its default run ends at a Posted invoice and first waits for the billing schedules that activation makes, and its settlement stages and standalone invoices are Billing too. One scenario uploads usage that the rating stage rates, so it needs the Usage Management license. The active tax treatment is not a need: its Active status is applied state, and the harness looks for it at the start and, when there is none, stops with instructions at the stage that ingests a Posted invoice |
| `promotions` | `"promotions-license"` | A license one query shows; its runbook checks the same license before the flow. The rule library is not a need: the skill's own on-demand flow creates it (rule 2) |
| `document-generation` | `"docgen-license,omnistudio-license,docgen-bundle"` | Two features the skill is about, and an optional bundle. Help asks for an OmniStudio license to use data mappers and a document generation license to generate [Help: ind.sf_contracts_permission_set_licenses_for_salesforce_contracts_]. Its read-back queries one permission set, which stands in for the bundle; the bundle's templates are not listed one by one. It is for template and data mapper work on an org already built: the flow that deploys the bundle is what provides it |
| `billing-operations`, `billing-payments`, `billing-setup` | `"billing-license"` | A feature the skill is about: their queries read Billing objects, which need the Billing license, and none of their commands checks for it first. Help names a Revenue Cloud Billing license of its own; no scratch feature here is named for it. The need looks for the license and for one billing setup object, `BillingPolicy`: two scratch orgs with the base feature hold the license and have none of the billing setup objects (policies, treatments, payment terms, schedules), so the license alone would read as met where queries these skills give are refused (the first of `billing-setup`, the billing schedule queries of `billing-operations`); an org this repository built has both [Measured: 2026-12-28, 264, two Developer scratch orgs and one Enterprise scratch org, as an admin user]. No one object is read by every skill that carries the need; `BillingPolicy` is what the first query of `billing-setup` reads, and the other billing setup objects were absent and present with it. [Open: what brings the objects. This repository's org definitions, the template ones under `orgs/tfid/` apart, request the scratch feature `BillingAdvanced` and `billingSettings.enableBillingSetup`, and its settings deploy under `unpackaged/pre/2_settings` turns that setting on; those two orgs were asked for neither. Not isolated] |
| `collections` | `"billing-license,billing-advanced-license,collections-bundle"` | The same Billing need, the Billing Advanced license its specialist permission needs, and the flows and permission set of an optional bundle. The flow that deploys the bundle runs only when its build flag is on, so it does not count as the skill creating it (rule 2). The Collections and Recovery license is not declared: the skill says the product of that name is a different one, and no command of the skill reads anything of it. The managed Billing specialist set is under the Billing Advanced license [Measured: 2026-12-28, 264, Enterprise scratch org]. [Open: whether `CollectionPlan` exists on an org that holds the Billing Advanced license without the Collections and Recovery license. An org with the base feature alone lacks both licenses and the object, a built org holds all three, and no org read so far holds one license without the other] |
| `expression-sets`, `pricing-debug` | `"none"` | A default that flags override: the headless pricing script looks up this repository's sales transaction context definition and its quote mapping unless given others. The sentence beside the command says so |
| `rlm-business-apis` | `"none"` | A helper in a sub-file: a verifier that assumes the qb sample catalog, and says so. The skill is also a reference for nine API domains, several on a feature of their own: named variants |
| `sfdmu-data-plans` | `"none"` | Named variants: it loads whichever plan the reader names, and some plans carry custom fields of an optional bundle. Its plan dependency graph names the bundle beside each qb plan that does |
| `schema-validation`, `implementation-planning` | `"none"` | Read-only skills whose scripts read an org and report what it holds. Nothing has to be there first: an object the org lacks, or a section that cannot be read, is a result. Which org a schema baseline should come from (a fresh build) is the skill's own rule, and no query shows it |
| `headless-org-operations`, `overlay-pack`, `pricing-wiring` | `"build-support"` | Each runs, as a step, the decision table freshness check or the bulk refresh, which call an Apex class and a flow from the bundle that every build of this repository deploys. No step of these skills deploys the bundle, and an org this repository did not build has neither. `overlay-pack` starts its run-through with a base build, but its loader takes any org, so the skill is not the full build itself (rule 2) |
| `rate-management` | `"rate-management-license,usage-management-license,build-support"` | A feature the skill is about: its own two licenses, which each scratch org read holds, and one rating object, `RateCard`, the parent of the entries its queries read. Two scratch orgs with the base feature hold both licenses and none of the six rating objects read (rate cards, their entries, the price book link, the frequency policy and the two adjustment objects), while an org this repository built has them [Measured: 2026-12-28, 264, two Developer scratch orgs and one Enterprise scratch org, as an admin user]. [Open: what brings the rating objects]. It also declares the Usage Management license, because Help enables Rate Management after Usage Management, in its settings. It also runs the freshness check in its read-back. [Open: whether Rate Management can be enabled without the Usage Management license] |
| `pricing-setup` | `"none"` | A helper the skill does not depend on: the skill is for any org, and one command of its discovery block and one of a sub-file run the freshness check. The note beside each says it works only on an org this repository built |
| `salesforce-contracts` | `"contracts-license"` | A feature the skill is about: contract lifecycle and clause work, which Help puts under two permission set licenses, Contract Lifecycle Management User and Clause Management User [Help: ind.sf_contracts_permission_set_licenses_for_salesforce_contracts_]. The need looks for both. Every scratch org holds them, so only the met side is measured (above). The sample data and clause sets are not needs: the load tasks the skill names are its own steps (rule 2). The Contracts AI license, which an org with the base feature alone lacks, is not declared: no command of the skill uses that feature |
| `odt-authoring` | `"omnistudio-license"` | A feature the skill is about: data mappers, which Help puts under the OmniStudio licenses [Help: ind.sf_contracts_permission_set_licenses_for_salesforce_contracts_]. Its commands read and write `OmniDataTransform` records, and one posts to the OmniStudio data mapper endpoint. The document generation license is not its need: the skill is for mapper work apart from templates, and `document-generation` declares that license. The mapper names in its commands are arguments, not needs |
| `advanced-approvals` | `"approvals-bundle"` | Its headless test submits through an Apex class and a flow of an optional bundle, and that route needs the class access the bundle's permission set grants. The skill also names what deploys the bundle: the flow `prepare_approvals`, whose every step is gated on a build flag, and the task `deploy_post_approvals`, which has no gate when run alone. Those are the build's steps, which the skill reads back and offers for an org that lacks the bundle. Its own commands assume the bundle is there, so this does not count as the skill creating it (rule 2), as for `collections`. The pricing overlay that writes the approval level and the context plan that maps its fields are applied state, left to the skill's own steps. Advanced Approvals itself is part of the core, so no license is declared for it. What an org needs is its settings turned on, which is applied state; the skill's notes name those settings |
| `repo-integration`, `transaction-line-editor` | `"none"` | Their page deploy sends pages, layouts, profiles and applications that refer to fields and components of the core metadata, the build-support bundle and feature bundles, and to platform objects. No command of either skill reads or calls those, so they are not needs (rule 1); one sentence beside the deploy says what the org must hold first. Their other commands read an org's pages or a context definition the reader names, and need nothing to be there. On an org with the base feature alone, a check-only deploy of the 28 assembled base pages refused 19 and passed 9, and the errors name what is missing, for instance "The object type you specified UsageSummary is invalid" [Measured: 2026-12-28, 264, Developer scratch org with the base feature alone, check-only deploy] |
| `pricing-procedures` | `"none"` | Named variants and a default. Its main commands list, describe and trace whichever procedure the reader names. Two recipes in a sub-file lean on an org this repository built, and the sentence beside each says so: the task that redeploys the tracked procedures resolves sample price adjustment schedules and decision tables by name, and the Revenue Settings task sets this repository's rating procedure and order flow unless its options name others. No pricing license is declared: pricing is part of the core (above) |
| `pde-org-build` | `"none"` | The skill is the full build: it creates the org and has no command for an org it did not build, so it creates what its read-back reads (rule 2). The build stamp, the readiness wait and the decision table freshness check all read what that build has just deployed |
| `product-catalog-loading`, `troubleshooting` | `"build-support"` | The first waits, in a Quick Rule and in its read-back, with the readiness task, which calls the bundle's Apex class. The second reads the build stamp in its first diagnostic and runs the freshness check and the readiness wait in sub-files. Neither deploys the bundle, and a build that stopped before the step that deploys it has none |
| `quote-negotiation-rounds`, `ramped-quotes` | `"none"` | Their commands place, clone and query quotes, orders and assets with the reader's ids. A script `ramped-quotes` names is written for an org this repository built with the qb sample data, and the sentence beside it says what it assumes; the skill names it as a helper and never runs it as a step, which is why it declares nothing for it while `renewal-asset-creation`, whose step that script is, does (below). The approval query of `quote-negotiation-rounds` reads Advanced Approvals, which is part of the core |
| `asset-lifecycle-changes` | `"none"` | Named variants. Its lifecycle commands work on any assets. Two checks in its verification lean on this repository's build, and the sentence beside each says so: one query reads a field of the constraints bundle, which matters only for a configured product that will be amended again and is refused where the field is missing [Measured: 2026-12-28, 264, Developer scratch org with the base feature alone]; and the refresh it waits for is queued by this repository's order-activation flow, with a headless Stale check that calls the build-support class, while the wait itself is a plain query that works on any org |
| `dro-plans` | `"dro-objects"` | A part of the core whose objects an org can lack, so the need looks for the object the skill's first describe reads, not a license: no skill declares one for a part of the core. On two scratch orgs with the base feature and the main switch on, all five objects were missing, although both hold the Fulfillment User license; one of the two also had `ActionableEventOrchestration` and six of the seven switches on (all but bulk deque). An org this repository built has the objects [Measured: 2026-12-28, 264, two Developer scratch orgs and one Enterprise scratch org, as an admin user]. [Open: what brings the objects. If it is a setting, this need becomes applied state and goes; whatever it is, no license is declared for it]. The fallout and jeopardy tables are not needs: they matter only when fallout or jeopardy is in scope, and the skill's own settings checklist creates them (rule 2) |
| `renewal-asset-creation` | `"billing-license"` | Its own step is a builder that stops without an Active billing treatment whatever the reader passes, and billing treatments need Billing, which is outside the core. The skill is not about Billing; it declares the Billing need because its one building step reads a Billing object on every run. That a treatment is Active is applied state, as for `txn-data-harness`. The sample product is not a need: it is the default of an option. A sub-file says what else the builder assumes (multicurrency, a standard price book entry, a treatment named for the default billing timing, which the driver does not let the reader change) |
| `df-workshop-setup` | `"qb-catalog"` | Its replay resolves every line of the quote spec to a price book entry on the clone by SKU. The spec names the products of the org it was captured from (the tracked one names qb sample SKUs), and no step puts them on the clone. The capture itself and the accounts, contacts and opportunities the replay upserts are its own steps' work (rule 2) |
| `build-harness` | `"none"` | The skill is the full build (rule 2). One named variant is not: a run from a snapshot, whose last step calls the build-support class. Its source org is a harness build, and the sub-file for that variant names the task that deploys the bundle to a snapshot older than it |
| `cci-orchestration` | `"none"` | Named variants: it runs whichever task or flow the reader names against whatever org they give. Its one read of a bundle component is the build stamp, in the read-back of one named task, and the sentence beside that command says where the type comes from. `troubleshooting` reads the same stamp as its first diagnostic, the step every reader of it meets, which is why that one declares the bundle |
| `robot-testing` | `"none"` | Named variants: its end-to-end suites need an org this repository built with the sample catalog, a sample account and the utility bundle, and the Prerequisite column names that build beside them; its setup suites and its browser helper, the larger part of the skill, need none of that. It differs from `txn-data-harness`, where every run reads the sample products |
| `decision-tables` | `"build-support"` | Its own steps run the decision table freshness check (a Quick Rule, the wait before pricing and the read-back), which calls an Apex class of the bundle that every build of this repository deploys. Its list, describe and refresh scripts work on any org |
| `context-service` | `"none"` | Named variants: it works on whichever definition or plan the reader names. 7 of its 9 active plans map `RLM_` fields this repository deploys, and the sentence that names the plans says so |
| `mcp-integration` | `"none"` | Named variants: its two paths lean on different things, and the page says so for each. The Salesforce MCP Server path needs an org prepared for it (the Headless Toolkit, a registered agent, the server activated); the build path deploys its own client application, server and class, and its task stops with a message on an org that has no `McpServerDefinition`. That object is not declared for the build path either: no `look_for` type reads it, because it shows only through the Tooling API, and it does not show the feature, since an org without the scratch feature `SalesforceHostedMCP` has it too (the open note above) |
| `constraint-models` | `"none"` | Named variants and a default: it imports, activates and pushes whichever model the reader names, and the configurator is part of the core. The shipped models and the worked example need an org this repository built with their sample data; `scaffold` needs the context definition its spec names, and a sub-file says which one it takes without that key. The sharing rule for non-admin runtime users is not a need: no step of the skill depends on it |

Each id is defined once in `config/org_needs.json`, and only while a skill names it:

- `title` (what the block calls it), `source` (where it comes from, in words), `basis`
  (`measured` or `derived`) and, when measured, `measured`: the date, release and org shape.
- `look_for`: one or more of `apex_class`, `flow` (met when active), `permission_set`,
  `object`, `license`, `field` (`Object.Field`) and `record`
  (`{"sobject": "Product2", "where": {"StockKeepingUnit": "QB-DB"}}`: text fields only, met
  by one row or more).
- Each `look_for` item says where it comes from: `from`, a folder of this repository, which the
  generator checks for the matching file (for a record, a row of `<sobject>.csv`);
  `scratch_feature`, which it checks against the org definitions under `orgs/`; or neither, for
  a platform thing no file here provides, and then `basis` must be `measured`.
- Never a build flag. Which flags deploy a folder is in `cumulusci.yml`, and a hand-kept copy
  of that goes stale.

The generator writes the block to the skill's `references/org-needs.md`, whole, and one
**Org needs** line that points to it, inside the Needs region under the Needs line. That
line registers the file, so do not list it again among the skill's sub-files. The table
does not sit in the body, because it costs 1,000 characters or more and the pointer about 100.
Never edit the file or the line, and never write a `references/org-needs.md` of your own:
the generator refuses one it did not write, one in a skill that declares no need (delete it
when the key goes), and a `SKILL.md` that still holds an org needs marker. The block holds
each need's queries, what they return when the need is met, where the need comes from, and
what an agent does when one is not met: report it and let the person choose. It stands without
the registry, so it still works in a skills-only install. A skill with `"none"` or no key has
no file and no line.

In a clone or a plugin install, `scripts/report_org_needs.py` reads the same registry. `explain --need <id>`
or `--skill <id>` says what a need stands for, where it comes from and which build steps bring it, and reads
no org. `check --target-org <alias>` runs the queries, each need once, and sorts the skills by the answers;
without `--skill` or `--need` it covers every skill. It exits 1 when a need is not present or could not be
told, which is a result to report, as above, and no reason to deploy anything.

A met need shows the thing exists, not that the skill will work. Each of the seven query forms was run as an admin user [Measured: 2026-12-23,
264, Enterprise scratch org], and the row of a need whose basis is `derived` says its own
queries were not. On an org this repository did not build, the queries of the needs it lacks
return no row and no error
[Measured: 2026-12-27, 264, Developer scratch org with the base feature alone]. [Open: run a
block's queries as a user without admin permissions, and on a build without the optional
bundles]
