# UX Assembly, Retrieve, and Drift

Read this when changing **`templates/`** UX sources, the **`scripts/ux/`** package (assembler, retrieve, diff, writeback, `ux_tool.py`), its CCI wrapper **`tasks/rlm_ux_assembly.py`**, or anything under **`unpackaged/post_ux/`** output.

## Source of truth

| Location | Role |
|----------|------|
| `templates/` | **Edit here** — flexipage patches, layouts, apps, profiles, object bindings |
| `unpackaged/post_ux/` | **Generated** — assembled output; **do not hand-edit** (see `AGENTS.md`) |
| `docs/features/dynamic-ux-assembly.md` | Full drift capture / writeback / assembly behavior |
| `scripts/ux/README.md` | `ux_tool.py` commands, flag resolution, sf CLI targeting |

## Assembler (`scripts/ux/_assemble.py`; CCI task `assemble_and_deploy_ux`)

- **Purpose** — Merges base templates + YAML patches per feature flags, writes to `unpackaged/post_ux/`, optionally deploys.
- **Options** — Filter by `metadata_type` (e.g. `flexipages`, `profiles`) or single `metadata_name` (full filename including `.flexipage-meta.xml`).
- **A patched field's settings** — an `add_facet_field` field is a name, or `{name, uiBehavior: required|readonly, visibility: [{field, operator, value}]}`; both keys are optional. Assembly reads both forms. The write-back uses the longer one only for a field that the org gave such a setting or a visibility rule, and stops when the rule has its logic written out (such as `1 OR 2`): give the field a rule whose criteria must all be true, or take it off in the org.
- **App menus** — AppSwitcher / `appMenus` are **not** assembled here; launcher order is handled by **`reorder_app_launcher`** (Robot). The task **removes a stale `appMenus/`** directory if present from older runs.
- **Python changes** — Logic lives in `scripts/ux/` (CCI-free); `tasks/rlm_ux_assembly.py` only maps CCI options, flags and the org onto it. Flexipage patch types live in one table, `scripts/ux/_patch_ops.py::FLEXIPAGE_OPS` (apply, reverse, describe, refresh, place); assembly and writeback both dispatch through it, so a new type is one entry there (and a line in `patch_items` or `patch_values` if it adds items, or buttons and columns). `diff` calls `UxAssembler.assemble_flexipages` and assumes the assembled file layout.

## Retrieve (`ux_tool.py retrieve`)

- **Purpose** — Pulls live flexipages from the org into `unpackaged/post_ux/` for **drift comparison** (`capture-drift` = `retrieve` → `diff`).
- **Implementation** — Runs `sf project retrieve start --metadata FlexiPage:<name> … --target-metadata-dir <tmp> --unzip` and copies each raw `.flexipage` in as `.flexipage-meta.xml`. The sf CLI owns auth and polling; no access token passes through the package. A failed retrieve leaves the existing files untouched.
- **Scope** — Defaults to the same flexipage set the assembler would deploy (base + standalone for active flags). Narrow with `metadata_name` when testing one page.
- **XML / namespace** — Retrieved XML must match parser expectations (namespace-aware parsing). If you change retrieve or strip logic, validate with a real org retrieve.

## Workflows (canonical commands)

```bash
cci task run assemble_and_deploy_ux -o deploy false                    # dry-run assembly: local only, no org needed
cci task run assemble_and_deploy_ux --org beta                         # assemble + deploy to the CCI org
python scripts/ux/ux_tool.py assemble                                  # same assembly without CCI
python scripts/ux/ux_tool.py capture-drift --target-org <sf_alias>     # retrieve + diff
python scripts/ux/ux_tool.py writeback                                 # dry-run writeback (add --apply to write)
python scripts/ux/ux_tool.py apply-drift                               # writeback to templates + verify + reassemble
```

A deploy to an org assumes the org already holds what the assembled pages, layouts and profiles reference, which is what a build has deployed before step 31 of `prepare_rlm_org` (the flow `prepare_ux`): the core metadata (`force-app/`, step 5 of `prepare_rlm_org`), the build-support bundle (a layout names its `RLM_Build_Info__mdt`) and the feature bundles of the earlier steps; the base pages also bind platform objects such as `UsageSummary` and `FulfillmentStepDefinition` [Repo: cumulusci.yml, templates/flexipages/base/]. On an org that holds none of this, a check-only deploy of the 28 assembled base pages refused 19 and passed 9; each error names what is missing (a component, an object, a field, a related list or a quick action), except on the Fulfillment Step Definition page, where it is a formula error (`ISPICKVAL()` "Expected Picklist, received Null"); a deploy reports one error per page, so a page may lack more than its error names [Measured: 2026-12-28, 264, Developer scratch org with the base feature alone, check-only deploy].

`ux_tool.py` takes **`--target-org`** with the **SF CLI** alias or username (e.g. `rlm-base__beta`), never a CCI alias. See `AGENTS.md` — Org Identity. `assemble` takes its flags from `project.custom` in `cumulusci.yml`; the org-facing commands (`retrieve`, `diff`, `writeback`, `capture-drift`, `apply-drift`) take the flags recorded in `unpackaged/post_ux/assembly_manifest.json` by the last assembly, so they match what was deployed. `--flag name=value` overrides either. **Note:** the `assemble_and_deploy_ux` *task* takes the **CCI** alias in `--org` (the default cci org when omitted; it raises if neither is set); `-o deploy false` runs assembly locally with no org at all.

## Patching an org's page outside the assembler

This is for a pack kept outside the repo (a private build) that changes a page on **one org**.
It edits neither `templates/` nor `unpackaged/post_ux/`; a page the repo ships still changes
only through a template patch and the assembler.

- **Route** — Write the patch YAML in the repo's patch format, retrieve the org's deployed page
  (`sf project retrieve start --manifest … --target-metadata-dir <tmp> --unzip`), parse it with
  ElementTree, apply each patch with `FLEXIPAGE_OPS[patch["type"]].apply(root, patch, logger)`
  from `scripts/ux/_patch_ops.py` (`apply_patch(root, patch, logger)` dispatches the same way and
  raises on an unknown type), write it with `scripts/ux/_xml.py::write_xml`, deploy that folder
  with `--metadata-dir`, then retrieve the page again and check each patch landed. Run from the
  repo root so `scripts.ux` imports.
- **Hide an existing action in place** — `insert_action` skips an action already in the list,
  so a visibility rule can't be added to one that is there. Use `remove_action` for it, then
  `insert_action` with `after:` the action that preceded it and the action as
  `{name, visibility: [{field, operator, value}]}`. The pair is idempotent on a rerun.
- **Measured** on one fresh 264 scratch org (2026-11-12): five quote-page actions given a
  visibility rule this way, one action removed and line-editor columns added; the deploy
  succeeded and the re-retrieved page had each action with its rule. The page wasn't looked at
  in the UI. In another run, a retrieve six minutes after a deploy lacked a patch that a later retrieve
  showed, so one early retrieve doesn't prove a patch failed; retrieve again later
  [Measured: 2026-11-17, 264, scratch].

## DO NOT

- **DO NOT** edit `unpackaged/post_ux/` to “fix” UX — fix **`templates/`** and re-run assembly (or follow drift writeback).
- **DO NOT** add `EmailTemplatePage` flexipages to templates — they cannot deploy via Metadata API (`AGENTS.md`).
- **DO NOT** commit a writeback-refreshed patch file without reading `git diff templates/flexipages/patches/`. The rewrite edits only the changed entries and keys, so the file's comments and quoting stay, but a comment inside a value that changed (often the rationale for a visibility rule) is not kept, and a file whose layout it can't follow is rewritten whole, comments lost. Each case logs a warning naming it; restore those comments from the diff.
- **DO NOT** treat Dynamic Forms `uiBehavior` drift (`none` → `readonly`/`required`) as a real edit by default — on deploy, the platform sets it on a field that the object requires or that nobody can edit. The write-back keeps it: check each one in the diff.
- **DO NOT** work around a write-back that stops by copying the org's page over the template. It stops, with no file changed, because the page would come back different or an item would change from one feature to another; the log names the patch and the item. Edit that patch entry, then run it again (causes: `docs/features/dynamic-ux-assembly.md`, *Patch YAML Auto-Update*).
- **DO NOT** assume hand-copied org XML belongs in `post_ux` without going through retrieve + diff + writeback when aligning with templates.
- **DO NOT** reference a feature-gated custom field/component (e.g. a `post_<feature>`-only field) from a **base/always-on** template (`layouts/base`, `flexipages/base`, `profiles/base`). It assembles into the default build and **breaks deploy** on a flag-off org where that field/component was never deployed. Put it in the feature's patch path.

## Feature-gated metadata must not leak into always-on output

`post_ux` deploys for **every** build, gated only by `ux=true` — independent of feature
flags like `large_stx`/`tso`. So anything that references metadata which only exists when
a feature is on (custom fields/objects/components under `unpackaged/post_<feature>/`)
**must** live in that feature's patch path, not the base:

- Flexipages → `templates/flexipages/patches/<feature>/<Page>.yml` (applied when the flag is on).
- Layouts → the feature tier in `scripts/ux/_flags.py::LAYOUT_TIERS` (base → billing →
  constraints …). Layouts use **full-file tier override** (no field-level layout patches); if a
  base layout must not carry a gated field, **remove it from base** and surface the field via the
  feature **flexipage** patch (the Lightning record page), which is usually where it belongs anyway.

The **committed** `post_ux` must reflect the **committed default flags** (`tso=false`,
`large_stx=false`, …) — not your local build. To regenerate + verify:

```bash
# 1. cumulusci.yml at committed defaults (don't commit local flag flips)
cci task run assemble_and_deploy_ux -o deploy false       # local assembly only, no org needed
# 2. confirm the assembled output is a false/false build
python3 -c "import json;d=json.load(open('unpackaged/post_ux/assembly_manifest.json'));print(d['feature_flags'])"
grep -rl '<post_feature_field>' unpackaged/post_ux/        # must be empty for gated fields
# 3. optional: diff vs the org (a flag-on org) — the ONLY diffs should be the gated patch content
```

A clean way to find leaks: list each `post_<feature>` custom field, then grep the base/standalone
templates (excluding that feature's patch dir) for references — any hit is a leak.
