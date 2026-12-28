# Keep learning

[Workshop index](README.md) · [Advanced exercise bank](advanced-exercise-bank.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

The workshop ends. The skills library, and the habit of checking it against an org, do
not. This page gives you routes to follow on your own: first by your role, then by the
stage of the customer lifecycle. Each step names a skill, says what you learn, points at
one exercise (in the [advanced exercise bank](advanced-exercise-bank.md) or a lab), and tells you how
you know you have got it.

The exercises in the bank are not yet run on a training org, except where a line carries its
own `[Measured: ...]` tag. Treat them as a draft you
help to correct.

## How to learn with the library

**Predict, act, measure.** Before you ask an assistant or open an org, write down what
you expect: a price, a record count, a refusal. Then ask, then look. A prediction you
did not write down cannot be wrong, so it teaches you nothing. The wrong ones are the
valuable ones.

**Read the Quick Rules and the DO NOT first.** Every skill opens with a short list of
rules that prevent most mistakes, and a list of actions it forbids. Read both before the
body. An assistant that proposes a forbidden action has not used the skill.

**Know the claim tags.** Skills mark where a statement comes from: `[Help: ...]` for the
Salesforce Help snapshot, `[Repo: ...]` for what this build loads, `[Measured: date,
release, org kind]` for what someone saw, `[Platform behaviour, traced]` for something
read but not run, and `[inferred]` and `[Open]` for what nobody has settled. Keep the tags
in every answer you get. If they are missing, ask: "what is each claim based on, and
which are inferred?"

**The org wins.** Help describes design. The repository describes what is loaded. The org
shows what happens on your release. When they disagree, the org is right and the
disagreement is worth reporting.

**Follow the sub-files.** A `SKILL.md` is an entry point. The detail sits in sub-files it
links to: for example `ramped-quotes/references/compound-uplift.md` or `dro-plans/references/updates-and-runtime.md`.
When an answer cites a file you did not read, read it.

**Stay read only until you know the answer.** Ask for read-only first. Change an org only
when an exercise says what may change, and only an org you own. Never use a customer org.
Never paste customer data into an assistant or the repository.

**Turn a disagreement into a contribution.** Every time the org contradicts a skill, you
hold a measurement. See "Report a gap" at the end.

## Where the library is

The skill router is `skills/README.md` ("I need to..." leads to a skill). The
people's index is `docs/guides/outcome-guide.md`. Starter prompts are in
`docs/guides/example-prompts.md`. The Help snapshot for the release is under
`docs/salesforce/264/help/articles/`, reached through the `revenue-cloud-docs` skill.

These are repository paths. You can start the tracks with no clone and no build tools: install
the skills by any route in the
[discovery guide](../agent-skill-discovery.md). A zip or installer install has the skill folders only, so read
the other paths on GitHub, or use a plugin install or a clone, which have them. The
[exercise bank](advanced-exercise-bank.md) says which exercises need more, and the
[`setup-tiers`](../../../skills/setup-tiers/SKILL.md) skill says what your setup can run. Each skill's
Needs line says what its steps ask for.

Training orgs carry release 264 and QuantumBit sample data (QB-COMPLETE, QB-API, QB-DB,
QB-DB-TOKEN, QB-MSG-STRT; the Infinitech account). On another release, treat every
measured figure as a hypothesis.

## Tracks by role

Pick the track nearest your work. Each step: skill, what you learn, exercise, and how you
know.

### Solution architect

You design, and you must say what the platform will do before it is built.

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `product-catalog-modeling` | Product, attribute or component, and what each costs you later | [D1](advanced-exercise-bank.md#d1) | You can defend a modelling choice against a lifecycle symptom |
| 2 | `implementation-planning` (`concept-map.md`, `golden-tests.md`) | Mapping a customer's source to platform concepts and testing the mapping | [I1](advanced-exercise-bank.md#i1) | Your golden test has an expected value from the source, not from the platform |
| 3 | `pricing-procedures` (`procedure-anatomy-and-ordering.md`) | The order that decides a price, and which orderings are illegal | [P5](advanced-exercise-bank.md#p5) | You predict a legal and an illegal change correctly |
| 4 | `advanced-approvals` (`matrix-modeling.md`) | A sign-off matrix as levels, values, chains | [Q5](advanced-exercise-bank.md#q5) | Your design reduces every condition to a Number or Text |
| 5 | `asset-lifecycle-changes` | Where prices and attributes land after amend, cancel, renew | [A3](advanced-exercise-bank.md#a3) | You name the lines that return quantity 0 and why |
| 6 | `dro-plans` (`updates-and-runtime.md`) | What fulfilment does on an amendment | [O1](advanced-exercise-bank.md#o1) | Your step count matches the org, or you can explain each difference |
| 7 | `implementation-planning` (`prediction-checks.md`) | A ledger of predictions against builds | [I1](advanced-exercise-bank.md#i1) | You can name which of your plan's claims are untested |

### Developer or technical architect

You build with APIs, data plans and metadata, often with a coding agent.

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `expression-sets` | Reading and tracing procedures with the scripts | [P4](advanced-exercise-bank.md#p4) | You name the writer and the readers of a variable |
| 2 | `context-service` | What the procedure can see, and how to extend it | [P7](advanced-exercise-bank.md#p7) | You list every place a new field must exist |
| 3 | `constraint-models` | CML authoring, the four-record rule, import and activation | [D4](advanced-exercise-bank.md#d4) | You have a validated rule and a test list |
| 4 | `ramped-quotes` (`build-sequence.md`) | The API order for a group ramp | [Q1](advanced-exercise-bank.md#q1) | Your prediction of the group structure matches a UI-built quote |
| 5 | `rlm-business-apis` | The transaction and lifecycle APIs | [A5](advanced-exercise-bank.md#a5) | You can say which call to use and which fields it needs |
| 6 | `decision-tables` and `headless-org-operations` | Refresh rules and safe scripts | [X2](advanced-exercise-bank.md#x2) | You can review a script against the rate limits |
| 7 | `skill-authoring` | How a skill is built and registered | [I3](advanced-exercise-bank.md#i3) | A draft contribution follows the required sections |

### Presales or solution engineer

You show the platform and must not promise what has not been measured.

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `pricing-procedures` | Which procedure priced a demo line | [X1](advanced-exercise-bank.md#x1) | You can prove which procedure priced a line on screen |
| 2 | `ramped-quotes` | Group ramps and compound uplift | [Q2](advanced-exercise-bank.md#q2) | Your numbers match the org on a live quote |
| 3 | `quote-negotiation-rounds` | Rounds, clones and what carries over | [Q4](advanced-exercise-bank.md#q4) | You can show a round without losing fields |
| 4 | `asset-lifecycle-changes` | Lifecycle numbers you can safely state | [A2](advanced-exercise-bank.md#a2) | You state a credit and its basis |
| 5 | `usage-consumption` | A usage story with grants and overage | [U1](advanced-exercise-bank.md#u1) | You explain drawdown order without notes |
| 6 | `revenue-cloud-docs` | Separate Help claims from measured behaviour | [X4](advanced-exercise-bank.md#x4) | You can show the evidence for one claim |

### Admin and day-2 support

You keep a built org healthy and diagnose when it is not.

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `decision-tables` | Stale lookups, refresh rules, limits | [P3](advanced-exercise-bank.md#p3) | You predict the quote price before and after a refresh |
| 2 | `troubleshooting` | The ladder from a symptom to a build step | [X3](advanced-exercise-bank.md#x3) | You rank causes for three symptoms |
| 3 | `pricing-debug` (`symptoms.md`) | The symptom table | [P2](advanced-exercise-bank.md#p2) | You diagnose a zero price without changing anything |
| 4 | `billing-operations` | Billing runs, draft against posted | [U4](advanced-exercise-bank.md#u4) | You inspect a draft invoice and never post it |
| 5 | `collections` | Plans, permissions, the empty picklists | [U5](advanced-exercise-bank.md#u5) | You can state what must be seeded |
| 6 | `headless-org-operations` | Paste-ready scripts without a checkout | [X2](advanced-exercise-bank.md#x2) | You can review a refresh script |

### Trainer

You teach others, so you must know where the library is wrong.

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `revenue-cloud-docs` | Settling a claim against Help | [X4](advanced-exercise-bank.md#x4) | You can run the Lab 1.3 method on a new claim |
| 2 | `skill-authoring` | How skills are structured | [I2](advanced-exercise-bank.md#i2) | You find untagged claims in one sub-file |
| 3 | `product-catalog-modeling` | The Help-against-measured differences | [D2](advanced-exercise-bank.md#d2) | You show both statements and which your org shows |
| 4 | `dro-plans` | An example of an `[Open]` contradiction | [O1](advanced-exercise-bank.md#o1) | You teach the amendment case with its caveat |
| 5 | `doc-consistency` | Keeping docs and source aligned | [I3](advanced-exercise-bank.md#i3) | You write a contribution another person can review |

## Tracks by lifecycle stage

Use these when you work on one stage for a customer. Steps are ordered from foundation to
cross-domain.

### Design and configuration

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `product-catalog-modeling` | Choosing product, attribute, component | [D1](advanced-exercise-bank.md#d1) | You can classify a new offering in five minutes |
| 2 | `product-catalog-modeling` (`bundles-and-cardinality.md`) | Cardinality and the four shapes | [D2](advanced-exercise-bank.md#d2) | You predict what the configurator accepts |
| 3 | `product-catalog-modeling` | Static kit against locked bundle | [D3](advanced-exercise-bank.md#d3) | You can say when an order is refused and why |
| 4 | `constraint-models` | Authoring a rule | [D4](advanced-exercise-bank.md#d4) | The rule validates and has a test list |
| 5 | `constraint-models` (`import-and-deploy.md`) | Why a deployed rule may do nothing | [D5](advanced-exercise-bank.md#d5) | You can name the reactivation cycle |

### Pricing internals

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `pricing-procedures` | Which procedure ran | [X1](advanced-exercise-bank.md#x1) | You prove it without relying on the name |
| 2 | `pricing-debug` | Reading a waterfall | [P1](advanced-exercise-bank.md#p1) | Your steps reconcile with the net price |
| 3 | `decision-tables` | Staleness and quotes in flight | [P3](advanced-exercise-bank.md#p3) | You predict the price at each stage |
| 4 | `pricing-procedures` | Ordering rules | [P5](advanced-exercise-bank.md#p5) | You judge a change legal or not |
| 5 | `expression-sets` | Tracing variables | [P4](advanced-exercise-bank.md#p4) | You find a writer and readers |
| 6 | `context-service` | Field to context | [P7](advanced-exercise-bank.md#p7) | You list the places the field must exist |
| 7 | `pricing-wiring` (`price-revision-cpi.md`) | Uplift policies | [P6](advanced-exercise-bank.md#p6) | Your prediction matches the recorded figures |

### Quote: ramps, negotiation, approvals

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `ramped-quotes` | Group ramp structure | [Q1](advanced-exercise-bank.md#q1) | Your prediction matches a UI-built ramp |
| 2 | `ramped-quotes` (`compound-uplift.md`) | Compound arithmetic | [Q2](advanced-exercise-bank.md#q2) | Your own numbers agree with the org |
| 3 | `quote-negotiation-rounds` | Clone behaviour | [Q4](advanced-exercise-bank.md#q4) | You list what carries over |
| 4 | `advanced-approvals` | Designing a dimension | [Q5](advanced-exercise-bank.md#q5) | Your design is complete on paper |
| 5 | `quote-negotiation-rounds` and `advanced-approvals` | Approvals per round | [Q6](advanced-exercise-bank.md#q6) | You say what restarts |
| 6 | cross-domain | Ramp, renewal and billing | [Q3](advanced-exercise-bank.md#q3) | You name every unsupported combination |

### Order and fulfilment

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `dro-plans` | The shipped decomposition | [O2](advanced-exercise-bank.md#o2) | Your design matches the shipped files or you explain the difference |
| 2 | `dro-plans` (`updates-and-runtime.md`) | An amendment's plan | [O1](advanced-exercise-bank.md#o1) | Your counts match the org |
| 3 | `dro-plans` and `asset-lifecycle-changes` | In-flight changes | [O3](advanced-exercise-bank.md#o3) | You can say what you would promise |
| 4 | `troubleshooting` | A stuck plan | [Lab 5 T2](lab-5-fulfilment-and-troubleshooting.md#t2-my-fulfillment-plan-is-stuck) | You name the blocking step from reads alone |

### Assets and lifecycle

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `asset-lifecycle-changes` | Where prices land | [A1](advanced-exercise-bank.md#a1) | You read a price from the correct object |
| 2 | `asset-lifecycle-changes` | Credits by selling model | [A2](advanced-exercise-bank.md#a2) | You predict a credit and its basis |
| 3 | `asset-lifecycle-changes` and `renewal-asset-creation` | Renewal of bundles | [A3](advanced-exercise-bank.md#a3) | You list the quantity 0 lines |
| 4 | `constraint-models` | Rules on amendments | [A4](advanced-exercise-bank.md#a4) | You state what you could not ground |
| 5 | `rlm-business-apis` | Backdated change | [A5](advanced-exercise-bank.md#a5) | You say what billing must catch up |
| 6 | `pricing-procedures` | A zero price | [P2](advanced-exercise-bank.md#p2) | You rank the causes |

### Usage, rating, billing, collections

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `billing-setup` | Frequency against selling model | [U3](advanced-exercise-bank.md#u3) | You explain a refusal |
| 2 | `usage-consumption` | Why usage rates to zero | [U2](advanced-exercise-bank.md#u2) | You state the right order of calls |
| 3 | `rate-management` and `usage-consumption` | Grants, rate cards, overage | [U1](advanced-exercise-bank.md#u1) | Your arithmetic matches the worked example method |
| 4 | `billing-operations` | Draft invoices and tax | [U4](advanced-exercise-bank.md#u4) | You never post |
| 5 | `collections` | A workshop plan | [U5](advanced-exercise-bank.md#u5) | Your plan lists seeds and licences |

### Contracts and documents

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `salesforce-contracts` | The setup chain and the validation trap | [C1](advanced-exercise-bank.md#c1) | You order the chain correctly |
| 2 | `document-generation` | Tokens and two mappers | [C2](advanced-exercise-bank.md#c2) | Your design has both ODT names |
| 3 | `document-generation` (`dynamic-images.md`) | The image contract | [C3](advanced-exercise-bank.md#c3) | You list the faults in order |
| 4 | `odt-authoring` | Mapper hierarchy faults | [C2](advanced-exercise-bank.md#c2) | You can explain an N by M explosion |

### Day-2 operations and troubleshooting

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `decision-tables` | Refresh rules | [X2](advanced-exercise-bank.md#x2) | You can review a script |
| 2 | `troubleshooting` | The ladder | [X3](advanced-exercise-bank.md#x3) | You rank causes for three symptoms |
| 3 | `revenue-cloud-docs` | Help against measured | [X4](advanced-exercise-bank.md#x4) | You settle one claim |
| 4 | `pricing-procedures` | Which procedure ran | [X1](advanced-exercise-bank.md#x1) | You prove it |

### Planning, extending, contributing

| Step | Skill | What you learn | Exercise | You have it when |
|---|---|---|---|---|
| 1 | `implementation-planning` | Golden tests | [I1](advanced-exercise-bank.md#i1) | The test comes from the source |
| 2 | `skill-authoring` | Claim-tag audit | [I2](advanced-exercise-bank.md#i2) | You find untagged claims |
| 3 | `skill-authoring` and `doc-consistency` | A contribution | [I3](advanced-exercise-bank.md#i3) | A reviewer could accept it |
| 4 | `implementation-planning` (`prediction-checks.md`) | A prediction ledger | [I1](advanced-exercise-bank.md#i1) | The ledger shows failures as well as passes |

## When the library has no answer

Four things to try, in this order.

**1. Search the Help snapshot.** Use the `revenue-cloud-docs` skill. The release's Help
articles are in `docs/salesforce/264/help/articles/`, with a manifest. Quote the sentence
and its article id. Do not paraphrase from memory. The skill's router lists areas with no
owning skill yet, among them the Collections and Recovery product for FSC and Automotive
(a different product from Billing collections), agent-related Help, and configurator
customisation beyond CML. For those, Help is the only source.

**2. Run a live spike.** On a training or scratch org you own, make the smallest test that
settles the question, on a throwaway record. Write the prediction first. Read only where
you can. Never refresh in a loop. Never post an invoice. Never use a customer org or
customer data. Record the date, release and org kind, which is what a `[Measured]` tag
needs.

**3. Report a gap.** Send it to the facilitator, or open an issue in the repository, with:
the skill and sub-file, the sentence you tested, what the org showed, the release, the
query or click path that shows it, and your confidence. A disagreement that you can
reproduce is more useful than a suggestion.

**4. Contribute.** This is the step that needs a clone. Read `CONTRIBUTING.md` and
`REVIEW.md`, then the `skill-authoring` skill. A change goes on a branch and through a pull request, never directly to `main`.
New skills need Quick Rules, DO NOT, Entry Conditions, Examples and Validation Checks,
and their metadata must regenerate the manifest and router. Tag your claim
`[Measured: date, release, org kind]` and add the verify query. Exercise I3 is a practice
run.

## Report back

When you finish an exercise, note: the ID, the date, the release, what you predicted,
what the org showed, and any skill claim that was wrong or stale. That list is the most
useful thing you can give the library.
