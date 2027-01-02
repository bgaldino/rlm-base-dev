# Org Access Report

`report_org_access` answers three questions about a built org without changing it:

1. Does each user hold every permission set license, permission set and permission set group the
   build meant to assign?
2. Which of those did the org not have, and was that expected for its shape?
3. What does the org offer that the build neither assigns nor has made a decision about?

The third is what you want after a release upgrade or on a new org shape: it lists what is new.

```bash
cci task run report_org_access --org <cci_alias>
cci task run report_org_access --org <cci_alias> -o baseline config/access_baselines/ent.json
cci task run report_org_access --org <cci_alias> -o baseline config/access_baselines/ent.json -o strict true
```

The task is on demand and in no default flow. It runs SOQL queries only.

## What it compares

| Input | Where it comes from |
|---|---|
| What the build assigns | The names of the catalog set every `assign_org_access` step names (`access_set`), and the `api_names` of every `assign_permission_set_licenses`, `assign_permission_sets`, `assign_permission_set_groups` and `assign_permission_set_groups_tolerant` step under the flow (`-o flow`, default `prepare_rlm_org`), including the flows it calls. A task registered in `cumulusci.yml` on one of those tasks' classes counts as well, with its own options (the persona group task, for example). `grant_guided_selling_access` counts for the permission sets in its `api_names`, not for its license and public group. `assign_permission_sets_if_present` counts for the permission sets in its `api_names`. Each step's `when:` is evaluated with this project's flags and the org's edition. A `when:` on a step that calls a flow is ignored, as CumulusCI ignores it: the called flow's steps run on their own conditions. A step with `user_alias` assigns to that persona user. |
| What the build knows beyond that | `config/access_catalog.yml` (below). |
| What the org offers | Its permission set licenses with seat counts, its permission sets (not profile-owned), and its permission set groups. A set or group in a namespace is listed as `namespace__Name`. A name in a step stands for the item of that name with no namespace; only when the org has none does it stand for the namespaced items of that name, and holding any one of them counts. Baselines list items in the same form, so regenerate a baseline saved before a change to it. |
| What the users hold | The assignments of the running user and of each persona alias a step names. A permission set a user holds only as a member of a group is not counted as assigned on its own. When several active users share an alias, the alias counts as holding only what all of them hold. A name that stands for several packaged items of that name is met when each of those users holds one of the items, not necessarily the same one, which is how the assignment step decides it. |

The flags are the ones in `cumulusci.yml` when the task runs. To report on an org built with other
flags (a build with `tso` or `billing_portal` on, for example), set the same flags in `cumulusci.yml` before running the task; it has no option for them.

## States

Every name a step assigns gets one state per user:

| State | Meaning | Needs attention |
|---|---|---|
| `assigned` | The user holds it. | |
| `flag_off` | No step that assigns it runs with these flags. | |
| `skipped_absent` | Its step runs, the org does not have it, and the catalog lists it as `when_available`. Also a set of the [guided selling step](#guided-selling-access-for-the-sales-rep) when the org lacks something that step gives with it. | |
| `undetermined` | The task could not tell whether a step runs: its `when:` reads a flag or org attribute the task does not have, or uses something other than `and`, `or`, `not`, `==`, `!=` and literals. | |
| `missing` | Its step runs and the org does not have it. | yes |
| `not_assigned` | Its step runs, the org has it, the user does not hold it. | yes |
| `no_seat` | As `not_assigned`, and the license has no free seat: the license itself, or one a permission set or group needs that the user does not already hold. A name that stands for several packaged items counts only when every one of them needs such a license. It is judged per user: where several share an alias, every user who lacks the name must be blocked this way, and one who could still be assigned makes it `not_assigned`. | yes |
| `skipped_no_seat` | Its step runs, the org has it, the user does not hold it, and it is a `when_available` name whose license has no free seat (as for `no_seat`), which the build skips. Also a set of the guided selling step that the user lacks, when its license is full and the user does not hold it. | |
| `no_such_user` | The step names a persona alias no active user has. | yes |

The task logs a count per state and a warning line for each name that needs attention, with the
flow steps that assign it.

## The catalog

`config/access_catalog.yml` holds three judgements about names, and the sets the build assigns
(next section). Each judgement block has a `kind` (`license`, `permission_set` or `group`), a `reason` and `names`.

| Tier | Meaning |
|---|---|
| `when_available` | A step assigns it, and an org without it is fine. Without this entry the name reads `missing` on such an org. Today these are the licenses, permission sets and groups that come with a Trialforce template org, the two promotions permission sets, the sales rep's Omnistudio permission set (see [Guided selling access for the sales rep](#guided-selling-access-for-the-sales-rep)), the AI Skills manager license and permission set (on the standard enterprise scratch shape; not measured on every edition), the Headless Toolkit permission set that an `mcp` build assigns, and the Unified Catalog admin group (its license has a single seat on the standard scratch shapes). |
| `implied` | The user holds it although no step names it, because another assignment brings it. Kept out of the "offered but not named" list. |
| `ignored` | Known and deliberately not assigned. Kept out of the same list. The `reason` says why. |

A name a step assigns that the catalog does not list is required. `tests/cci_tasks/test_access_catalog.py`
fails when a `when_available` name is assigned by no step, or when a step assigns a name the catalog
calls `implied` or `ignored`. A set whose step is under an on-demand flow (`promotions_permission_sets`,
assigned by `prepare_promotions`) is not part of the default report: those of its names the org has show as offered
and unnamed until you run the report with `-o flow prepare_promotions`, and they are not called stale. A new default
build has `PromotionDesignerBasic` and not `RevPromotionsManagement`.

## Assigning from the catalog

The platform's licenses, permission sets and groups are assigned by `assign_org_access`, one step per
set of the catalog's `sets`. Three exceptions: [the sales rep's guided selling access](#guided-selling-access-for-the-sales-rep),
`OmniStudioAdmin` and `ProductCatalogManagementAdministrator`, which `prepare_guidedselling` step 1 assigns to the build user by `api_names`,
and `force__HeadlessToolkitManage`, which `prepare_mcp` step 6 assigns to the running user only where the org has it. The read-back
and no-seat skip in the table below are this task's and do not apply to step 6, which fails on any refusal.

```yaml
# config/access_catalog.yml
sets:
  clm_licenses:
    kind: license
    names: [AIAcceleratorPsl, ...]

# cumulusci.yml
task: assign_org_access
when: project_config.project__custom__clm
options:
  access_set: clm_licenses
```

The step's `when:` still decides whether it runs. When it runs, the task reads the org first:

| The name | What happens |
|---|---|
| Is on the org and the user holds it | Left alone. |
| Is on the org and the user does not hold it | Assigned, then read back. An insert the org accepted that the read-back does not show fails the task. |
| Is not on the org and the catalog lists it as `when_available` | Skipped and logged. |
| Is `when_available` and the org refuses it because a license has no free seat: the license itself, or a permission set or group that needs it | Skipped and logged as a warning. The warning carries the org's reason. A name that is not `when_available` fails the task here, as any other refusal does (unless `-o tolerant true`). |
| Is not on the org and is not `when_available` | The task fails before it assigns anything, naming it. |
| Is in a batch of 200 the org fails or does not answer | The sending stops there and that batch is not sent again. What earlier batches assigned is still read back and reported, then the task fails. |
| Is refused by the org for another reason | The task fails after the read-back, with the org's reason. `-o tolerant true` logs it as a warning instead; the three every-build steps for the template org's licenses and permission sets (`tso_licenses`, `tso_member_permission_sets`, `template_permission_sets`) set it, so a refusal on an org of another edition does not fail the build. |

`-o user_alias <alias>` assigns to every active user with that alias in place of the running user.
A step may name several aliases, as a list or a comma-separated string; the report reads each as its own assignee.
`recalculate_permission_set_groups -o access_set <group set>` takes the same names, and leaves out a
`when_available` group the org lacks. It finds groups by name with no namespace, so it refuses a set
that names a packaged group (`namespace__Name`).

A name written without a namespace stands for the item of that name with no namespace or, when the org
has none, for the packaged items of that name. A user who already holds one of those is left alone:
the others are not assigned on top.

The permission sets this repository deploys keep their own `assign_permission_sets` steps and
`api_names` lists in `cumulusci.yml`: each is deployed by the step before it, so it does not vary by org.
`RLM_Guided_Selling_Seller` is the exception below.
A set in the catalog cannot hold a name the catalog calls `implied` or `ignored`, and
`tests/cci_tasks/test_access_catalog.py` fails when a step names a set the catalog lacks or a set is named by no step.

Both tasks read `config/access_catalog.yml` and take no option for another file, so the report always
states what the steps assign.

The org refuses a permission set or group whose license is full with the same `LICENSE_LIMIT_EXCEEDED`
code it gives for the license; for a group it comes beside `FIELD_INTEGRITY_EXCEPTION`. The task reads
only those answers as a seat skip, each for its own kind: the limit code beside any other code is a refusal. A group refused for
a full license and for a permission its user license does not allow gives the same two codes, so read the
warning's reason. The report reads seats from the permission set license of each permission set, and of a
group's permission sets; a refusal for a license it cannot see that way shows as `not_assigned`. Assigning a permission set
takes a seat of its license for the user when one is free. [Measured: 2026-12-21, 264, enterprise scratch
shape, a one-seat license held by another user]

### Guided selling access for the sales rep

`grant_guided_selling_access` gives the sales rep `OmniStudioDesigner`, `OmniStudioExecution`,
`RLM_Guided_Selling_Seller` and the public group `RLM_Guided_Selling_Sellers` in one all-or-none request,
because with only some of them guided selling fails
([Access for sellers](../../unpackaged/post_guidedselling/README.md#access-for-sellers)). When the license
is full, the only error besides the rolled-back rows is the license's `LICENSE_LIMIT_EXCEEDED`, and nothing
is assigned. [Measured: 2026-12-26, 264, enterprise scratch shape, with another license that was full]

The report follows the task: when the task leaves the user out, each of the two sets that the user lacks reads as skipped, not only the one that
needs the license, and `-o strict true` without a baseline does not fail for them.

| On the org | A set the user lacks reads |
|---|---|
| No free seat, and the user does not hold the license | `skipped_no_seat` |
| No `OmniStudioDesigner`, or no `OmniStudioExecution` | `skipped_absent` |
| Neither of these | `not_assigned`, which needs attention |

`RLM_Guided_Selling_Seller` is this repository's to deploy, so an org without it reads `missing`. A license
that a release renamed reads as absent too. A comparison with a baseline shows it: a set that is newly skipped, for
either reason, is a difference, and with `-o strict true` a difference fails the report. The report does not read public groups, so it says nothing about the
membership.

## Offered but not named, and baselines

The report lists what the platform or a package put on the org that no step assigns and no catalog
entry covers: every such license, every permission set that is not custom or that has a namespace (an
installed package's sets are custom), and every group that has a namespace. On a standard Enterprise
scratch org that is a few hundred names, mostly other products', so the count alone says little. A baseline makes it useful.

A baseline is a saved copy of that list, and of the names skipped as absent or for want of a free seat, for one org shape.
`config/access_baselines/ent.json` is the baseline of a default build on the standard Enterprise
scratch shape. With `-o baseline <path>` the task reports only the differences:

| Difference | Usual cause |
|---|---|
| New on the org, in no step or catalog entry | A release added a license, permission set or group, or the shape gained a feature. Decide for each: assign it (add it to a set in the catalog), or add it to the catalog as `ignored` with the reason. |
| In the baseline, now gone from the org or named | The release or shape dropped it, or a step now assigns it. |
| Now skipped as absent / no longer skipped | A `when_available` name appeared on or disappeared from this shape. One that disappears takes the other set of the guided selling step with it. |
| Now skipped for want of a free seat / no longer | A seat count changed, a step now assigns a second user the same one-seat license, or something else took the seat. A baseline saved before this list existed has no `skipped_no_seat` key, and nothing is compared for it. |

After deciding, save the new state with `-o write_baseline <path>`, read the diff of the file, and
commit it with the list or catalog change. To baseline another shape, write a new file for it the
same way.

## Options

| Option | Default | |
|---|---|---|
| `flow` | `prepare_rlm_org` | The flow whose assignment steps are read. |
| `baseline` | none | Baseline to compare with, relative to the repository root. This and `write_baseline` must stay inside the repository. |
| `write_baseline` | none | Write this org's result as a baseline: a `.json` file directly under `config/access_baselines/`. Refused while any name is `undetermined`. |
| `strict` | `false` | `true` fails the task when a name needs attention, any name is `undetermined`, or the org differs from the baseline. |
| `output_dir` | `.access/<org name>` under the output folder | Where `snapshot.json` (what the org offers and the users hold) and `report.json` (every name with its state, the offered-but-not-named lists, the baseline differences) are written. A relative path is taken from the current folder. The default `.access/` folder is git-ignored; a folder you name may not be. |

## Related

- [Revenue Cloud Permissions Reference](revenue-cloud-permissions.md): what each assigned license,
  set and group is for.
