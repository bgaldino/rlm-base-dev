# Redeploying an Approval Flow — When It Makes a New Version

Read this when a rerun of a deploy added a flow version you did not expect, before deploying an approval flow as Active to
a production org, or when generating an approval data flow that must redeploy without a new version. Parent:
[advanced-approvals](../SKILL.md); the check itself is in its Validation Checks and Org read-back.

A rerun is idempotent only if no flow gets a new version. An mdapi redeploy of an unchanged autolaunched flow (a
generated approval data flow) made a new version every time until the file was byte-identical to a retrieved copy; the
approval orchestration redeployed without a new version [Measured: 2026-11-12, 264].

## What counts as a changed file

The deploy compares the file with the stored form, where named lists (formulas, constants, text templates, decisions,
assignments, stages and similar) are sorted by name ignoring case; the file is read in its own order and strings must
match exactly, so a file whose named lists are out of name order, or whose strings differ, counts as changed [Platform
behaviour, traced]. Which property differed in the measured run is not established, and a numeric literal compares as
a number (other numeric properties were not audited), so the trace gives no support for a `0.0` rule for those
literals; a string-typed value holding a number would differ on `0` versus `0.0`.

## When a deploy makes a new version

An Active latest version plus an identical file creates no version; for a file deploy of an unversioned flow name, a
changed file over a Draft (or InvalidDraft) latest version overwrites it in place and one over an Active or Obsolete
latest version creates a new one; a versioned name uses a separate path (not traced to a rule); a change set always
creates a new version; a deploy requesting Active over a non-Active latest version counts as changed. A deploy that
does not request Active compares against the stored status, so a status-only change to Draft over an Active flow is
not a change [Platform behaviour, traced]; measured, it created no version and the flow stayed Active [Measured:
2026-11-12, 264, scratch].

## Deploying as Active

Deploying an approval flow as Active in a production org needs the org setting that lets flows deploy as active (the
repo's Apex test skip messages call it Deploy-as-active); a non-production org allows it regardless. Without it,
deploy as Draft and activate separately [Platform behaviour, traced; production gating is not measured]. In a scratch
org built by this repo the setting read off (Metadata API field `enableFlowDeployAsActiveEnabled` in FlowSettings;
false on a fresh never-built org too [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]); a changed approval
orchestration deployed as Active still became the new Active version and the old one became Obsolete, and an unchanged
redeploy as Active created no version. A redeploy with only the status changed to Draft over an Active flow also
created no version and did not deactivate the flow [Measured: 2026-11-12, 264, scratch; non-production].

## Orchestrations, and what to do

Steps inside orchestrated stages keep their saved order, a possible reason an orchestration redeploys unchanged; that
is not proven for the measured run. For a new or generated flow, deploy it, retrieve it and commit the retrieved form.
Compare `SELECT VersionNumber, Status FROM Flow WHERE Definition.DeveloperName = '<flow>'` (Tooling API) before and
after a rerun. A new version of the approval orchestration flow also ends Smart Approvals eligibility for
resubmissions [Help: `ind.approvals_smart_approval_limitations`].
