# Rerunning a pack: what the proved build measured

Part of the `overlay-pack` skill ([`SKILL.md`](../SKILL.md)). Read this when a second load changes something it should not, or before
adding a step that has to survive a rerun.

The proved build made a fresh-org load of 32 steps, every one exit 0 in 36 minutes, and a second load that
changed nothing except one schedule its plan switches off and on by design and the
constraint records the CML import rewrites [Measured: 2026-11-17, 264, harness scratch org].

Every step must be safe to run twice. What the proved build learned:

- **Data plans:** Upsert on stable externalIds (`sfdmu-data-plans`). A plan that sent
  `Status = Draft` to records already Active was refused on the second load; status
  objects take `skipExistingRecords: true`, as `sfdmu-data-plans` prescribes
  [Measured: 2026-11-17, 264].
- **Catalog:** load the PCM plan, run `scripts/check_classification_attrs.py` and follow `product-catalog-loading` → `plan-loading.md` step 5 for any second pass (one pass is enough for QuantumBit [Measured: 2026-11-23, 264]); a second pass applies classification-attribute values (PCM load fact a), and extract only after the check exits 0.
- **Procedure overlays:** skip the save when no step is new or changed. Re-saving an
  unchanged active version counted as a change on every run [Measured: 2026-11-17, 264].
- **CML:** on the proved second load, with the model's version Active, `import_cml` exited
  0. It deleted the model's constraint records and created them again with new Ids, and
  uploaded the blob. The activate step skipped the already-Active version and warned that
  the solver keeps the model it last deployed [Measured: 2026-11-17, 264]. So:
    - A rerun with an unchanged model passes, but rewrites those records on every load.
      Count the rewrite as designed when you prove a rerun.
    - A changed model reaches the solver only when its version is cycled after the
      import: deactivated, then activated, through `manage_expression_sets`
      (`constraint-models` Quick Rule 3). To make that hands-off, put a step
      `manage_expression_sets -o operation deactivate_versions -o version_full_names
      <version>` between the import and the activate step. The task skips a version that
      is already Inactive or not in the org, so the same step is harmless on a first load
      [Repo: `tasks/rlm_manage_expression_sets.py`; not run as a pack step].
- **Scripts that create records:** create what is missing and correct what differs on
  existing records. A script that only created missing products never applied its
  design's flag to the ten that already existed, so the org and the design disagreed
  until the script enforced the field [Measured: 2026-11-18, 264].

To prove a rerun, note the time, load again, then run `changed --since <time>`. Take the
SFDMU plans from the manifest (every `pathtoexportjson` a step loads), not from a folder
glob: the proved loader globbed `<pack>/*/export.json`, which misses a plan nested
deeper. For each plan and each object it writes (skip `Readonly`), count records with
`SystemModstamp` at or after the time, inside the plan's own `WHERE`. Expect 0, and
write down the reason for each nonzero count the plan designs. The proved second load
had one: a schedule switched off and on by design [Measured: 2026-11-17, 264].

The count covers data plans only. Every step that writes records another way (a build
script, a procedure overlay, a CML import, a context plan) must report what it changed
in its own log, and a rerun must report nothing changed, or only a designed rewrite such
as the CML import's (above). The proved build's fulfillment
script reported 0 changes on its rerun [Measured: 2026-11-17, 264].
