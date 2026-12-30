# Common Workflows

Command recipes for the usual CCI tasks and flows.

## Common Workflows

For requests such as "clean up my CCI and SF orgs" or "purge expired scratch
orgs and invalid auth", follow [Local Org and Auth Cleanup](org-cleanup.md).
That procedure audits first, removes only entries a Dev Hub shows are gone,
and verifies both CLI registries and residual local state.

```bash
# Full org setup: always through the build harness, never a bare `cci flow run` (AGENTS.md DO NOT 10)
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs

# Run a single data plan
cci task run insert_quantumbit_pricing_data --org beta

# Manual full teardown (flows reload qb pricing in place)
cci task run delete_quantumbit_pricing_data --org beta

# Extract data from an org
cci task run extract_qb_pricing_data --org beta

# Idempotency test
cci task run test_qb_pricing_idempotency --org beta

# Activate records
cci task run activate_rating_records --org beta

# Assemble and deploy UX
cci task run assemble_and_deploy_ux --org beta

# UX dry-run (assemble only, no deploy; local — no org needed)
cci task run assemble_and_deploy_ux -o deploy false

# UX drift capture/writeback is not a CCI task: it runs from scripts/ux/
# against an sf CLI alias (see scripts/ux/README.md)
python scripts/ux/ux_tool.py capture-drift --target-org <sf_alias>
python scripts/ux/ux_tool.py apply-drift

# Stamp git commit (the task, for `flow_name` and other options; the one-step flow of the same name is what the build runs), then read it back
cci task run stamp_git_commit --org beta
python -m scripts.build_stamp read --target-org <sf_alias_or_username> --json

# Validate local setup (no org needed)
cci task run validate_setup

# Task info
cci task info insert_quantumbit_pricing_data

# Flow info
cci flow info prepare_rlm_org
```

## Connected (non-scratch) orgs

`cci org connect <alias>` logs in to CCI only; `sf` needs its own login.
`cci org list` shows the username, typically a real login
(`user@company.com`), not a generated one.

```bash
# Sandbox
cci org connect my-sandbox --sandbox
sf org login web --alias rlm-base__my-sandbox -r https://test.salesforce.com

# CCI: --org my-sandbox
# SF CLI: --target-org rlm-base__my-sandbox
#   or: --target-org user@company.sandbox.com
```

## Write one reference

`python scripts/ai/generate_cci_reference.py` regenerates three files from `cumulusci.yml`: `tasks-reference.md`, `flows-reference.md` and `feature-flags.md`.
To write one of them or preview, add `--tasks-only`, `--flows-only`, `--flags-only` or `--dry-run`.
