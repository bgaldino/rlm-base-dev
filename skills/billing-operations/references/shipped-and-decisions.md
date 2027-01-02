# Billing Operations — What the Repo Ships and What to Ask

Read this when planning the operate side of billing: which files and flows this repo has for these stages, what has been run,
and the choices the customer must make. Moved from [SKILL.md](../SKILL.md); the payments, credits and
ledger lines went to [billing-payments](../../billing-payments/SKILL.md).

## What the repo ships for these stages

A snapshot; the files are the source [Repo]:

- Billing flow and settings: `unpackaged/post_billing/` and `prepare_billing` in
  `cumulusci.yml`; detail in billing-setup → `shipped-billing.md`.
- Tax: `datasets/sfdmu/qb/en-US/qb-tax/README.md` (policy, treatment, engine, provider).
- Sequence policies: `tasks/rlm_billing.py` (`CreateSequencePolicies`), gapless numbering.
- Invoice email template: `create_default_invoice_email_template` in `cumulusci.yml`.
- Billing UI (aging, split invoices, journals): `unpackaged/post_billing_ui/`, deployed by
  `deploy_post_billing_ui` (its generator script is a one-shot bootstrap; do not re-run it).
- Backdated billing check: `skills/usage-consumption/scripts/verify_backdated_billing.py`.
- Quote to cash, end to end: `cli quote-to-cash` in the Transaction Data Harness and the
  opt-in `verify_quote_to_cash` CCI task; procedure in `docs/guides/quote-to-cash-runbook.md`.

The quote-to-cash chain was run end to end (quote through an applied credit and payment, Line Level, 2026-11-26; see
`docs/guides/quote-to-cash-runbook.md`). For any other procedure, look in the sub-file that holds it for a dated `[Measured: …]` tag (`T13` to
`T16` in [scheduler-and-invoice-measured.md](scheduler-and-invoice-measured.md)), or for a passage that says the harness measured it. Without either, treat it as not run here.

## Decisions to ask the customer

Ask these, then pick from the options (Help-grounded consequences in the sub-files):

- **How often, on what date, do you invoice?** Sets scheduler frequency, target date and
  invoice date offset. Options: recurring batch run; on-demand from account or order; both.
- **Do invoices post automatically?** Drafts get estimated tax and can be reviewed; posted
  get actual tax. Options: post in the run; post later by the draft-to-posted action.
- **One invoice per account, or per contract or PO?** Invoice group type on each schedule:
  Default, Billing Schedule, or Custom key.
- **Which tax engine and jurisdictions?** The treatment names the engine per product:
  partner or custom engine, Revenue Standard Tax Engine, or imported tax lines.
- **One legal entity or several?** Treatments, tax, periods and journals are per entity.
