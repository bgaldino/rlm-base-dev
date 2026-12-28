# Lab 2: Catalog, pricing and configuration: design consequences, predicted and measured (60 min)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

**Needs:** only the skill files and your training org in a browser (`knowledge`). You
create and configure the quotes in the UI on either path. The prompts cite the QuantumBit
data plans and constraint model under `datasets/`: a zip or installer install does not have them, so read or paste them from GitHub, or use a plugin install or a clone. An agent that runs the
read-only queries for you needs the Salesforce CLI and a signed-in org
(`workstation`; those two parts of it are enough).

You know how to create a product, a price book entry and a bundle. This lab is about what
those choices *cause*. Every catalog decision has consequences further along: in which
pricing steps can see a line, in which rules the configurator can enforce, in what an
amendment does to an attribute, in how many assets a sale leaves behind. Experienced teams
lose most of their time to those consequences, not to the setup screens.

You read the shipped QuantumBit Complete Solution as if it were a design you had been asked
to review, predict prices from the setup records alone, measure them, and predict what the
configurator will do from the rule text. Each time, you compare a skill's claim with the
org and decide which one to believe.

**By the end you can:**

- read a bundle model and name the downstream consequence of each modeling choice
- predict a net price through attribute, bundle and volume adjustments, in procedure order,
  and explain a difference from the org
- tell a stale lookup from a wrong setup without refreshing anything
- predict configurator behaviour from CML rule text, including what the rule cannot see

2.1 and 2.3 are read only. **2.2 and 2.4 create a quote in your own org.** Create
transaction records only: do not edit any price book, price adjustment schedule, product or
decision table. You refreshed the decision tables in the environment check; do not refresh
them again in this lab.

| Min | Block |
|---|---|
| 0–5 | Brief: "every catalog choice is a pricing, configuration and lifecycle choice" |
| 5–17 | 2.1 Review the QuantumBit Complete Solution model |
| 17–37 | 2.2 Predict, then measure, the adjustments |
| 37–45 | 2.3 Stale lookup or wrong setup? |
| 45–57 | 2.4 Predict the configurator from the rules |
| 57–60 | Debrief |

**Both paths use the configurator here.** A connected agent can locate the source
inputs and run read-only queries by quote ID, but placing a quote from the
Transaction Data Harness is not this solver test. Use the UI to change the bundle
and save/reopen it. Ask the agent to build an evidence table before you click:
rule/source, predicted UI response, observed response and persisted quote line.
Use the same table with a pasted skill on the browser path.

## Background: the decisions behind a bundle

The [product-catalog-modeling skill](../../../skills/product-catalog-modeling/SKILL.md)
frames catalog design as a short list of decisions, each with a trade-off and a downstream
effect. The ones this lab tests:

| Decision | What it changes later |
|---|---|
| **Attribute or product** | An attribute has no price book entry of its own; it can only change price through an attribute-based adjustment (bound to the classification) or an element that reads attributes. A product has its own entry per selling model and its own asset line |
| **Static or configurable bundle** | Only a configurable bundle lets the buyer change components, quantities and attributes, and only there do CML rules apply |
| **Component or classification component** | A classification component grows with the catalog, but cannot be required or default, and CML sync does not see membership changes |
| **Where an attribute value is set** | Definition, classification, product, bundle override. A bundle override breaks attribute-based pricing |
| **Selling model** | Proration, renewal and the subscription element read it. Every extra model adds an entry and an option per product |
| **`IsAssetizable` on the root** | Governs every child; decides whether the sale leaves something that amend, renew and cancel can act on |

The skill's rule of thumb: **a choice is an attribute unless something downstream needs it
as its own record**. "Downstream" includes fulfilment, billing and the asset, not only the
quote. A choice that looks harmless on a new sale can hurt on the first amendment: on 264
an amendment of a configured bundle can reset attributes and answers when the
configurator node status is missing (asset-lifecycle-changes; the earlier reset was not
reproduced on a current build with node status present), which is a reason to keep
commercially important choices out of attributes that a rep must re-enter.

**Pricing order.** You traced the procedure in Lab 1: attribute (steps 17–18), bundle (19),
volume (20–21), manual (22–23). Each works on the running price the step before left. Two
percentage adjustments give the same result in either order; an absolute amount, an
override or rounding between steps does not. That is why the order matters to a
prediction, and why "what overrides what" is a design question, not a detail.

**Lookups.** Pricing does not read your price book records directly at run time. It reads
decision tables built from them. A table that has not caught up with a change gives a
plausible, wrong price and no error. That is the most common "pricing is broken" ticket on
a working build.

## 2.1 Review the QuantumBit Complete Solution model (12 min)

**Why:** reviewing someone else's model is the fastest way to learn the consequences,
because you have to ask "why this way?" of every choice.

**Ask:**

```text
Use the product-catalog-modeling skill (SKILL.md "The modeling decisions",
modeling-decisions.md, bundles-and-cardinality.md, attributes-and-classifications.md). Read only. Review how
QB-COMPLETE is modeled in datasets/sfdmu/qb/en-US/qb-pcm/ as if it were a design handed
to you: bundle type, component groups with min/max, default components and quantities,
which choices are attributes versus components, and the selling models. For each choice,
say what it changes downstream (pricing steps that can see it, CML rules that can reason
about it, what the asset and an amendment will carry) and one thing you would challenge.
Do not change an org or any file. Cite the files you used and mark anything you inferred.
```

**Paste (chat users):** `product-catalog-modeling/SKILL.md`, `modeling-decisions.md` and `bundles-and-cardinality.md`.
Also paste the QB-COMPLETE rows of `qb-pcm/ProductComponentGroup.csv` and
`ProductRelatedComponent.csv`, or run the discovery SOQL from the skill's `discovery-queries.md`.

**Verify in the org:** Products → *QuantumBit Complete Solution* → **Structure**. Check the
groups and their order (choose **Show More** if you see fewer than six). A group's min and
max are on the group's own record: open the group to read them.

![QB-COMPLETE structure](img/lab2-qb-complete-structure.png)
*QuantumBit Complete Solution, Structure tab: component groups and their order.*

**Success:** your groups match the org, and you have one downstream consequence per
choice that you could defend to a customer.

**What to notice:** Additional API's *Type* attribute (picklist *API Type Picklist*) is
a price-impacting attribute, not a separate product per type. Ask what that means for an amendment that changes the type, and
for a report of revenue by type.

**Stretch:** compare with `QB-BDL-STND`, the skill's own worked example. Both are
configurable bundles. Why is `QB-BDL-STND` sold One-Time only, with two pick-one groups
(Training and Maintenance, each min 1 / max 1 with a default), while QB-COMPLETE offers
four selling models?

## 2.2 Predict, then measure, the adjustments (20 min)

**Why:** a prediction made from setup records alone is the only honest test of whether you
understand the procedure. If you measure first, every number looks reasonable.

**Ask:**

```text
Use the pricing-setup and pricing-procedures skills. Read only. From
datasets/sfdmu/qb/en-US/qb-pricing/, predict the USD Term Annual unit net price of
(a) Additional API with Type = Gov inside QB-COMPLETE and (b) Additional Messages - QB
Starter at quantity 4, 5, 8, 13 and 20. Name each adjustment record and procedure step
involved, in order, and show the running price after each step. Say whether the bundle
adjustment applies to (b) when it is an Add-Ons component of QB-COMPLETE. Do not change an
org or any file. Cite the files you used and mark anything you inferred.
```

**Paste (chat users):** `pricing-setup/SKILL.md`, `pricing-setup/references/price-adjustment-schedules.md`,
and from `pricing-procedures/references/elements/`: `attribute-based-price.md`, `bundle-based-price.md`
and `volume-and-tier-discount.md`.

**Write your predictions down before you measure.** Use a table: line, quantity, list,
after attribute, after bundle, after volume, predicted net.

**Measure (creates a quote):**

1. Reopen your Block 0 quote, or on Account **Infinitech** (USD) → New Opportunity →
   New Quote.
2. Browse Catalogs (on a new quote, keep *Standard Price Book* in **Choose Price Book** and
   save) → QB-COMPLETE on Term Annual → Configure. In Software, add *Additional
   API* and set Type to Gov.
3. In Add-Ons, add *Additional Messages - QB Starter*. It defaults to quantity 5;
   change it to 4. Save, reprice, then
   change it to 5, 8, 13 and 20, repricing each time. (It is loaded only as an Add-Ons
   component, so Browse Catalogs does not list it on its own.)
4. Read List Price and Net Unit Price on each line, and the price waterfall if it is shown.

**Success:** the measured numbers match your predictions, or you can name the record or
step that explains every difference. Mark which part of your prediction was `[inferred]`
and whether the org confirmed it.

<details>
<summary>Facilitator key: open only after you have written your prediction</summary>

Checked-in USD tiers, not a live result: QB-MSG-STRT has 10% at 5–10, 15% at 11–15
and 25% at 16+. The reference-org checks used 2, 8 and 13. Test 4/5 in the lab; use
10/11 and 15/16 to verify the remaining edges when time allows.

Expected USD Term Annual unit net prices from the seed (`qb-pricing`
`PricebookEntry.csv`, `AttributeBasedAdjustment.csv`, `BundleBasedAdjustment.csv`,
`PriceAdjustmentTier.csv`):

| Line | List | After attribute | After bundle | After volume | Net |
|---|---|---|---|---|---|
| Additional API, Type = Gov | 15,000 | 8,500 (override) | 8,075 (5%) | n/a | **8,075** |
| Additional Messages - QB Starter, qty 4 | 30,000 | n/a | none | none | **30,000** |
| qty 5 | 30,000 | n/a | none | 10% | **27,000** |
| qty 8 | 30,000 | n/a | none | 10% | **27,000** |
| qty 13 | 30,000 | n/a | none | 15% | **25,500** |
| qty 20 | 30,000 | n/a | none | 25% | **22,500** |

Only one `BundleBasedAdjustment` row applies to Additional API: do not compound the two
5% rows to 7,671.25. The bundle rows are for `QB-API` only, so Additional Messages takes
no bundle adjustment.

![Quote line editor with QB-COMPLETE, Additional API and Additional Messages lines and the Net Unit Price column](img/lab2-quote-line-editor-qb-complete.png)
*The line editor for a quote with QB-COMPLETE configured (Additional API Gov at 8,075; Additional Messages quantity 8 at 27,000 per unit).*

</details>

**What to notice:** the tier edge. Quantity 4 and 5 sit either side of the first tier. A
prediction that gets 5 wrong usually misread whether a tier's lower bound is inclusive,
which is exactly the "bounds mistake" that breaks a customer's volume bands in Build from
the plan.

## 2.3 Stale lookup or wrong setup? (8 min)

**Why:** "the price is wrong" has two very different causes: the setup is wrong, or the
setup is right and the lookup has not caught up. You need to tell them apart without
pressing refresh, because a refresh hides the evidence and draws on the org's hourly limits.

**Ask:**

```text
Use the decision-tables skill (SKILL.md, discovery.md, lifecycle-and-refresh.md,
build-refresh-tasks.md) on my training org. Read only: which decision tables does the
default pricing procedure read, and how do I tell whether any are stale without refreshing
anything? If a price book entry were edited ten minutes ago, which table would go stale,
what would the quote show, and what is the smallest refresh that fixes it? Do not change an
org or any file. Cite the files you used and mark anything you inferred.
```

**Paste (chat users):** `decision-tables/SKILL.md` and `discovery.md`.

**Verify in the org:** Home → **Decision Tables** (read the status only), or Setup →
Decision Tables → *Price_Book_Entry_Decision_Table_v2* → last refresh.

**Do not refresh.** A table you refreshed this morning should read Fresh; if one does not,
note which and tell your facilitator.

**Success:** you can name the tables the pricing procedure reads, say how you would prove
one stale, and name the one table an edited price book entry affects. "Not comparable" is
not the same as "stale".

**What to notice:** freshness is compared against every object a table reads. A change to
an object the table does not read cannot make it stale, which is how you rule a lookup out
in a support call.

## 2.4 Predict the configurator from the rules (12 min)

**Why:** CML rules are code. Reading the rule and predicting the behaviour is how you
review a model, and the gap between "what the rule says" and "what the rep sees" is where
customers raise defects.

**Ask:**

```text
Use the constraint-models skill (SKILL.md, configurator-behavior.md, cml-examples.md).
Read only. From datasets/constraints/qb/QuantumBitBundle/, predict what happens in the
QB-COMPLETE configurator when I (a) set Operating System to Redhat Enterprise Linux,
(b) raise QB API Management Solution to 5, and (c) replace QuantumBit Database with
QuantumBit Database (Token Based) while API Access Requests is selected. Quote the rule for each, say whether it acts silently or
shows a message, and name one thing the rule cannot see (a field, a related asset, a
quantity elsewhere on the quote). Do not change an org or any file. Cite the files you
used and mark anything you inferred.
```

**Paste (chat users):** [constraint-models/SKILL.md](../../../skills/constraint-models/SKILL.md),
[configurator-behavior.md](../../../skills/constraint-models/references/configurator-behavior.md),
[cml-examples.md](../../../skills/constraint-models/references/cml-examples.md), and the
relevant rules from the [checked-in QuantumBit bundle CML](../../../datasets/constraints/qb/QuantumBitBundle/blobs/ESDV_QuantumBitBundle_V1.ffxblob).

**Verify:** use a fresh QB-COMPLETE bundle, not the 2.2 bundle with Additional API
already selected. Reset to the starting configuration (or use another fresh bundle)
between cases.

1. Choose **Redhat Enterprise Linux**. Check **Base Core Count** and whether
   the configurator sets it to 8, prompts you to change it, or rejects the save.
2. Set **QB API Management Solution** to 4 and confirm **Additional API** is absent.
   Change the quantity to 5 and record what the configurator does and any message.
3. With **API Access Requests (AEH)** still selected, open **Consumption** and select
   **QuantumBit Database (Token Based)** instead of **QuantumBit Database**. This keeps
   one database option selected, so you are not testing an empty group. Record the
   response and try saving. If you see a validation message, record it and restore a
   permitted selection.
4. Choose **Save & Exit**. If it returns you to Browse Catalogs, close the catalog
   and check that the quote lines were saved. On the bundle line choose
   **Show Actions → Configure** and record which values and lines persisted.

**Amsterdam check (one workshop org):** Redhat set Base Core Count to 8. Additional
API was absent at management quantity 4 and selected at 5. The token-based database
saved and reopened with AEH still selected, despite the checked-in rule requiring
the standard database. Treat this as a difference between the rule text and the
observed runtime, not proof of which rule version was active.

<!-- shot: lab2 configurator after case 3: Token Based database selected with API Access Requests, before and after save -->

**Success:** you recorded the before/after state and the save/reopen result, and can
explain each response or discrepancy. A read-back of the deployed model is not proof.

**What to notice:** rules act within the bundle the configurator has open. A rule that must
hold across the life of a contract (a dependency that must stay true after an amendment)
needs testing on the amendment too. Build from the plan, Track D, does exactly that.

**Stretch:** the `Server2` model (Q-Rack 750 with Workload AI). What would change if the
Workload AI choice were a product instead of an attribute?

## Going further (after the workshop, or if you finish early)

Each is a design review. Ask with the named skills, read only, and decide before you look
at the org.

1. **Region as an attribute or a price book.** A customer prices EMEA at list plus 6 %.
   Compare an attribute-based adjustment on a *Region* attribute, a separate price book,
   and a price adjustment matrix keyed on the account's region. For each: what the rep
   sees, what reports can group by, what an amendment carries, and what breaks if the
   uplift changes next year. (product-catalog-modeling, pricing-setup,
   pricing-procedures → `references/elements/price-adjustment-matrix.md`)
2. **A support line on two selling models.** Support sold monthly (Evergreen) inside a
   36-month term bundle. What does the renewal do to it, and what does a 5 % renewal uplift
   do to it? (product-catalog-modeling → `selling-models-and-lifecycle.md`,
   asset-lifecycle-changes → `change-policy-mapping.md`)
3. **A classification component.** The customer wants every new add-on to appear in the
   bundle without a catalog change. What do you lose (required, default, CML awareness),
   and what would you put in the plan's risks? (product-catalog-modeling →
   `bundles-and-cardinality.md`)

## Debrief (3 min)

- Where did your price prediction differ from the org, and what explained it?
- Which modeling choice in QB-COMPLETE would you change for a production customer, and why?
- Which claim did you trust only because a skill said so, and how would you test it?

**Take away:** a catalog choice is also a pricing, configuration and lifecycle choice;
predict prices step by step in procedure order before you measure; a plausible wrong price
with no error is usually a stale lookup; and a configuration rule is only proven where you
tested it.
