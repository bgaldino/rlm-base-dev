# ODT Toolkit Scripts

Read when running one of the five `docgen_odt_*` scripts: its command, what it needs, its exit codes and what it does
not tell you. Parent: [document-generation](../SKILL.md). The template scripts (`docgen_template_*`) are in
`scripts/docgen/`.

On the org run, the stored `Type` values found were `Extract` and `Transform`, and a new item with an unknown field was
refused with the code alone (`INVALID_FIELD`), no field names. The scripts' tests, with a stand-in CLI, cover failure
paths on this page, but not every one. [Measured: 2026-12-31, 264, scratch, one org]

## Commands

`<skill_dir>` is the absolute path of the folder that holds [SKILL.md](../SKILL.md).

| Script | Org access | Command |
|---|---|---|
| Validate an ODT's items | reads | `python3 "<skill_dir>/scripts/docgen_odt_validate.py" <odt_name_or_id> --target-org <sf_alias_or_username>` |
| Compare two ODTs | reads | `python3 "<skill_dir>/scripts/docgen_odt_compare.py" <source> <target> --target-org <sf_alias_or_username>` |
| Inspect an Extract's hierarchy (`--validate-only`, `--json`) | reads | `python3 "<skill_dir>/scripts/docgen_odt_inspect_hierarchy.py" <odt_name_or_id> --target-org <sf_alias_or_username>` |
| Execute an Extract (`--json`, `--count`, `--field FIELD`, `--api-version VERSION`) | reads | `python3 "<skill_dir>/scripts/docgen_odt_execute.py" <odt_name> --record-id <id> --target-org <sf_alias_or_username>` |
| Execute a Transform | reads | `python3 "<skill_dir>/scripts/docgen_odt_execute.py" <odt_name> --input <file.json> --target-org <sf_alias_or_username>` |
| Create an ODT from a spec (`--dry-run`, `--example extract\|transform`) | writes | `python3 "<skill_dir>/scripts/docgen_odt_create.py" <spec.json> --target-org <sf_alias_or_username>` |

`--dry-run` and `--example` need no `--target-org`.

Both forms of execute take the same output options. `--field FIELD` keeps only that output field, at the top level of
the answer, and can be repeated. `--api-version VERSION` takes two digits, a dot and one digit, with or without the `v`
(`v68.0`, the default, or `68.0`); anything else is exit 2. An ODT name with a space or another special character is
percent-encoded in the path.

Example output: `docgen_odt_validate.py` prints `✓ No errors found` for a mapper without errors. For an answer that is
one object, `docgen_odt_execute.py --count` prints a count for each key that holds an array, such as
`QuoteLineItems: 7`. For an answer that is a list, it prints `(root)` and counts a key only when the first entry holds
an array there.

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
- A query counts only when the CLI exits 0 and the answer says that it is complete (`status` 0, `done` true,
  `totalSize` equal to the number of rows, with no Boolean in place of a number). A failed query, an incomplete answer, or one that cannot be read prints one fixed line, with the
  error's code when that is a plain identifier. The CLI's own message is no longer shown.
- `--help` prints the whole description, with the exit codes and the org access.

`docgen_odt_validate.py`, `docgen_odt_compare.py`, `docgen_odt_inspect_hierarchy.py`:

- A failed query for the mapper is no longer followed by `ODT '<name>' not found`; that line is for an answer with no
  row.
- A row without a field that the script asked for is a failed query: exit 1, where the script before ended with a
  traceback or gave a clean result.
- A row whose `FilterValue` is neither text nor null is a failed query too: exit 1, and no verdict. Inspect shows an
  object query without an output path as `?` in its tree (`null` with `--json`).

`docgen_odt_create.py`:

- Exit 2 for a spec that is missing, is not JSON, or has no `odt` key, no `Name` or no `Type`; for a spec or `odt` that
  is not an object; for `items` that is not a list of objects; and for an item that sets `OmniDataTransformationId`
  (remove the key: each item goes to the new ODT). All are found before any org call, with `--dry-run` too.
- Without `--target-org` or `--dry-run`: exit 2 with one line and no usage text.
- A record, the ODT or an item, counts as created only when the CLI exits 0, `success` is `true` and the answer holds a
  record id (15 or 18 letters and digits). If the CLI fails but its answer has `success` true, the line says that the
  record may exist and to check the org before running again. The script does not send it again.
- Without a created ODT: exit 1, and no item is sent.
- An item that does not count as created, a refused one, an empty or unreadable answer and a CLI that did not start
  among them, is one failed item. The run goes on, prints `N created, M failed` and exits 1.
- A failed item's line has its number, its `OutputFieldName`, a fixed reason and, for a refusal, the org's error code
  and field names. Its type and the org's message are not shown.
- The "Validate" next step gives the validate script's real path, the new ODT's id and `--target-org`.
- A failed query in the formula check is reported; the exit code stays 0.
- An object query whose `FilterValue` is neither text nor null, such as a number, is sent as it is, without a warning.
  A null key of an item, `FilterValue` among them, is not copied into the record, but a null `OutputObjectName` is sent
  as null. No key of `odt` is left out.

`docgen_odt_execute.py`:

- An input file that is missing or not JSON, and `--input ""`: exit 2, before any org call.
- It first queries the type of every ODT of that name and runs only when all are `Extract` or `Transform`. Another
  type, a null one included: exit 2. No row, a failed query or a row without the field: exit 1. The ODT is not run in
  any of these cases.
- A failed call, an answer that is not JSON, a CLI that did not start and a `null` answer: exit 1, one fixed line each.
  For a refusal the line gives the org's error code and field names.
- A refusal is a failed call, exit 1, also when the CLI exits 0: a non-empty list of objects whose `errorCode` is
  non-empty text. Before, the script printed `Status: OK` for it. A list with a null or empty `errorCode` in a row is
  the ODT's result.

## Reading a refusal

A refused record shows the org's error code and field names, not its sentence. A code is shown only in capitals,
digits and underscores (at most 60 characters), and a field name only when it starts with a letter, has at most 80
characters and is not shaped like a record id. To see the full sentence, repeat the one
refused call by hand with `sf api request rest` (`--method POST`, the record as `--body`, the same path and
`--target-org`). A call that the org then accepts creates the record.

## Limits

- `docgen_odt_create.py` does not say that formulas were not checked when the formula query fails: only the fixed query
  line shows, and the run exits 0.
- It does not say that the formula query gave no rows although formulas were sent.
- A formula row without `FormulaConverted` is reported as a null `FormulaConverted`.
- After an unreadable answer to a create, the record may exist in the org.
- The start-up check judges by the CLI's exit code alone; it does not read the answer.
- Calls to the org after the start-up check have no time limit; a CLI that hangs there is waited for.
- `docgen_odt_execute.py` sends `--record-id ""` as it is.
- It tells a failed call by the CLI's exit code and, at exit 0, only by a refusal list or a `null` answer; any other
  JSON answer is taken as the ODT's result. For a refused create of an item with an unknown field, `sf api request rest`
  exited non-zero and answered with a list that carried an `errorCode`. [Measured: 2026-12-31, 264, scratch, one org]
  [Open: the exit code for other refused requests, a refused ODT run among them.]
- For that refusal the script's line showed the code alone, with no field name. [Measured: 2026-12-31, 264, scratch,
  one org] [Open: the shape of other refusals.]
