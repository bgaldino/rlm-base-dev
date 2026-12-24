# Discounts and Approvals per Round

Read this when changing a round's discounts and you need the line editor's own section, when a cloned round's
approval fields look wrong, when deciding between a new round and a resubmission of the same quote, or when a
step you expected Smart Approvals to skip goes to review. Parent: [quote-negotiation-rounds](../SKILL.md).
Approval design is `advanced-approvals`.

## Discounts

A clone starts with the previous round's line discounts [Measured: 2026-11-10, 264]. Change
them in the line editor; `transaction-line-editor` → `runtime-behavior.md` covers:

- bulk edit (select lines, edit one cell, the value goes to all selected) in section 2;
- Help says column filters cover parent lines only (a child-name search returned the child's whole bundle [Measured: 2026-11-29, 264, fresh scratch]; `transaction-line-editor` → `runtime-behavior.md`), and Group By works in the TLE only, in sections 2
  and 3;
- a header discount measured applying twice (19% for 10%) with an active procedure plan
  and `skipOrgSttPricing` on, in section 5.

Per-line discounts are what the repo's approval level reads: the approval-flags overlay sets
each line's level from its discount on every reprice (`advanced-approvals` → What the repo
ships). Reprice each round before submitting it.

## Approvals

- **What a clone does:** no submission and no work items on the clone
  [Help: `ind.qocal_clone_quotes_and_orders`; Measured: 2026-11-10, 264]. The repo's
  `RLM_Approval_Status__c` came over blank while `RLM_Approval_Level__c` (a roll-up of the
  cloned lines) came over set [Measured: 2026-11-10, 264]. So a cloned round shows a level
  and no status until it is submitted. The clone module has no reference to an approval status or
  `IsSyncing` (keyword search; the save through Place Sales Transaction was not traced); whether a custom status field comes back blank depends on whether the context
  definition maps it and whether it is editable, and the platform's defaulting on save was not
  traced [Platform behaviour, traced in part].
- **The previous round stays as it was.** Its submission is untouched by the clone; a
  measured clone and its source were both in progress at once [Measured: 2026-11-10, 264].
- **Resubmission vs Smart Approvals.** Smart Approvals compares a resubmission with the
  *previous submission* and skips steps whose conditions still hold
  [Help: `ind.approvals_smart_approvals`]; measured, a step is skipped only when the new value
  is no further past the limit than the approved one, so a higher level still meeting a `>`
  condition goes to review (direction rule: `advanced-approvals` → `limitations.md` → Smart
  Approvals) [Measured: 2026-11-12, 264, scratch; Number conditions, `>` and `<` only]. It is turned on per approval step, Use Smart
  Approval [Help: `ind.approvals_turn_on_smart_approvals`]; the repo's four steps set
  `CanUseSmartApproval` [Repo: `unpackaged/post_approvals/flows/RLM_Quote_Smart_Approval.flow-meta.xml`].
  Its eligibility rules (earlier submission Rejected or Recalled, reached at least 2 steps,
  at least one step approved, same flow version) are in `advanced-approvals` → `limitations.md`.
  After a full approval, the next submission is a new request, not a resubmission (same file).
  A round that is a new quote has no previous submission, so its first submission is a new
  request; that is inferred from those rules and from the measured clone having none.
  - Use **clone per round** when each round's numbers must be kept.
  - Use **revise and resubmit the same quote** within a round (the customer pushes back,
    the rep adjusts) to get Smart Approvals, before the round is fully approved. A quote whose
    submission has only one step (in the repo, a level-1 quote on Net 30 creates only the Manager item) can't
    qualify.
