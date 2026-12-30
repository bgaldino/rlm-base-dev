# Build Support

What the build itself uses. `deploy_post_build_support` deploys this bundle on every build, whatever the flags, as step 1 of `prepare_utils`. That puts it before the UX step, the build stamp and the readiness wait. Nothing here is a tool for people to use in the org; those are in [`post_utils`](../post_utils/README.md), behind the `utils` flag.

| Component | Used by |
|-----------|---------|
| `RLM_Build_Info__mdt` | `stamp_git_commit`, which writes one v2 stamp record (commit, branch, flow, org context, JSON payload) per build, keeping history alongside a Latest record ([commit stamping](../../docs/features/git-commit-stamping.md)). Its page layout and the profiles that assign it come from `templates/` |
| `RLM_DecisionTableManagerController` + `RLM_DecisionTableManagerControllerTest` | `wait_for_org_readiness` and `check_decision_table_freshness`, which read its freshness verdicts. The Decision Table Manager component in `post_utils` uses it too |
| Flow `RLM_Refresh_Decision_Tables_Bulk` | The controller, which can start a refresh only through a flow. Also `RLM_Refresh_Decision_Tables_By_Usage_Type` in `post_utils` and the Commerce refresh flow in `post_commerce` |

The bundle references nothing in `post_utils`; the references run the other way, so it deploys first. Keep it that way: a component added here must deploy with `utils` off.

## Access

No permission set here. The build runs as a System Administrator, and the two checks run anonymous Apex as that user. `RLM_DecisionTableManager`, the class access a non-admin needs to use the Decision Table Manager, stays in `post_utils` with the component it serves.
