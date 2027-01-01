# ODT Toolkit Scripts

Read when running one of the five `docgen_odt_*` scripts: its command, what it needs, its exit codes and what it does
not tell you. Parent: [document-generation](../SKILL.md). The template scripts (`docgen_template_*`) are in
`scripts/docgen/`.

On the org run, the stored `Type` values found were `Extract` and `Transform`, and a new item with an unknown field was
refused with the code alone (`INVALID_FIELD`), no field names. The other failure paths on this page are covered by the
scripts' tests with a stand-in CLI. [Measured: 2026-12-31, 264, scratch, one org]

## Commands

`<skill_dir>` is the absolute path of the folder that holds [SKILL.md](../SKILL.md).

| Script | Org access | Command |
|---|---|---|
| Validate an ODT's items | reads | `python3 "<skill_dir>/scripts/docgen_odt_validate.py" <odt_name_or_id> --target-org <sf_alias_or_username>` |
| Compare two ODTs | reads | `python3 "<skill_dir>/scripts/docgen_odt_compare.py" <source> <target> --target-org <sf_alias_or_username>` |
| Inspect an Extract's hierarchy (`--validate-only`, `--json`) | reads | `python3 "<skill_dir>/scripts/docgen_odt_inspect_hierarchy.py" <odt_name_or_id> --target-org <sf_alias_or_username>` |
| Execute an Extract (`--json`, `--count`, `--field`) | reads | `python3 "<skill_dir>/scripts/docgen_odt_execute.py" <odt_name> --record-id <id> --target-org <sf_alias_or_username>` |
| Execute a Transform | reads | `python3 "<skill_dir>/scripts/docgen_odt_execute.py" <odt_name> --input <file.json> --target-org <sf_alias_or_username>` |
| Create an ODT from a spec (`--dry-run`, `--example extract\|transform`) | writes | `python3 "<skill_dir>/scripts/docgen_odt_create.py" <spec.json> --target-org <sf_alias_or_username>` |

`--dry-run` and `--example` need no `--target-org`.

Example output: `docgen_odt_validate.py` prints `✓ No errors found` for a mapper without errors, and
`docgen_odt_execute.py --count` prints one count for each output array, such as `QuoteLineItems: 7`.

## What they need

Python 3 and the Salesforce CLI (`sf`) on PATH, signed in to the org. No requirements file and no clone.

Before any other org call each script checks that `sf` is there and queries `Organization`; a failure is exit 2.
`Org: <target>` goes to stderr once.

## Exit codes

| Script | 0 | 1 | 2 |
|---|---|---|---|
| validate | no errors (there may be warnings) | errors found, a mapper the org does not hold, or a failed query | wrong options, no `sf` CLI, or an org that cannot be read |
| compare | equivalent | differences found, a mapper the org does not hold, or a failed query | the same as validate |
| inspect_hierarchy | no depth violation of HIGH severity | such a violation, a mapper the org does not hold, or a failed query | the same as validate |
| execute | the ODT ran and answered | the org holds no ODT of that name, its type could not be told, or the call failed | wrong options, an input file that cannot be used, an ODT of another type, no `sf` CLI, or an org that cannot be read |
| create | the ODT and all its items were created (or `--dry-run`, `--example`) | the ODT or an item was not created | wrong options, a spec that cannot be used, no `sf` CLI, or an org that cannot be read |

`--help` prints each script's own statement of these.

## What changed when the scripts moved here

All five:

- `--org` is refused with one line that names `--target-org`. A second, blank or control-character target is refused,
  and options can no longer be shortened.
- A failed query, or an answer that cannot be read, prints one fixed line, with the error's code when that is a plain
  identifier. The CLI's own message is no longer shown.
- `--help` prints the whole description, with the exit codes and the org access.

`docgen_odt_validate.py`, `docgen_odt_compare.py`, `docgen_odt_inspect_hierarchy.py`:

- A failed query for the mapper is no longer followed by `ODT '<name>' not found`; that line is for an answer with no
  row.

`docgen_odt_create.py`:

- Exit 2 for a spec that is missing, is not JSON, or has no `odt` key, no `Name` or no `Type`; for a spec or `odt` that
  is not an object; and for `items` that is not a list of objects. All are found before any org call, with `--dry-run`
  too.
- Without `--target-org` or `--dry-run`: exit 2 with one line and no usage text.
- The ODT counts as created only when the answer has `success` and an `id`; otherwise exit 1 and no item is sent.
- An item that the org refused, an empty or unreadable answer, and a CLI that did not start each count as one failed
  item. The run goes on, prints `N created, M failed` and exits 1.
- A failed item's line has its number, its `OutputFieldName`, a fixed reason and, for a refusal, the org's error code
  and field names. Its type and the org's message are not shown.
- The "Validate" next step gives the validate script's real path, the new ODT's id and `--target-org`.
- A failed query in the formula check is reported; the exit code stays 0.
- An object query whose `FilterValue` is not text, such as a number, is sent as it is, without a warning.

`docgen_odt_execute.py`:

- An input file that is missing or not JSON, and `--input ""`: exit 2, before any org call.
- It first queries the type of every ODT of that name and runs only when all are `Extract` or `Transform`. Another
  type, a null one included: exit 2. No row, a failed query or a row without the field: exit 1. The ODT is not run in
  any of these cases.
- A failed call, an answer that is not JSON, a CLI that did not start and a `null` answer: exit 1, one fixed line each.
  For a refusal the line gives the org's error code and field names.

## Reading a refusal

A refused record shows the org's error code and field names, not its sentence. To see the full sentence, repeat the one
refused call by hand with `sf api request rest` (`--method POST`, the record as `--body`, the same path and
`--target-org`). A call that the org then accepts creates the record.

## Limits

- `docgen_odt_create.py` does not say that formulas were not checked when the formula query fails: only the fixed query
  line shows, and the run exits 0.
- It does not say that the formula query gave no rows although formulas were sent.
- A formula row without `FormulaConverted` is reported as a null `FormulaConverted`.
- After an unreadable answer to a create, the record may exist in the org.
- `docgen_odt_execute.py` puts the ODT's name into the endpoint path without URL encoding, and sends `--record-id ""`
  as it is.
- It trusts the CLI's exit code. For a refused create of an item with an unknown field, `sf api request rest` exited
  non-zero and answered with a list that carried an `errorCode`. [Measured: 2026-12-31, 264, scratch, one org]
  [Open: the exit code for other refused requests, a refused ODT run among them.]
- For that refusal the script's line showed the code alone, with no field name. [Measured: 2026-12-31, 264, scratch,
  one org] [Open: the shape of other refusals.]
