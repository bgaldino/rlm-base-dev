# Refreshing or Rebuilding a Template Org

The steps behind [Refresh or rebuild a released template org](../guides/org-operations.md#refresh-or-rebuild-a-released-template-org),
which says how to choose. Score the change there first. The refresh steps have not been tried on a
template; the rebuild follows the repository's own
[template instructions](../../orgs/tfid/README.md#the-tsotrue-build-cycle-input--output).

## Refresh the source org

Do all of this on a disposable org spun from the released template (the `tfid-qb-tso` shape, if
your Dev Hub can use it), then again on the source org. If you can't rehearse it, rebuild.

1. Check out the target commit. Set `tso: true` and the baseline's other flags in `cumulusci.yml`,
   and don't commit that. `tso` is off by default, and without it `prepare_tso` skips the template
   bundle and the page assembly picks another app. Keep `refresh: false`: turned on, it skips the
   tax, billing, rating and rates data loads [Repo: `cumulusci.yml`, `scripts/ux/_assemble.py`].
2. Run the flows that own the changed paths, not the full build. Read the log for `Skipping task`
   and explain each one. Some steps run only on a scratch org, or only on one that isn't
   [Repo: `cumulusci.yml`, `when: org_config.scratch`], so a clean rehearsal doesn't prove those.
3. Wait for what the flows started: `cci task run wait_for_org_readiness --org <cci-alias>` covers
   decision tables and the search index, but passes over a table that is missing or not
   Active [Repo: `cumulusci.yml`, `wait_for_org_readiness`].
4. Read back every item on the list and compare it with what you intended: each component's
   content, each record
   ([`verify_org_state.py`](../../scripts/verify_org_state.py) does this from values you wrote down
   first), who holds which access, and which flows, tables and contexts are active.
   [Verify your org](../guides/org-operations.md#verify-your-org) is worth running as well, but it
   doesn't check the template bundle or the items on your list.
5. Record the new starting point. Copy your edited `cumulusci.yml` outside the clone, undo the edit
   so that the checkout is clean, then run:

   ```bash
   python -m scripts.build_stamp write --target-org <sf_alias_or_username> \
     --flow template_refresh --flags-from <edited_copy> --strict
   ```

   Only exit code 0 means it was stored and read back. Don't use the `stamp_git_commit` task here,
   because by default it can warn and still succeed [Repo: `tasks/rlm_stamp_commit.py`]. The stamp
   records the commit you have checked out, not what you ran, so write it only after step 4 passes. Keep the list, the scores, the accepted leftovers and the
   read-back with it: the next list starts after them.

## Rebuild, and capture the template

Follow the
[template instructions](../../orgs/tfid/README.md#the-tsotrue-build-cycle-input--output) to the
end. The first template is only halfway:

1. Check the `tfid-cdo` baseline: its release, and that it doesn't already hold what you are
   retiring.
2. Build with `python scripts/build_harness/harness.py run --scenario cdo-template --keep-orgs`. The
   org lasts one day, so raise `days` in a copy of the scenarios file, pass it with
   `--scenarios-file`, and pass both options to `resume` too
   ([build harness](../guides/build-harness.md#before-the-first-build)).
3. Read it back as in steps 3 and 4 of the refresh, then enable Trialforce on it to create a
   template.
4. Migrate that template to a production org, which becomes the source org.
5. Enable Trialforce there and create the template to release. A stable release always uses this one.

A refresh of an existing production source org starts at step 5. Expect orgs already spun from the
old template to stay as they are [inferred].

## Worked example

Three real changes, each scored alone. To list one, replace `git diff ... <target_commit>` in the
[listing command](../guides/org-operations.md#step-2-list-what-changed) with
`git show --no-renames --name-status --format= <commit>`.

| Change | Listed | Left behind | Order | Data | Reach | Settings | Result |
|---|---|---|---|---|---|---|---|
| `1000a3e35`, removes the custom Ramp Builder | 77 paths, 66 of them `D` | 2 | 2 | 2 | 2 | 0 | 8: **rebuild** |
| `c911962ad`, only `force-app/main/default/objects/RLM_Build_Info__mdt/` | 9 paths, all `A` | 0 | 0 | 0 | 0 | 0 | 0: **refresh** |
| `8b99e2e65`, adds a guide | Nothing | – | – | – | – | – | Not scored: **leave alone** |

The Ramp Builder scores assume a source org built with the old default flags
[Repo: `1000a3e35^`, `unpackaged/post_ramp_builder/` and `datasets/context_plans/RampMode/`]:

- **Left behind, 2.** The quote line trigger keeps running. It sets Discount and Unit Price Uplift
  to 0 on every line added without a group. This alone means rebuild.
- **Order, 2.** Context mappings and a permission set refer to the retired fields, and the trigger
  calls the retired classes.
- **Data, 2.** Quotes and orders can hold values in the five retired fields.
- **Reach, 2.** The trigger fires on every quote line insert and update.
- **Settings, 0.** It drops a feature flag, `ramps`, and changes no org setting.
