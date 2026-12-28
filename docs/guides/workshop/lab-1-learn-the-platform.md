# Lab 1: Learn the platform (60 min)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

**Needs:** only the skill files and your training org in a browser (`knowledge`): paste
the skills into a chat assistant, or install them in a coding agent without a clone. The
prompts also cite repository files outside the skills (the pricing procedure
metadata and the Help snapshot): a zip or installer install does not have them, so read or paste them from GitHub, or use a plugin install or a clone. An agent that runs the queries for you, instead
of you running them in the org's console, needs the Salesforce CLI and a signed-in org
(`workstation`; those two parts of it are enough).

In this lab you build a mental model of Revenue Cloud before you change anything. You
trace a price from the quote line back to the records that set it, follow that price
through the pricing procedure step by step, test a colleague's claim against the
Salesforce Help text, and find the data that pricing actually reads. Nothing in this lab
changes your org.

**If you already work with Revenue Cloud,** treat 1.1 as a five-minute warm-up and spend
the time on the stretches: they go into the parts of the procedure and the context that
lifecycle and approval work depend on.

Why start here? Most Revenue Cloud problems partners meet in projects ("the price is
wrong", "the discount didn't apply", "the new product doesn't show") are explained by
three things: which records hold the price, which procedure turns it into a net price,
and what data that procedure can see. Once you can find those three things yourself,
an assistant's answer stops being something you trust and becomes something you check.

**By the end you can:**

- name the objects that connect a quote line to its product, price and selling model,
  and query them
- explain, in order, how a list price becomes a net price in the procedure your org runs
- tell a statement that Help makes from one the repository measured, and say which
  test would settle a disagreement
- find the context definition that pricing reads, and its quote mapping

| Min | Block |
|---|---|
| 0–5 | Facilitator brief and demo of 1.2 |
| 5–20 | 1.1 Trace a priced quote line to its setup |
| 20–35 | 1.2 List price to net price on this org's procedure |
| 35–50 | 1.3 Settle a claim against Help |
| 50–60 | 1.4 Where pricing gets its data, or the stretch, then debrief |

## Before you start

- You have finished the [environment check](block-0-environment-check.md): you are
  logged in with your assigned workshop login, and your decision tables and catalog index are refreshed.
- **Chat assistant users:** paste the `SKILL.md` each exercise names, then paste any
  sub-file the assistant asks for. If the answer cites a file you did not paste, treat
  that part as `[inferred]` and paste the file.
- **Coding-agent users:** let the agent find the files. With a zip or installer install,
  the files a prompt cites outside the skills are not on disk: have the agent read them
  on GitHub, or use a plugin install or a clone.
  If your agent is connected to the org (the Salesforce CLI signed in to it), add "on my org `<alias>`, read-only SOQL only".
- Keep a note of every claim the org contradicts or forces you to qualify. You use the
  notes in the debrief and on Day 2 in the roadmap session.

## Background: the four ideas this lab uses

**Products, selling models and price book entries.** A product (`Product2`) is what you
sell. A *product selling model* says how it is sold: once (One Time), for a fixed term
(Term Monthly, Term Annual) or until cancelled (Evergreen). A product can be sold
several ways, and each way it may be sold is a *product selling model option* that joins
the product to the selling model. The price itself lives on a *price book entry*: one
row per product, selling model, price book and currency. So "the price of Additional
API" is not one number. It is a set of entries, and the quote line points at one of
them.

![Additional API, price book entries](img/lab2-qb-api-price-book-entries.png)
*Additional API: one price book entry per selling model and currency.*

**Pricing procedures.** A list price is only the starting point. A *pricing procedure*
is an ordered list of steps (elements) that reads the list price, applies adjustments,
works out term amounts and rolls totals up to the quote. Order matters: a 5% bundle
discount applied after an attribute price override gives a different result from the
same discount applied before it. The org chooses one procedure in Setup → Revenue
Settings, and that choice, not the procedure's name, decides what runs. The procedure
this repository ships has about forty top-level steps, grouped into phases:

| Phase | What happens |
|---|---|
| Set up | Pricing settings and line mapping |
| Base price | List price from the price book, unit cost from the cost book |
| Adjustments | Attribute, bundle, volume, then manual discounts, each on the running price |
| Revisions | Uplift on amendments and ramps |
| Term pricing | Proration and subscription price turn a unit price into a term amount |
| Close | Header discounts are distributed to lines, then totals roll up |

![Revenue Settings, pricing procedure](img/lab1-revenue-settings-pricing-procedure.png)
*Setup → Revenue Settings: the pricing procedure the org runs.*

**Help, the repository and the org.** You have three sources of truth, and they can
disagree. Salesforce Help says how a feature is designed to work. The repository says
what this build loads and, in places, what someone measured on a real org. The org shows
what actually happens on your release. The skills mark which source each claim comes
from with tags such as `[Help: …]`, `[Repo]` and `[Measured]`. When two disagree, the org
wins, and the disagreement is worth writing down.

**Context definitions.** A pricing procedure does not read the quote directly. It reads
a *context*: a structured copy of the transaction (header, lines, attributes) built from
the quote using a *context definition*. The definition says which nodes and fields
exist; a *mapping* says which object and field fill each one, for example quote lines
for one mapping and order lines for another. If a field is not in the context, no step
in the procedure can use it, however correct the field is on the quote.

## 1.1 Trace a priced quote line to its setup (15 min)

**Why:** when a price looks wrong, the first question is which record supplied it. This
exercise makes you fluent with the objects behind a quote line, so you can answer that
in one query.

**Ask:**

```text
Use the revenue-cloud-data-model skill. Which objects connect a QuoteLineItem to its
Product2, PricebookEntry, ProductSellingModel and ProductSellingModelOption, and what
SOQL would list the price book entries for SKU QB-API? Read only. Do not change an org
or any file. Cite the files you used and mark anything you inferred.
```

**Paste (chat users):** `skills/revenue-cloud-data-model/SKILL.md`, then
`references/domains/pricing.md` and `references/domains/pcm.md` if asked.

**A good answer** names the lookups from the quote line to its product, price book entry
and selling model; explains that the price book entry is keyed by product *and* selling
model (and price book and currency); explains that the selling model option is what
allows a product to be sold that way at all; and gives a SOQL query that filters on the
product's SKU.

**Verify in the org:**

1. App Launcher → **Products**, search for *Additional API*, open it. Check the
   **Product Code** is `QB-API` (the SKU in the queries). (An assistant that calls QB-API
   "API Management" is wrong: that is `QB-API-MGMT`, a different product.)
2. Open the **Price Books** related list (also on the product's **Configure** tab; choose
   **View All** for every row). You should see one row per selling model and currency.
3. For the precise answer, open the [SOQL editor](query-pack.md#run-a-query) and run:

   ```sql
   SELECT ProductSellingModel.Name, UnitPrice, CurrencyIsoCode
   FROM PricebookEntry
   WHERE Product2.StockKeepingUnit = 'QB-API' AND CurrencyIsoCode = 'USD'
   ```

**Success:** you can name the objects and the three USD selling-model rows, and your query
returns them.

**What to notice:** the same product has a different price per selling model. When a quote
line shows an unexpected list price, check which selling model the line carries before
anything else.

**Stretch:** run the query again with `CurrencyIsoCode = 'EUR'`. Why does the org hold
prices in seven currencies, and where in the repository do they come from?

## 1.2 List price to net price, on this org's procedure (15 min)

**Why:** every pricing question ends up here. You need to know the order of the steps
to predict a price, and you need to check which procedure your org runs rather than
assume it from a name.

**Ask:**

```text
Use the pricing-procedures skill. In plain language, explain how a list price becomes
a net price on a quote line in the procedure this repository ships
(force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure...): which
elements run, in what order, and where attribute, bundle, volume and manual discounts
apply. Read only. Do not change an org or any file. Cite the files you used and mark
anything you inferred rather than read.
```

**Paste (chat users):** [pricing-procedures/SKILL.md](../../../skills/pricing-procedures/SKILL.md)
and [procedure-anatomy-and-ordering.md](../../../skills/pricing-procedures/references/procedure-anatomy-and-ordering.md).
Use the [checked-in procedure XML](../../../force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml)
to cross-check a step; you do not need to paste the whole XML.

**A good answer** walks the phases in order, puts the four adjustment types in the
order attribute → bundle → volume → manual, explains that each adjustment works on the
running price left by the one before, and places term pricing and the header-discount
distribution after the adjustments.

**Verify in the org:**

1. Setup → in Quick Find type *Revenue Settings* → open it. Find the selected **pricing
   procedure** and write its name down.
2. Confirm the procedure exists by name: in the [SOQL editor](query-pack.md#run-a-query) run
   `SELECT DeveloperName, MasterLabel FROM ExpressionSetDefinition`. (The Expression Set
   Definition list view and record page do not open reliably in Lightning on this
   release, so use the query.) Compare the step order the assistant gave with the
   repository procedure file named in the prompt. If your facilitator shows the Expression
   Set builder, compare against its step tree too. A matching name is not proof
   of the deployed step order.

**Success:** you confirmed the procedure's name in Revenue Settings rather than assuming
it, and you can say whether attribute adjustments run before or after bundle
adjustments.

**What to notice:** this is the first claim you can turn from "the repository says" into
"my org shows". In Lab 2 you use the order to predict a real price and then measure it.

**Stretch:** ask why `procedureplans_active` is false in this build. (Hint: what happens
to price revision if a procedure plan also runs it?)

**Stretch for experienced attendees:** the procedure has a second path for lifecycle lines.
Ask the pricing-procedures and asset-lifecycle-changes skills (`change-policy-mapping.md`,
first row) which lines take the last-transaction branch, which steps that branch skips,
and what that means for a volume tier or a manual discount on an amendment (a preview of
Lab 3.3).

**Skill handoff (read only):** Ask the agent to use the pricing-procedures and
context-service skills to propose the smallest read that would distinguish the
configured procedure name, the active quote-context mapping and the steps that ran
on a particular quote. Record the procedure and mapping separately. Keep the third
claim open until you see pricing evidence on a specific line in Lab 2. Chat users
can paste the two skills and record the same evidence in the UI.

## 1.3 Settle a claim against Help (15 min)

**Why:** in projects you are constantly told how the product "works". Some of it comes
from Help, some from an older release, some from memory. This exercise practises
separating a documented statement from a measured one, and naming the test that settles
the difference.

**The claim:** a colleague says "a volume discount stops applying when its price
adjustment schedule is inactive."

**Ask:**

```text
Use the revenue-cloud-docs skill. A colleague says "a volume discount stops applying
when its price adjustment schedule is inactive." Find the Help article that supports or
contradicts it, quote the relevant sentence, and say whether the claim holds for the
release this repository carries. Read only. Do not change an org or any file. Cite the
files you used and mark anything you inferred.
```

**Paste (chat users):** `skills/revenue-cloud-docs/SKILL.md`,
`skills/pricing-setup/references/price-adjustment-schedules.md`, and the two Help articles
under `docs/salesforce/264/help/articles/`:
[Pricing adjustment schedules](../../salesforce/264/help/articles/ind.pricing_price_adjustment_schedules_salesforce_pricing.htm.md) and
[Create volume discount tiers](../../salesforce/264/help/articles/ind.pricing_create_price_adjustment_tiers_volume_discounts.htm.md).

**A good answer** quotes what Help says about schedules and their status, separately
reports what the repository records about inactive schedules on this release, tags each
statement with its source, and proposes a concrete test: price a product with volume
tiers on an inactive schedule and see whether the tier applies.

**Verify in the org:** App Launcher → **Price Adjustment Schedules**. Note which schedules
are Active and which are Inactive. Open *Standard Price Adjustment Tier* and look at its
tiers.

![Price Adjustment Schedules](img/lab1-price-adjustment-schedules-list.png)
*Price Adjustment Schedules; the tier schedule is loaded inactive.*

![Standard Price Adjustment Tier tiers](img/lab1-standard-price-adjustment-tier-tiers.png)
*The tiers under the Standard Price Adjustment Tier schedule.*

**Success:** your answer separates what Help says from what the repository measured,
tags each, and names the live test that would settle it. You run that test in Lab 2.

**What to notice:** an assistant that blends Help and repository statements into one
confident sentence has hidden the most useful information: which part is designed
behaviour and which part someone saw happen.

## 1.4 Where pricing gets its data (10 min)

**Why:** when a pricing rule "ignores" a field, the usual cause is that the field never
reached the context. Knowing which context definition and mapping pricing uses tells you
where to look.

**Ask:**

```text
Use the context-service skill. Which context definition does quote pricing use in this
repository, what does it extend, and which mapping applies to quotes? Read only. Do not
change an org or any file. Cite the files you used and mark anything you inferred.
```

**Paste (chat users):** `skills/context-service/SKILL.md`, then
`data-model-and-api.md`. Chat users also need the line of `cumulusci.yml` that the
assistant asks for: the context section names the definition and its mapping.

**A good answer** names the repository's sales transaction context definition, says it
extends the standard sales transaction context, and names the mapping used for quotes.

**Verify in the org:** record the active quote-context mapping separately from the
procedure name in 1.2. Setup → Quick Find *Context Definitions* → open the definition the
assistant named → **Map Data** tab. The mapping marked as default is the quote's.

![Custom context definitions](img/lab1-context-definitions-custom.png)
*Setup → Context Definitions, Custom Definitions tab. Open the sales transaction definition and its Map Data tab.*

**Success:** the definition you named is active and has a quote mapping.

**What to notice:** the repository extends the standard definition rather than editing it.
Extending keeps the standard nodes intact and adds what this build needs.

**Stretch for experienced attendees:** why can you add a node to an active context
version in place, while many changes to what is already there are blocked? (How pricing
writes the approval level, and what a margin dimension would need, is Lab 3.2's question.)

## Debrief (5 min)

Discuss with your neighbour, then with the room:

- Which answer did the org contradict, or force you to qualify?
- Which claim did the assistant tag `[inferred]`, and did the org confirm it?
- If a customer told you "the bundle discount isn't applying", which three things would
  you now check first, and in which order?

**Take away:** the price lives on a price book entry chosen by product and selling model;
the procedure Revenue Settings names turns it into a net price in a fixed order; the
procedure can only use what the context carries; and Help, the repository and the org are
three different kinds of evidence.
