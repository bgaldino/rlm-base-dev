# Contract Record Behaviors

Read this when a contract record, its roles or its signature status does something a builder
did not expect. Parent: [salesforce-contracts](SKILL.md). Facts tagged `[Platform behaviour,
traced]` come from reading the 264 platform source and were not run.

## ContractContactRole

- Fields on a 264 org: `ContractId`, `ContactId`, `Role`, `IsPrimary` and system fields. The entity is not
  customizable, not Apex-triggerable and not workflow-enabled, so it takes no custom fields, triggers or
  record-triggered automation; the sales-side `OpportunityContactRole` is customizable and triggerable
  [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. If a model needs extra attributes per role (a lease role with its
  own access, say), keep them on a custom object related to the role's Contract and Contact.
- One contact can hold several roles on one contract: each is its own record. Contract, Contact and Role form
  the unique key [Open: the `ContractContactRole` object reference is not in the 264 snapshot; unique key not run].
- [Open: community users can create role records only through the API; not run.]
- There is no `ContractContactRelationship` object: an `EntityDefinition` query for `Contract%Relationship%` and `ContractContact%` returned only `ContractContactRole` [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].

## E-signature status mapping

The Update Envelope Status action maps the envelope's final status to a contract state. Completed to Signed and Declined
to Signature Declined are in [Help: `ind.sf_contracts_default_contract_states_and_predefined_contract_actions_relationship`];
the Voided row is not in that article (only Revoke Signature returns a contract to Negotiating there):

| Envelope | Contract state |
|---|---|
| Completed | Signed |
| Declined | Signature Declined |
| Voided, whatever the reason | Negotiating [Platform behaviour, traced] |

An expired envelope is a void (its status changes to Voided) [Help: `ind.sf_contracts_default_electronic_signature_envelope_configurations_for_contracts`],
so the contract returns to Negotiating, not Contract Expired; the only path to Contract Expired is system expiration from
Activated [Help: `ind.sf_contracts_default_contract_states_and_predefined_contract_actions_relationship`, state transitions table]. On void the updater copies DocuSign's reason into `DocumentEnvelope.FinalStatusReason`
(a string) [Platform behaviour, traced]. `DocumentEnvelope.Status` values on a 264 org: Sent, Delivered, Declined, Voided,
Completed [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. There is no setting to change the target state [Platform behaviour, traced].
To separate expiry from a revocation, add a state and a transition and a flow keyed on `FinalStatusReason`
([content-and-migration.md](content-and-migration.md)) [Open: not built; whether a record-triggered flow on `DocumentEnvelope`
fires and whether the second status change in the same transaction is accepted. The object is customizable and Apex-triggerable
on a 264 org (measured); flow support is not].

## Quote-to-contract start date

`createContract`, called by the quote-to-contract flow override in Revenue Settings, defaults `StartDate` to the GMT calendar
date, not the user's or the org's. For a user east of UTC in the early hours the default is yesterday. The start date is the
earliest line start only when that is earlier than the GMT date. `StartDate` stays editable on a Draft contract and `EndDate`
recalculates when `ContractTerm` is set [Platform behaviour, traced]. To default to local
time, clone the quote-to-contract flow and correct the date after the action [Open: not built; whether a before-save flow on
Contract fires for `createContract` inserts].

## Quote state after contract creation

Creating a contract from a quote modifies the quote and all its lines in the same second and sets
`Quote.ValidationResult` to `TransactionIncomplete`, while `CalculationStatus` stays `CompletedWithPricing`.
Create Order then refuses the quote ("We couldn't create the order because the prices aren't updated. Click Reprice
All and try again."), and the quote page shows "The prices aren't up to date or the validation isn't complete."
One Force reprice (Place Sales Transaction, `pricingPref` Force, `configurationMethod` Skip) sets `ValidationResult`
to null, after which a single order creation from the quote succeeds. Reprice and wait on `ValidationResult`, not
only `CalculationStatus`, before ordering a quote that has a contract
[Measured: 2026-11-28, 264, scratch org built from main]. The same field on Order gates large-deal order activation:
[troubleshooting: large-deal-preprocess-reference](../troubleshooting/large-deal-preprocess-reference.md).

## Order contract flow ships Draft

[Repo: force-app/main/default/flows/RLM_Order_Contract_Creation_and_Association.flow-meta.xml] is a
record-triggered after-save flow on Order (Update). Its entry filter fires when the order has no `ContractId`
and the prior `StatusCode` was not Activated. It reads the contract information (term, end date, action and
subscription counts) and skips orders with no subscriptions or with no new or renew actions, so amend-only
orders are skipped. Otherwise it creates a Contract (from the quote's opportunity when there is one),
activates it, links it to the order and adds an Application Usage Assignment. A failed contract-information
read ends in a Custom Error that rolls back the order save.

It ships `<status>Draft</status>`, and nothing in the build activates it ([Repo: cumulusci.yml] has no step
for it). It was Active until a bulk 2025-08-29 commit (a2c3d4e5f) set it to Draft with no recorded reason. A
built org therefore gets no contract from this flow on order activation. Do not activate it without the checks
below.

[Open: whether the flow is safe to activate. Control: on a disposable scratch org, activate it and confirm (1)
a Contract is created and linked on an order's Draft to Activated change, (2) a bulk save of several orders
creates one contract each with no governor error, (3) the Custom Error path blocks the save when the
contract-information read fails, and (4) order activation, including large-deal orders, still completes.]
