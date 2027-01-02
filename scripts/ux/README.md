# `scripts/ux/` — UX assembly and drift tooling (no CCI)

Assembles feature-conditional UX metadata from `templates/` into
`unpackaged/post_ux/`, deploys it, and captures/applies drift between a live org
and the templates. Architecture, template layout and patch format:
[`docs/features/dynamic-ux-assembly.md`](../../docs/features/dynamic-ux-assembly.md).

The build still assembles through CCI: `prepare_ux` runs `assemble_and_deploy_ux`
(`tasks/rlm_ux_assembly.py`), a thin wrapper over this package. Drift capture and
writeback exist only here.

Requirements: Python 3 with PyYAML, and the `sf` CLI for the org-facing commands
(`retrieve`, `deploy`, `capture-drift`).

## Commands

```bash
python scripts/ux/ux_tool.py <command> [options]
```

| Command | Does | Org? |
|---------|------|------|
| `flags` | Print the resolved UX feature flags as JSON | no |
| `assemble [--type T] [--name F] [--output-path P]` | `templates/` → `unpackaged/post_ux/` | no |
| `deploy --target-org X [--output-path P]` | `sf project deploy start` the assembled output | yes |
| `retrieve --target-org X [--name F]` | Org flexipages → `unpackaged/post_ux/flexipages/` | yes |
| `diff [--name F] [--fail-on-drift]` | Org state in `post_ux/` vs. templates → `<output-path>/drift_report.json` | no |
| `writeback [--name F] [--apply]` | Reverse-apply patches: org flexipages → `templates/` | no |
| `capture-drift --target-org X [--fail-on-drift]` | `retrieve`, then `diff` | yes |
| `apply-drift [--fail-on-drift]` | `writeback --apply` (flexipages), `diff` against the org state, then `assemble` (no deploy) | no |

`--type` for `assemble` is one of `all`, `flexipages`, `layouts`, `applications`,
`profiles`, `objects`. `--name` takes the full source filename including its
type suffix, e.g. `RLM_Quote_Record_Page.flexipage-meta.xml`. Commands compose
rather than chain through options: `assemble && deploy --target-org X` assembles and
deploys.

Relative paths resolve against the repository root, so the tool can run from any
directory. Exit codes: `0` success, `1` drift found with `--fail-on-drift`, `2`
a failed step, invalid option or malformed input file.

## Typical drift loop

```bash
python scripts/ux/ux_tool.py capture-drift --target-org <sf_alias>   # retrieve + diff
cat unpackaged/post_ux/drift_report.json | python3 -m json.tool       # review
python scripts/ux/ux_tool.py writeback                                # dry run: what would change
python scripts/ux/ux_tool.py apply-drift                              # write templates, re-diff, reassemble
git diff templates/                                                   # review, then commit
```

## Targeting an org

Orgs are addressed by their **sf CLI** alias or username (`--target-org`), never by
a CCI alias. A CCI org `beta` is usually the sf alias `rlm-base__beta`; check with
`sf org list`. All org access goes through the sf CLI
(`sf project retrieve start`, `sf project deploy start`), so this package never
reads or handles an access token.

`retrieve` runs `sf project retrieve start --metadata FlexiPage:<name> …
--target-metadata-dir <tmp> --unzip` and copies each raw `.flexipage` into
`flexipages/` under its source-format name. The scope is every flexipage the
assembler would deploy for the resolved flags (base pages plus active standalone
overrides). A failed retrieve leaves the existing files untouched; pages the org
does not have are reported as warnings. A failure while replacing the local files
marks the retrieve unfinished: `deploy`, `diff` and `writeback` then refuse the
output until a new `retrieve` or a full `assemble`.
Each retrieve records which pages in `flexipages/` are org state (all of them, or
just the `--name` page) in `retrieve_scope.json`; an `assemble --name` of one of them
removes it from that list. `diff` and `writeback` refuse to read any other page as
org state, so after a scoped retrieve they need the same `--name`. An `assemble` of
every flexipage (no `--name`) clears the record, after which they refuse to run
until the next `retrieve`: assembled output is not org state, and writing it back
could undo template edits made since it was assembled.

## Feature flags

Where a command's flags start depends on what it compares:

- `flags` and `assemble` start from `project.custom` in `cumulusci.yml`.
- The org-facing commands (`retrieve`, `diff`, `writeback`, `capture-drift`,
  `apply-drift`) start from the flags recorded in `<output-path>/assembly_manifest.json`
  by the last assembly, so an org built with runtime overrides is compared against
  what was really deployed. Without a manifest they fall back to `cumulusci.yml`.
  A manifest missing a known flag (older than the flag) is refused unless
  `--flag` supplies it, rather than taking the `cumulusci.yml` default; a
  non-boolean flag value is refused rather than read as false.
  A manifest from an assemble that failed partway is refused.
  A `--type` (other than `flexipages`) or `--name` assemble with flags that
  differ from the last full one marks the manifest partial, and these commands
  then refuse it until a full `assemble` is run. A `--type flexipages` run
  refreshes every flexipage, so these commands still accept it.
  The manifest records the last local assembly, not what a given org has
  deployed: after assembling with other flags, or deploying elsewhere, pass
  `--flag` for the target org's real flags (the command logs which manifest it read).

`--flag NAME=true|false` (repeatable) overrides either; unknown flag names are
rejected. `python scripts/ux/ux_tool.py flags` prints the `cumulusci.yml` view.

A tier (standalone page directory, flexipage patch, app patch or layout tier) is
assembled only when every flag in its gate is on. A gate term written `!flag` needs
that flag off: `billing_core` (the platform's billing components) needs
`billing and not billing_ui`, so it stands in for the `billing_ui` tier. Gates mirror the `when:` of the
deploy steps that ship the metadata the tier references, so turning a parent flag
off drops the tier too:
`asset_lifecycle_actions` needs `quantumbit and asset_lifecycle_actions`, and
`prm_pricing` needs `prm and prm_pricing`. For example, `--flag prm=false` drops
the Channel Program pages and the PRM pricing patches even though
`prm_pricing` is still true. The gates are defined in `_flags.py`; see
[Dynamic UX Assembly](../../docs/features/dynamic-ux-assembly.md#flexipages).

## Safety

- `writeback` is a **dry run** unless `--apply` is given. It keeps no backup
  copies: review with `git diff templates/` and revert with git.
- Never hand-edit `unpackaged/post_ux/`; change `templates/` and reassemble.
- `writeback` is all-or-nothing: it works out every template and patch file first, and
  writes them only when the new templates and patches together give back the org's pages and
  no item changed from one feature to another. Otherwise it exits with an error that names the
  page, the patch and the item, and changes no file (see
  [Patch YAML Auto-Update](../../docs/features/dynamic-ux-assembly.md#patch-yaml-auto-update)).
  An error during the writing puts back what was already written. The order of buttons or
  columns in a list that a patch adds to is not always kept; a warning names the component.
  Read the other warnings too: they name patches that no longer fit the page.
  A page in the org but not in the active templates is saved as a new base
  template, unless an inactive standalone feature owns it: that is a flag
  mismatch, and writeback aborts the same way.
- `deploy` treats `SucceededPartial` as a failure. After a `--type`/`--name`
  assemble it deploys only the files that run wrote, since the rest of the output
  is left over from earlier runs. It refuses output without a completed
  assembly manifest, including one an assemble left unfinished by failing, and
  refuses to send any page retrieved from an org since the last assemble.
- `assemble` fails on a patch of an unknown type or missing a required key,
  rather than skipping it and deploying the page without it.
- `diff` and `writeback` need a `retrieve` first; `writeback` also refuses an empty
  `flexipages/` directory.
- `writeback --apply` rewrites a patch file only when the org changed what the
  patch produces, and then edits only the entries and keys that changed: the rest
  of the file, comments and quoting included, is left as it was. A comment inside
  a value that changed is not kept, and a file whose layout it can't follow is
  rewritten whole, comments lost. Either way it logs a warning naming what was
  lost; restore any rationale comments from `git diff` before committing.
- `retrieve` and `capture-drift` overwrite `unpackaged/post_ux/flexipages/` with
  org state. Run `assemble` (or `git checkout unpackaged/post_ux/`) afterwards if
  you do not mean to commit that state.

## Modules

| Module | Contents |
|--------|----------|
| `ux_tool.py` | argparse CLI (`main(argv)` is importable for tests) |
| `_context.py` | `UxContext`, `UxError`, `UxOptionError` |
| `_flags.py` | Known flags, tier gates (`gate_enabled`), `_STANDALONE_ORDER`, `FLEXIPAGE_PATCH_ORDER`, `APP_PATCH_ORDER`, `CONDITIONAL_APP_PATCH_ORDER`, `PROFILE_PATCH_ORDER`, `LAYOUT_TIERS`, source suffixes, flexipage source resolver, flag loading/precedence |
| `_xml.py` | Salesforce metadata XML helpers: namespace, `xml_text`, `write_xml`, element and valueList lookups |
| `_patch_ops.py` | One entry per flexipage patch type (apply, reverse, describe, refresh, place); add a patch type here |
| `_compare.py` | `page_differences()`: whether two pages show the same, and what differs, in words |
| `_assemble.py` | `UxAssembler` (`run`, `assemble_flexipages`), selection validation, profile/app/object patches |
| `_sf.py` | `run_sf_json`: one `sf … --json` runner shared by retrieve and deploy |
| `_deploy.py` | `deploy()` via `sf project deploy start` |
| `_retrieve.py` | `retrieve()` via `sf project retrieve start` |
| `_diff.py` | `diff()` and the drift report |
| `_writeback.py` | `writeback()`: reverse the patches, refresh the patch files from the org, prove the result, write all or nothing |

Tests: `tests/ux/test_ux_tool.py` (offline; sf calls are stubbed).
