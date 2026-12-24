# Agentforce Quoting Agent: actions, limits and a custom action over Place Sales Transaction

Read this when someone asks what the Revenue Quote Management agent can do to a quote, why it stops at ten lines,
how to add a product or discount through an agent, or how to write your own action that prices a quote. Line editor
behaviour (the grid the rep uses) is in `runtime-behavior.md`; the Place Sales Transaction call shapes are in
[`rlm-business-apis`](../../rlm-business-apis/SKILL.md). Source tags are defined in `skills/skill-authoring/SKILL.md`.

## 1. What the agent is

- **Revenue Quote Management** is an Agentforce Employee Agent template [Help: ind.rev_agent_setup]. Help names its
  subagent API name `quoteManagement` [Help: ind.rev_agent_qocal_topic_quote_management]; the shipped bundle's subagent
  is `QuoteManagement` [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent].
  It needs Revenue Cloud Advanced plus the Agentforce Employee Agent add-on
  [Help: ind.rev_agent_qocal_topic_quote_management]. It is available to authenticated Lightning Experience users;
  Experience Cloud customers and partners have no external digital agent yet
  [Help: ind.rev_agent_qocal_topic_quote_management].
- Before creating the agent: set up Einstein Generative AI, turn on Agentforce and set up the required Revenue Cloud
  solutions. Then create the agent from a template, review its topics and actions, test it if you customised them,
  create a custom permission set for users, optionally turn on audit trails, and activate
  [Help: ind.rev_agent_setup]. Keep one template's topics out of another template to avoid performance problems
  [Help: ind.rev_agent_setup]. Quote-specific extras (product search indexing and semantic search, multiple currencies,
  rate and usage management for the Consumption Management topic) are in
  [Help: ind.qocal_agentforce_quote_mgmt_setup].
- This repo ships the Quote Management template as one of its Builder Script agent bundles; see
  [`unpackaged/post_agents/README.md`](../../../unpackaged/post_agents/README.md) for the deploy, publish and activate
  flow [Repo: unpackaged/post_agents/README.md].
- **The build does not publish this agent for now (todo 538).** Since about 2026-11-27, publishing any agent that
  uses the standard PCM actions FindProducts or GetProductDetails fails with an Internal Error, a platform defect.
  `EXCLUDED_BUNDLES` in `tasks/rlm_agents_common.py` keeps `RLM_Revenue_Quote_Management` and `RLM_Quoting_Assistant`
  out of `publish_agents`, `activate_agents` and `deactivate_agents`; the bundles still deploy as source
  [Repo: tasks/rlm_agents_common.py] [Repo: unpackaged/post_agents/README.md]. Todo 540 restores them once Salesforce fixes the defect.

## 2. Actions in the subagent

| Revenue action | Does | Shipped target in this repo's bundle |
|---|---|---|
| Create Initial Quote | New quote on an opportunity | `quotingAI__createInitialQuoteOnOpp` flow [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent] |
| Add Quote Line Item to Quote | Adds a product with a selling model | `quotingAI__addQuoteLineItemToQuote` flow [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent] |
| Apply Discount To Quote Line Item | Discount percent or amount on a line | `quotingAI__applyDiscountToQuoteLine` flow [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent] |
| Update Quote Details, Update Quote Line Item Details | Field edits on header or line | `quotingAI__updateQuoteDetails`, `quotingAI__updateQuoteLineItemDetails` [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent] |
| Query Quote Line Items (Beta) | Reads lines | `quotingAI__queryQuoteLineRecords` [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent] |
| Get Product Selling Model for Products | Resolves the default selling model | `quotingAI__getProdtSellModelForPrdct` [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent] |
| Create Amendment Quote, Create Renewal Quote, Get Account Assets | Lifecycle quotes from assets (Help lists these among the Quote Management subagent's actions [Help: ind.rev_agent_qocal_topic_quote_management]; the shipped bundle moves them to a separate `QuoteLifecycleManagement` subagent [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent]) | `quotingAI__createAmendmentQuote`, `quotingAI__createRenewalQuote`, `quotingAI__getAccountAssets` [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent] |

The Help list adds platform actions (Get Record Details, Identify Record by Name, Identify Object by Name, Query
Records, Summarize Record, Update Record) [Help: ind.rev_agent_qocal_topic_quote_management]. The shipped bundle never
commits planner action ids; the platform mints them on each publish [Repo: unpackaged/post_agents/README.md].

## 3. Limits to tell users up front

- **Ten lines per request.** An agent request can create a quote with 10 lines, add 10 lines to a quote, or discount
  10 lines; it does not go beyond that in one request [Help: ind.rev_agent_qocal_topic_quote_management]. Split larger
  work across requests, or use the line editor or Import Lines for bulk
  (`import-lines-and-refresh.md`). [Open: whether the eleventh line is refused, truncated or ignored, and the text the
  agent returns; settle by asking the agent to add 11 lines to one quote on a 264 org and recording the outcome]
- **One currency per quote.** For several currencies, edit the **Add QuoteLineItem to Quote** flow: add a condition to
  its Get Product element that checks the Currency ISO Code field on the product, and add the product and currency to
  the Get Price Book Entry filter (condition requirement All Conditions Are Met)
  [Help: ind.qocal_agentforce_quote_mgmt_setup].
- **No header discounts.** The shipped bundle tells the agent never to apply a header-level discount, only line discounts
  [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent].
- **No action for ramps, rates or usage tiers.** The subagent's action list has none
  [Help: ind.rev_agent_qocal_topic_quote_management]; whether its generic Update Record action can change a tier record was not tested.
  For a ramp, write a custom Apex action (section 4) that passes a group ramp action to Place [inferred]: the steps are in
  [`ramped-quotes/references/build-sequence.md`](../../ramped-quotes/references/build-sequence.md) and the Apex overload in
  [`segment-editing-and-recipes.md`](../../ramped-quotes/references/segment-editing-and-recipes.md).
- **Adding 1,000 or more of a product fails.** The standard `quotingAI__addQuoteLineItemToQuote` flow added a line for quantity 999 and
  returned "Invalid Apex Context while converting Apex Object to JSON" for 1000, 1234 and 1500.5, because it turns the number
  into text with a thousands separator. A copy of the flow that passes `TEXT({!quantity})` added 1000, 1234 and 25000. Telling
  the agent to leave out the separator can't help: the flow adds it [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. [Open: run the copy
  behind an agent action in a conversation]
- The Consumption Management topic needs rate management and usage management turned on
  [Help: ind.qocal_agentforce_quote_mgmt_setup].
- The shipped Revenue Quote Management instructions refuse to create or update a quote when the original action type
  is Renew, and the agent never guesses record ids [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent].

### Reading products out of free text

The **Extract Product Mentions** prompt template finds product names, quantities and attributes in emails, Slack messages and
call summaries, and can be called from an invocable action, an agent action, the Connect REST API or Connect in Apex. Overriding the standard
template changes only its instructions; to ground it with more data, create a Flex template [Help: ind.qocal_extract_product_mentions]. The standard template
gets only the text, not your catalog [Platform behaviour, traced], so match each returned name to a product before adding a line.

## 4. A custom action that prices or places a quote

Two ways to reach Place Sales Transaction (PST) from an agent, with one rule between them:

- **Invoke Place Sales Transaction API** (a Flow action in the Revenue Cloud category) is for **Agentforce Quoting
  flows only**; it is designed for agentic invocation, is not compatible with other flow types, and does not support
  ramp deals or automated processes. From any other flow, use a custom Apex action that calls the API directly
  [Help: ind.qocal_invoke_place_sales_transaction_in_a_flow]. Its input that Help labels Catalog Rates Preferences (described as how the quote or order is priced) takes Force, Skip or System;
  the default is System [Help: ind.qocal_invoke_place_sales_transaction_in_a_flow]. The label looks swapped with the next
  input, Configuration Method, which Help describes as fetching rate card entries (Fetch or Skip)
  [Open: set the input to Skip in an Agentforce Quoting flow and place a line; if `NetUnitPrice` and `TotalPrice` stay null the input skips pricing, if only rate-card entries are missing it skips catalog rates].
- **A custom Apex invocable over `RevSalesTrxn.PlaceSalesTransactionExecutor.execute(graphRequest,
  pricingPreferenceEnum, configurationExecutionEnum, configuratorOptions, contextId)`**; further overloads add catalog
  rates, tax preference, persist preference and group ramp action [Dev guide: apex-class-revsalestrxn-placesalestransactionexecutor].

Recipe, following the shipped attribute-save service
[Repo: unpackaged/post_agents/classes/RLM_AI_ProductAttributeSaveService.cls]:

1. Write a `with sharing` class with one `@InvocableMethod` whose input carries the quote id and the values to change.
2. Build a `RevSalesTrxn.GraphRequest` whose first node is a PATCH of the quote (`RecordResource` plus
   `RecordWithReferenceRequest`) and whose other nodes PATCH or POST the lines or attributes.
3. Call `execute` with `PricingPreferenceEnum.SYSTEM` and `ConfigurationExecutionEnum.SYSTEM` when the change must
   re-run the bundle configurator and pricing; use Force when a reprice must happen whatever changed, Skip when it
   must not (see `pricing-procedures/references/pricing-preference-and-plan-cache.md` for what each does).
4. Read `isSuccess` and `errorResponse` from the response and return a short, user-safe message; the shipped agent
   instructions forbid exposing raw platform errors, stack traces or record ids
   [Repo: unpackaged/post_agents/aiAuthoringBundles/RLM_Revenue_Quote_Management/RLM_Revenue_Quote_Management.agent].
5. Wrap the class in an autolaunched flow and point the agent action at `flow://<FlowApiName>`. Deploy the class and
   flow before publishing the agent, as the shipped order does (classes, then flows, then the authoring bundles, then
   publish and activate). Deploy and assign the agent permission set after publish and activate, because its
   `agentAccesses` compile to a `botDefinition` reference [Repo: unpackaged/post_agents/README.md]. That publish needs
   the action targets to exist is [inferred].

Two shipped details worth copying. The attribute-save service sends Number attributes in a first PST call and Picklist
attributes in a second, because the bundle configurator can derive the number from an existing component and override
a value submitted in the same call [Repo: unpackaged/post_agents/classes/RLM_AI_ProductAttributeSaveService.cls]. The add-line service calls
an existing flow through `Invocable.Action.createCustomAction('flow', name)` and treats a missing action
(`MISSING_RECORD`) as "nothing was added" [Repo: unpackaged/post_agents/classes/RLM_AI_AddProductToQuoteService.cls].

## Verify

- Ask the agent for the 10-line request in section 3 and the eleventh-line case; record both outcomes in the Open tag.
- After a custom action, query the quote: `SELECT ValidationResult, CalculationStatus FROM Quote WHERE Id = '<quote id>'`.
  The Skip measurement was on direct orders, not quotes [Measured: 2026-11-28, 264, scratch]. Whether a Skip call leaves the
  quote needing a Force reprice before an order is [Open: place a quote with `pricingPref` Skip and read `ValidationResult`
  and the line totals; `TransactionIncomplete` or null totals mean a Force reprice is needed, `Complete` with totals means not]
  (see `pricing-procedures/references/pricing-preference-and-plan-cache.md`).
