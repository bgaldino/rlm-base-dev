# Multi-version orgs

Progressive-disclosure sub-file of `skills/expression-sets/SKILL.md`. Which version executes, and how the tools edit, re-rank, overlay, import and deploy on a set with several versions.

## <a name="multi-version-orgs"></a>Multi-version orgs

An expression set can hold several versions, several of them **active at once**,
and the runtime runs one: the **highest Rank** among enabled versions whose start/end
windows cover the call's effective date [Dev guide:
`sforce_api_objects_expressionsetversion`] [Measured: 2026-11-24, 264, QB scratch
build, disposable sets]. Among versions with no Rank the **earliest created** ran
[Measured: 2026-11-25, 264, QB scratch build, disposable sets]; that state is
reached by one route measured, a Metadata deploy of an Active version with no `<rank>`, which
succeeds and leaves `IsActive` true and `Rank` null [Measured: 2026-12-18, 264.15.6
(USA1016), ent-r1 harness build], because activating a version with no Rank through
the sObject or Connect is refused (see *A version with no Rank cannot be cycled*).
Two active versions cannot share a numeric Rank: a deploy that sets a Rank already in
use is refused ("Assign a unique rank to expression set version …") [Measured:
2026-11-24, 264, QB scratch build, disposable sets] [Measured: 2026-12-18, 264.15.6
(USA1016), ent-r1 harness build], and so is enabling one by record update ("N rank is
already in use"; see
[`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md)),
so the equal-Rank tie has no measured case. The tools resolve it
with `skills/expression-sets/scripts/expression_sets/_guards.py::executing_version`, using now as the date. An
upgraded org can carry `RLM_DefaultPricingProcedure` as such a chain: v1 to v4, v1,
v3 and v4 active, v4 executing, with the ramp-uplift child named `Uplift` in v1 to v3
and `CompoundUplift` in v4 [Measured: 2026-09-03, 264, upgraded org]. Before any
edit, list the versions:
`SELECT ApiName, VersionNumber, IsActive, Rank, StartDateTime, EndDateTime FROM ExpressionSetVersion WHERE ExpressionSetId = '<9QL>'`.

- **Edit the executing version.** A constant written into a lower version changed no
  price; written into the executing one it changed every price [Measured: 2026-09-03,
  264, upgraded org]. Use
  `set_step_formula.py`: it targets the executing version unless
  `--version-api-name` names another (and warns then), selects the step by `--step`
  or by its version-stable `--parent-step`, runs the deactivate → Tooling
  `Metadata` PATCH → reactivate lifecycle (reactivating even if the PATCH fails,
  since a Tooling sObject update is atomic), and exits 1 when the read-back formula,
  the version state or any referencing `ProcedurePlanDefinitionVersion.IsActive`
  differs from what it should be.
- **A version with no Rank cannot be cycled.** The sObject and Connect surfaces
  refuse to activate a version without a Rank ("Enter a valid rank to enable …")
  [Measured: 2026-11-25, 264, QB scratch build, disposable sets]; a Metadata deploy of
  an Active version with no `<rank>` is the one route that creates an active null-Rank
  version, and that version can then be deactivated by sObject update, and given a
  Rank while inactive [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness
  build]. So the toolkit mutators with activation on
  (`set_step_formula`, relabel, import, overlay), `activate_expression_set --activate`,
  the whole-set delete (its rollback reactivates) and the CCI import, overlay and
  delete tasks refuse a null-Rank version before any write. Give it a Rank first, or
  run without activation. The CCI `ManageExpressionSets` tasks
  (`activate_expression_sets`, `activate_prm_expression_sets`,
  `activate_procedure_plan_expression_sets`, `manage_expression_sets`
  `activate_version(s)`) do not pre-check: they only set the status, so a null-Rank
  version fails at the platform's refusal with nothing else written for it. An
  sObject update of `Rank` works on an inactive version; an active one refuses every
  update except setting `IsActive` false ("An enabled Expression Set Version cannot be
  updated/deleted."), so deactivate it without cascading, set a numeric Rank (higher
  than every other active version's if it should execute; equal Ranks are refused)
  and activate it again without cascading [Measured: 2026-11-25, 264, QB scratch
  build, disposable sets].
- **An overlay sends every version.** `apply_expression_set_overlay` PATCHes the
  whole GET, which succeeded when the versions carried their own labels and was
  rejected on a version-name collision when the GET returned one name for both; an
  sObject update of `Name` does not change the name the GET returns [Measured:
  2026-11-25, 264, QB scratch build, disposable sets]. Both surfaces refuse that
  before any write, and refuse while any version other than the executing one is
  active, since the run deactivates only that one. [Open: whether a PATCH that
  rewrites an active version is accepted; settle it with an overlay on a disposable
  set with two active own-label versions, guard bypassed.] With no version named,
  the overlay edits the executing version.
- **A whole-set import works in one shape only.** On a multi-version set both
  `import_expression_set` surfaces allow only a payload with exactly one version,
  the one the import targets, and no other version sharing its label; everything
  else is refused before any write. Two-version payloads failed (named alike:
  version-name collision; target first with the other version renamed in the
  payload: duplicate `CalculationProcedureId`) [Measured: 2026-11-24, 264, QB scratch
  build, disposable sets], and a one-version payload failed whenever another
  version's `Name` equalled its label and succeeded otherwise, including on versions
  deployed with their own labels [Measured: 2026-11-25, 264, QB scratch build,
  disposable sets]. [Open: the platform's answer to a two-version payload on
  versions with their own labels; the guard refuses it first, so settle it with a
  raw Connect PATCH on a disposable set.] Platform version chains share one label.
- **A deploy is read back.** `activate_and_deploy_expression_sets` fails when a
  deployed repo version is missing, sits under a different `VersionNumber` than the
  package, is inactive, or is not the version that executes, and when the version it
  merged an overlay into stored other steps or variables than it sent. The deploy handler
  matches versions by number, and its code path suggests such a version can be
  skipped silently [Platform behaviour, traced]; the one construction measured (lower
  version deleted, `_V1` redeployed at the freed number) failed the deploy loudly
  instead [Measured: 2026-11-24, 264, QB scratch build, disposable sets]. The
  read-back reports any mismatch either way. When it fails, the deploy is already
  applied and the step cannot be re-run on a built org (the redeploy is refused:
  "You can't update the expression set version … because it's active") [Measured:
  2026-11-24, 264, QB scratch build]: run the build's remaining steps after it, in
  order (`cci flow info prepare_rlm_org` lists them; a build-harness `resume` restarts
  at the failed step, so it would re-run it) and, if the wrong version executes, edit
  or re-rank the executing version (`set_step_formula.py` for formulas). If overlay steps
  are missing, add them first with `apply_expression_set_overlay` (for the approval steps,
  `prepare_approvals_pricing`): no later step does. For future
  builds on an org whose chain is known, set the check to warn: `-o version_check
  warn` on `cci task run activate_and_deploy_expression_sets`, or `-o
  activate_and_deploy_expression_sets__version_check warn` on `cci flow run
  prepare_rlm_org`. The read-back is not a way to audit a built org. Toolkit detail:
  `toolkit-scripts.md` → *Multi-version expression sets*.

## Zero-downtime cutover

`[Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build]`

- Deploy version N+1 of the same expression set with a unique Rank higher than every active
  version in the target, either Active (takes over at deploy) or Inactive (activate at cutover).
  Measured with versions that set no start or end date; the executing version is the highest
  Rank among those whose windows cover the call's date (see the top), so a version with a future
  start does not take over at deploy and deactivating N+1 does not restore a version whose end
  has passed [inferred]. The plan and settings reference the set, so nothing is repointed. The cutover has no
  window only when no active procedure plan version references the set; if one does, the plan lock applies
  ([`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md) section 2, plan-lock bullet): deactivating the plan version for the deploy makes pricing
  fall back to the Revenue Settings default procedure until it is reactivated, so that cutover has a
  window [inferred]. The old version stays active as a fallback (deactivate N+1 to fall back, if N's window still
  covers the date). While N and N+1 are both active the overlay tools refuse (see above), so
  deactivate N before `apply_expression_set_overlay`, and read the result back with the Rank
  query in the skill's **Org read-back**.
- The source copy of the current version must stay Active and unchanged. A whole-definition
  package carrying that version edited, or Inactive on its own, is refused as a whole ("You can't
  update the expression set version ... because it's active"). One that carries it Inactive together
  with a new Active version is refused with a different message, `LatestVersionSnapshotId not found
  for expressionSetDefinitionId: ...` `[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness
  build]`; see [`metadata-vs-connect.md`](metadata-vs-connect.md) → *Activating a new version by
  deploy*.
- Deploying only the new version component works (Active, higher unique Rank, took over at once)
  [Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build]; on 264.15.6 it deployed Active at the
  higher Rank and read back both versions active [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness
  build], with no pricing call made. The refusals for the other shapes, by build:
  - 264.15.6: an edited active version alone, or a package carrying it Inactive alone, gives "You can't
    update the expression set version ... because it's active"; a new version whose Rank is already in use
    gives "Assign a unique rank to expression set version ... and try again"; a definition with its
    `<usageSubtype>` line removed gives "You can't update the usageSubtype. Change the usageSubtype to
    RevenueCloud and try again."
  - 264.15.3: the 12-16 record logged a refusal worded "couldn't update the value in the Usage Subtype
    because the expression set has one or more active versions" for the edited-alone and the Rank-in-use
    shapes. The package for each was not kept, and no 264.15.6 shape reproduced that wording. Treat it as
    a Rank or active-version conflict, not a Usage Subtype problem.
    `[Open: whether a shape other than those above, or the 264.15.3 build, raises the Usage Subtype message.]`
- `[Open: effective-dated cutover (future StartDateTime plus higher Rank) and the active-plan
  route were not run; the plan lock is stated once in
  [`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md)
  section 2.]`
