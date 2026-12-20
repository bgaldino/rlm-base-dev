# Attendee cheat sheet (one page, print or keep open)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Skill catalog](../../../.cursor/skills/README.md)

## The prompt shape

```text
Outcome: <what you want to know or produce>
Skill:   use the <name> skill (<sub-file>.md if you know it)
Scope:   read only; do not change an org or any file
Proof:   cite the files you used, tag each claim, mark anything inferred
```

Then verify in the org. If the answer and the org disagree, the org wins: note it for
the roadmap session.

## Claim tags

| Tag | Means | Trust it as |
|---|---|---|
| `[Help: <article>]` | From the checked-in Salesforce Help snapshot | Documented; a pre-GA release can still differ |
| `[Repo: <path>]` | From this repository's data, metadata or code | What the build loads; check the org has it |
| `[Measured: <date>]` | Observed on an org | True on that org and release |
| `[Platform behaviour, traced]` | Read from platform behaviour, not run | Strong, not proven |
| `[inferred]` | Reasoned | A hypothesis: verify before you rely on it |

No tags? Ask "what is each claim based on, and which are inferred?"

## Habits

- Read only first. Say explicitly when an assistant may change your org.
- Read every command an agent proposes before it runs.
- One refresh, then wait. Decision table refreshes and the catalog index run in the
  background; pressing again does not make them faster.
- Pasting skills into a chat? Paste what the assistant asks for next. An answer that
  cites a file you did not paste is `[inferred]`.
- No approved assistant? Pair up or predict from the files linked in the
  [skills intro](session-skills-library-intro.md) and check the result yourself.
- Read only unless the exercise names a write. Run one SOQL statement at a time.
- Never paste customer data, credentials or a customer's commercial source.

## Same evidence, two paths

- **Browser/UI** (needs only the skill files, `knowledge`): paste the skill and its
  named files, or let an agent with the skills installed find them; do the permitted
  steps, and record IDs from Salesforce.
- **Connected agent** (needs the Salesforce CLI signed in to your training org, Python and
  the repository's files from a plugin install or a clone, `workstation`): ask for a
  read-only plan first; approve the exact org,
  account, SKU, count and stop stage. Inspect the specific run manifest and open
  its records. See the [one-quote recipe](README.md#plan-and-run-a-harness-fixture).
- **Either path:** write down what you predicted, the Salesforce ID you checked,
  what happened and why it differs. A harness manifest is not a substitute for
  checking live records. Never post an invoice or skip a human approval.
- **Not sure what your setup can run?** Ask your agent to use the
  [`setup-tiers`](../../../.cursor/skills/setup-tiers/SKILL.md) skill. You can start with
  no clone and no build tools; each skill's Needs line says what its steps ask for.

## Where things are in the org

| To see | Go to |
|---|---|
| Decision table status, refresh | Home → Decision Tables |
| Catalog index build | Home → Catalog Index |
| Products, bundles, components | App Launcher → Products |
| Pricing procedure the org runs | Setup → Revenue Settings |
| Pricing procedures, decision tables, context definitions | Setup → search the name |
| Run a query | Gear → Web Console or Developer Console; see [Run a query](query-pack.md#run-a-query) |
| Most labs start | Accounts → Infinitech |

## Words you will meet

| Term | Meaning |
|---|---|
| PCM | Product Catalog Management: products, bundles, attributes, catalogs, categories |
| Product selling model (PSM) | How a product is sold: One Time, Term (for example Term Annual), Evergreen |
| Price book entry (PBE) | A product's price for one selling model and currency in a price book |
| Pricing procedure | The ordered steps that turn list price into net price |
| Decision table (DT) | A materialised lookup the pricing procedure reads. Stale until refreshed |
| Price adjustment schedule / tier | Volume or attribute adjustments the procedure applies |
| Context definition | The data shape a procedure reads from a quote or order |
| Constraint model (CML) | Configurator rules: require, exclude, set, recommend |
| Group ramp | A multi-year quote split into yearly segments, each with its own uplift |
| Advanced Approvals | Approval chains on Flow Orchestration, started from the quote |
| DRO | Dynamic Revenue Orchestrator: turns an activated order into a fulfillment plan |
| Usage resource, rate card | What usage is measured in, and the price per unit or tier |
| Billing schedule | What will be invoiced and when, created after order activation |
