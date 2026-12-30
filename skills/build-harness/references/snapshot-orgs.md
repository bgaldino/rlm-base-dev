# Orgs from a scratch org snapshot

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this before taking a snapshot, creating an org from one, or
diagnosing one that fails. After a `run --snapshot`, do the read-back in SKILL.md, *Org read-back*.

## Start an org from a snapshot

A scratch org snapshot is a point-in-time copy of a built org. `run --snapshot` creates an org from
one and runs `prepare_snapshot_org` (repairs only) instead of `prepare_rlm_org`. Use it for demos,
test runs and A/B comparisons. **It is never evidence that a build works**: no data or metadata load
runs except the repairs. The org's data and most of its metadata are what the snapshot's commit built,
but what the repair steps deploy (agents, two scheduled flows, Large Transaction settings) comes from
the current checkout.
When that mix matters, as in an A/B comparison, run from the snapshot's commit.

1. Take the snapshot once, from a kept, finished build on the same dev hub. Confirm with the user
   first: a dev hub has few snapshot slots (check `ActiveOrgSnapshots` and `DailyOrgSnapshots` with
   `sf org list limits --target-org <dev hub>`). Whatever the source, check the snapshot with one org
   before relying on it. On the one dev hub measured, only snapshots of sources on an org shape that
   sets `instance`, such as `ent-r0`, worked, and every snapshot of a source on an instance the dev hub
   chose failed, whatever the source's release (see **When an org from a snapshot fails**). Where the
   dev hub can target an instance, a pinned source is therefore the option to try first [Open: confirm
   on a second dev hub or release]. Instance targeting is not available on every dev hub
   [owner, 2026-12-18].
   In `scripts/build_harness/scenarios.json` only the `cdo-template`, `pde` and `pde-dev-r1` profiles use a
   shape that sets `instance`, and a snapshot of an org on any of them has not been tried (`ent-default` uses `ent`).
   For another one that does, add it to a copy of that file and pass `--scenarios-file <copy>` (see
   [Keep an org for a multi-day build](org-lifetime-and-parallel-runs.md#keep-an-org-for-a-multi-day-build)):

   ```json
   {"scenario_id": "ent-r0-snap", "org_shape": "ent-r0", "org_alias_prefix": "harness-ent-r0-snap",
    "days": 1, "flag_overrides": {}}
   ```

   Never take the snapshot of an org that was itself created from a snapshot (see **When an org
   from a snapshot fails**).

   ```bash
   sf org create snapshot --source-org rlm-base__<alias> --name <Name> --description "commit <sha>, release <n>"
   sf org get snapshot --snapshot <Name>    # usable once Status is Active
   ```

2. Create an org from it. Pass the same scenarios file and scenario the source was built with, so the
   org shape and flags match (drop `--scenarios-file` for a scenario in `scenarios.json`):

   ```bash
   python scripts/build_harness/harness.py run --scenarios-file <copy> --scenario <scenario_id> --snapshot <Name> --keep-orgs
   ```

The run takes 11 to 12 minutes: 5 or 6 to create the org and 5 to 7 to repair it, more than half of
that waiting for the index build [Measured: 2026-12-17, 264, two runs on the `ent` shape from a snapshot of a full `ent-r0` build].
Those runs, and the table below, used the `ent` shape on an `ent-r0` source. Step 2 recommends the
source's own shape, and here that makes no difference: the snapshot definition keeps only the shape's
`orgName`, `adminEmail` and `settings`, and `ent` and `ent-r0` differ only in `instance`, which it drops
[Repo: `orgs/ent.json`, `orgs/internal/ent-r0.json`, `harness/config.py::snapshot_scratch_definition`].

`resume` needs no `--snapshot`: it reads it from the run's `run_manifest.json`. It does need the
run's `--scenarios-file`, because it reloads the scenario from that file (default
`scripts/build_harness/scenarios.json`), and `--keep-orgs`, or a successful resume deletes the org:

```bash
python scripts/build_harness/harness.py resume --scenarios-file <copy> --scenario <scenario_id> --run-id <run_id> --keep-orgs
```

The TUI has no snapshot option. How long the org lasts still comes from the scenario's `days`.

What a snapshot does not carry, and what restores it [Measured: 2026-12-17, 264, orgs on the `ent` shape from a snapshot of a full `ent-r0` build]:

| Lost | Symptom | Restored by |
|------|---------|-------------|
| Decision table contents | Place fails with "Could not find product with ID", though every table still reads `Completed` with the source org's sync date | `refresh_all_decision_tables`, `refresh_dt_qualification` |
| Product Catalog search index | "No active snapshot has an index build on record" | `rebuild_search_index` |
| Einstein platform, Agent platform, Copilot and ExperienceBundle metadata settings | Agents unavailable | the shape's `settings`, sent with the snapshot definition, and `prepare_agents` |
| Scheduled jobs of schedule-triggered flows | the flows are Active but never run | `deploy_scheduled_flows` |

The settings row holds for shapes whose definition has a `settings` block (the `tfid-*` shapes have
none, so nothing sends theirs again). The shape's `settings` are sent as a block, so a setting the build changed after org creation
goes back to the shape's value. The repo has one such case, Large Transaction, and
`prepare_snapshot_org` turns it on again when `large_stx` is on [Measured: 2026-12-18, 264, a snapshot of a full `ent-r0` build with `large_stx` on: `enableLargeTransaction` read back true]. A setting changed by hand in the
source org is not protected. A few settings no step restores came back different: guest access to the
GraphQL API on, `enableNameFieldsUserPIIEnabled` on, the default forecast categories, and
`enableLightningPreviewPref` off (the build's `deploy_quantumbit` turns that one on). Change them in
Setup if they matter.
If `prepare_promotions` ran on the source org, run it again on the new org before you price: whether its settings, library
and default library come through was not measured.

Record Ids all change; settings that hold a record Id (billing defaults, the default catalog) are
remapped by the platform. Named and external credential definitions are copied, but whether their
stored secrets work was not tested. The org keeps the snapshot's release, even when the dev hub has
moved to a newer one. `RLM_Build_Info__mdt` still names the source build's commit, on purpose: `Latest` and the source's history stay, and the snapshot repair (`prepare_snapshot_org`) adds one history record of its own when the v2 fields are present. For an older snapshot, [upgrade the fields and retry the stamp](run-artifacts-and-flakes.md#checking-a-stamp) before running `prepare_ux`. `python -m scripts.build_stamp read --target-org <sf_alias_or_username>` reports "snapshot/copy of build <id>" when the stamped org Id is not the org's own.
Snapshots expire after 90 days (`ExpirationDate`).

The flow's last step, the readiness wait, runs whatever the flags and reads a class in
`unpackaged/post_build_support`. A snapshot of an org built with `quantumbit` and `tso` both off, before
that bundle existed, lacks the class: run `cci task run deploy_post_build_support` on the new org, then
the wait again [Repo: `cumulusci.yml` → `prepare_snapshot_org`, `prepare_utils`].

### When an org from a snapshot fails

Everything in this subsection comes from one dev hub, on release 266, with sources on 264 and 266.
None of it is confirmed on another dev hub or release, and neither `T-0005` nor how soon a new snapshot
can be used is documented. Read the causes and fixes as what that dev hub showed, not as general
rules: on another dev hub, treat the table as where to start, and confirm each snapshot with one org.

A snapshot can read `Active` and still refuse every org. Read the dev hub's record of each request:

```bash
sf data query -q "SELECT CreatedDate, Status, ErrorCode, SignupInstance FROM ScratchOrgInfo WHERE Snapshot = '<Name>' ORDER BY CreatedDate DESC LIMIT 5" --target-org <dev hub>
```

| What you see | Cause | Do |
|--------------|-------|----|
| `sf org create snapshot` returns `FIELD_INTEGRITY_EXCEPTION` "You can't create a snapshot from a scratch org that was generated using a snapshot" | the source org came from a snapshot | take the snapshot of a full build |
| The org request fails within seconds, with no `ScratchOrgInfo` row and "We couldn't create the snapshot INVALID_ACCESS_LEVEL" | the snapshot only just went `Active` [inferred: one refusal, retried 4 minutes later] | wait a few minutes and run again |
| `Status` `Error`, `ErrorCode` `T-0005`, `SignupInstance` blank, within seconds | not documented: `T-0005` is not in the public scratch org error codes | retrying, re-taking the snapshot from the same source, and a new unpinned source on the repo's release do not help. On a dev hub that can target an instance, try a source on a shape that sets `instance` [Open: whether this works on another dev hub or release; a fix without instance targeting is not known] |

[Measured: 2026-12-17/18, one dev hub on release 266] Every request from three snapshots of `ent`
builds, each on an instance the dev hub chose, failed with `T-0005`. Two of the snapshots came from a
266 build: four requests, 7 seconds to 12 minutes after `Active`, one with a definition of only
`orgName` and `snapshot`. One came from a 264 build made with `release: previous`: two requests,
about 4.5 and 5 minutes after `Active`. Every request from two snapshots of 264 builds on `ent-r0`,
which sets `instance`, created an org, apart from one `INVALID_ACCESS_LEVEL` refusal seconds after
`Active`, which worked when retried 4 minutes later. So the source's release made no difference. A
pinned instance was the only difference found between the sources that failed and those that worked
(`large_stx` was on and off in both groups). Whether the pinning matters, or the instance itself
(`USA1000`), was not tested. Orgs from the working snapshots landed on several different instances:
the snapshot definition drops `instance`, and a snapshot does not tie its orgs to the source's
instance.
