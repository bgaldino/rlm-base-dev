# Permission-set and FLS gotchas

Sub-file of [`SKILL.md`](../SKILL.md). Read this when a permission-set deploy fails or silently drops a row, when an
audit reports a missing grant, or when a field-presence or "ready" check is wrong at run time.

## The gotchas table (hard-won)

| Symptom on deploy / runtime | Cause | Fix |
|---|---|---|
| `Invalid field permission field name … Account.ShippingCountry` | Standard compound-address component; not perm-set-FLS-settable | Drop the FLS row; object read covers it |
| Deploy "succeeds" but object perm not in org read-back | Master-detail child (CRUD parent-controlled) | Grant the master object; omit the child |
| An audit finds no grant for `OrderAction`, `OrderItem`, `OrderAction.Type` or `ProductSellingModel.SellingModelType` and predicts a user-mode failure | `OrderAction` and `OrderItem` have no object permissions of their own (no permission set in the org, admin included, has a row for either); access follows `Order`. `OrderAction.Type`, `OrderAction.OrderId` and `SellingModelType` are not permissionable | Grant `Order`, Read on `ProductSellingModel`, `Product2` and `Pricebook2` (the last two are needed before `OrderItem` is readable; see **DO NOT** in `SKILL.md`), and FLS on the permissionable `OrderItem` fields the queries read (for this class `ServiceDate`, `EndDate` and `ProductSellingModelId`); no `OrderAction` or `OrderItem` object row. As a partner community user with no `OrderAction` grant, `RLM_OrderItemContractingUtility` returned what the sales rep got: one Add action, one subscription line, a 12-month term, no error (todo 424) [Measured: 2026-11-30, 264, TSO scratch build with the PRM bundle] |
| `Permission Read X depends on permission(s): Read Y` | Object-perm dependency chain | Add the dependency (read/edit) |
| `Delete X depends on Edit X` | Delete requires Edit | Set `allowEdit=true` on X |
| Field-presence check always false for mixed-case API name | `getMap()` keys are lowercase | Compare `apiName.toLowerCase()` |
| A "priced/ready" signal is null even on success | Field not stamped on that path (e.g. `LastPricedDate`) | Gate on the field the platform actually checks (e.g. `ValidationResult==null`), not a proxy |
