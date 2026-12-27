# Constraint Models — Known Gaps

Read this before gating on `validate_cml` output, after an `import_cml` failed part-way, or before relying on the
builder's `Sync` button. Moved from [SKILL.md](../SKILL.md#known-gaps) unchanged.

- **`validate_cml`'s warning stream is not clean enough to gate on.** Treat the **error**
  count as the signal and compare warnings against a known-good baseline. The validator
  reads any `<identifier> =` or `<identifier> ==` on a declaration, `constraint` or
  `message` line as an annotation key (`ANNOTATION_KEY_RE` in `tasks/rlm_cml.py`), so
  `int plots = [1..120];` warns "Unsupported annotation 'plots'". Models with such warnings
  imported, activated and ran on fresh 264 `ent-sb0` scratch orgs. A virtual `Quote`
  container also draws "Missing port association" and "Missing type association"; its
  relations have no `Port` by design.
- **A standalone `import_cml` never cycles the version**; `prepare_constraints` does
  (steps 9-10 and 14-15), and `cml_tool.py push` does for one file ([tooling.md](tooling.md)).
  Never write back text read from the constraint-version GET: it is HTML-escaped.
- **No passive signal distinguishes "stored" from "deployed".** Run a configurator
  `configure` POST (Validation check 7).
- **`import_cml` still half-applies on failure.** Every failure raises (outside
  `dry_run`), but what was written before it stays, ESC rows included
  ([what each leaves](import-and-deploy.md#sequence-is-part-of-the-composite-key)). A clean rerun
  clears the mix; a failing rerun layers another partial generation. Staging the writes is
  the real fix.
- **The builder's `Sync` button is uninvestigated.**
- **Unmeasured items** are tagged `[Open]` in the sub-files.
