# Billing setup: payment terms

Read this when choosing payment terms, explaining an invoice due date, or wiring the shipped quote approval's payment-term
picklist to billing. Moved from `SKILL.md` unchanged. Source tags are defined in `.cursor/skills/skill-authoring/SKILL.md`.

A **payment term** (`PaymentTerm`) has one Standard **payment term item**: Period-Based
(invoice date plus a period) or Derive End of Month and Add Period. Only active terms
apply. The order's payment term carries to its billing schedules and sets each invoice's
due date [Help: `ind.billing_payment_terms`] [Help: `ind.billing_payment_terms_usecase`].
Help states two fallbacks for an order without one. The payment-terms article names the org
default. The billing-profiles article says a transaction missing values takes them from its
billing profile (`BillingAccount.PaymentTermId`), then from the account's default billing
profile, and only then from the org default [Help: `ind.billing_billing_profiles_create`].

**As an approval input,** the shipped quote approval reads `Quote.RLM_Payment_Terms__c`, a
custom picklist (Net 30 default, Net 45, Net 60, Net 90), and routes any value other than
Net 30 to the Finance chain [Repo: `unpackaged/post_approvals/flows/RLM_Quote_Smart_Approval.flow-meta.xml`].
How that chain behaves is in `advanced-approvals`. Two gaps sit between the approval and
billing [Repo: `unpackaged/post_approvals`, `datasets/sfdmu/qb/en-US/qb-billing`]:

1. Nothing copies the picklist to `Order.PaymentTermId`.
2. The data plan loads only *Default Payment Term* (30 days, the org default) and *Net 45*;
   Net 60 and Net 90 have no `PaymentTerm` record.

So, by Help's rules above, an approved Net 60 quote's order is due on its billing
profile's term, or the org default, unless something sets the order's payment term. That is inferred; it hasn't been run
through an invoice ([measured-264.md](measured-264.md) → Open).

To make an approved term reach the invoice, create a `PaymentTerm` for each picklist value
and set `Order.PaymentTermId` from the quote when the order is created.
