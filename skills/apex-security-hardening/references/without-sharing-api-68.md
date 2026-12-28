# `without sharing` at API 68: the repository's classes, and testing it

Sub-file of [`SKILL.md`](../SKILL.md). The rule and its measurement are in `SKILL.md`, *`without sharing` at API 68 needs an
explicit system-mode read*. Read this before changing one of these classes, or before writing a test for one.

- Repo state: the non-test `without sharing` classes (two test classes, `RLM_AccountUtilitiesTest` and
  `RLM_AccountUtilitiesCommitmentTest`, also declare it) are `RLM_DFOTenantProvisioningCallout` and
  `RLM_BillingScheduleGroupService.HiddenBillingAccounts` (already explicit), `RLM_ARC_AssetValidator`
  (five validation reads `WITH SYSTEM_MODE`; the one display query is `WITH USER_MODE`, and blockers the user
  cannot see are returned only as `hiddenBlockedAssetCount`; the id lists still carry hidden ids, names and dates do not; a user without Asset read gets every blocker counted hidden) and `RLM_AccountUtilities` (every query explicit;
  the two `UserPermissionAccess` reads stay plain because they describe the running user), and
  `RLM_FavoriteInvocable.RunRowStore` (every query and write names system mode), and `RLM_ConstraintNodeStatusHandler` (trigger work; every query
  names system mode, and `RLM_ConstraintNodeStatusHandlerTest` pins the object access, not the sharing) [Repo: unpackaged/post_constraints/classes/RLM_ConstraintNodeStatusHandler.cls, force-app/main/default/classes/RLM_DFOTenantProvisioningCallout.cls, unpackaged/post_billing_ui/classes/RLM_BillingScheduleGroupService.cls, unpackaged/post_utils/classes, unpackaged/post_large_stx/classes/RLM_FavoriteInvocable.cls]. Sweep with `rg -n "without sharing" force-app unpackaged`; it also matches comments, five flow descriptions and one README row, which are not declarations.
- Test seam: a `runAs` test can only reproduce this on an object whose org-wide default is Private, which is
  an org setting a test cannot set, so the repo's unit tests do not pin it. Reproduced in a throwaway test:
  a Standard User holding the billing permission set license and permission set, one BillingAccount owned by
  another user. In a `without sharing` class at API 68 the plain count was 0, `WITH SYSTEM_MODE` was 1,
  `Database.countQuery(..., AccessLevel.SYSTEM_MODE)` was 1, and a `with sharing` plain count was 0
  [Measured: 2026-11-28, 264, scratch org]. The user needs the billing permission set license, or the query
  fails with "Access to entity denied" before sharing is reached.
