# Document Generation Toolkit Scripts

Read when running one of the nine `docgen_*` scripts, five for ODTs and four for templates: its command, what it needs,
its exit codes and what it does not tell you. Parent: [document-generation](../SKILL.md).

On the org run, the stored `Type` values found were `Extract` and `Transform`, and a new item with an unknown field was
refused with the code alone (`INVALID_FIELD`), no field names. The scripts' tests, with a stand-in CLI, cover failure
paths on this page, but not every one. [Measured: 2026-12-31, 264, scratch, one org]

## Commands

`<skill_dir>` is the absolute path of the folder that holds [SKILL.md](../SKILL.md).

### ODT scripts

| Script | Org access | Command |
|---|---|---|
| Validate an ODT's items | reads | `python3 "<skill_dir>/scripts/docgen_odt_validate.py" <odt_name_or_id> --target-org <sf_alias_or_username>` |
| Compare two ODTs | reads | `python3 "<skill_dir>/scripts/docgen_odt_compare.py" <source> <target> --target-org <sf_alias_or_username>` |
| Inspect an Extract's hierarchy (`--validate-only`, `--json`) | reads | `python3 "<skill_dir>/scripts/docgen_odt_inspect_hierarchy.py" <odt_name_or_id> --target-org <sf_alias_or_username>` |
| Execute an Extract (`--json`, `--count`, `--field FIELD`, `--api-version VERSION`) | reads | `python3 "<skill_dir>/scripts/docgen_odt_execute.py" <odt_name> --record-id <id> --target-org <sf_alias_or_username>` |
| Execute a Transform | reads | `python3 "<skill_dir>/scripts/docgen_odt_execute.py" <odt_name> --input <file.json> --target-org <sf_alias_or_username>` |
| Create an ODT from a spec (`--dry-run`, `--example extract\|transform`) | writes | `python3 "<skill_dir>/scripts/docgen_odt_create.py" <spec.json> --target-org <sf_alias_or_username>` |

`--dry-run` and `--example` need no `--target-org`.

### Template scripts

| Script | Org access | Command |
|---|---|---|
| List templates, show one (`--json`) | reads | `python3 "<skill_dir>/scripts/docgen_template_manage.py" list --target-org <sf_alias_or_username>`, or `status <name>` |
| Activate, deactivate | writes | `python3 "<skill_dir>/scripts/docgen_template_manage.py" activate <name> --target-org <sf_alias_or_username>`, or `deactivate <name>` |
| Upload a file, or replace it (an active template is deactivated, then reactivated) | writes | `python3 "<skill_dir>/scripts/docgen_template_manage.py" upload <name> <file.docx> --target-org <sf_alias_or_username>`, or `replace <name> <file.docx>` |
| Create or update a template (updating an active one needs `--reactivate`) | writes | `python3 "<skill_dir>/scripts/docgen_template_manage.py" create <name> <file.docx> --target-org <sf_alias_or_username>`, or `update <name> --extract-odt <odt_name>` |
| Download a template's file or a generated one | reads | `python3 "<skill_dir>/scripts/docgen_template_manage.py" download --template <name> --target-org <sf_alias_or_username> --output <file>`, or `--version-id <id>` |
| Generate a document (`--title`, `--no-convert`, `--timeout`, `--json`) | writes | `python3 "<skill_dir>/scripts/docgen_template_generate.py" --record-id <id> --template-id <id> --target-org <sf_alias_or_username>` |
| List a `.docx` file's tokens (`--json`) | none | `python3 "<skill_dir>/scripts/docgen_template_extract_tokens.py" <file.docx>` |
| Compare them with a Transform's items | reads | `python3 "<skill_dir>/scripts/docgen_template_extract_tokens.py" <file.docx> --validate-transform <odt_name> --target-org <sf_alias_or_username>` |
| Build, change or audit a `.docx` (`--example` prints a layout) | none | `python3 "<skill_dir>/scripts/docgen_template_build.py" create <layout.json> --output <file.docx>`, `replace <file.docx> --tokens <json> -o <out.docx>` or `audit <file.docx>` |

Each subcommand's `--help` lists the options the table leaves out.

`build replace` and `build audit` read the body and its tables, not headers or footers; `extract_tokens` reads those too.

Both forms of execute take the same output options. `--field FIELD` keeps only that output field, at the top level of
the answer, and can be repeated. `--api-version VERSION` takes two digits, a dot and one digit, with or without the `v`
(`v68.0`, the default, or `68.0`); anything else is exit 2. An ODT name with a space or another special character is
percent-encoded in the path.

Example output: `docgen_odt_validate.py` prints `✓ No errors found` for a mapper without errors. For an answer that is
one object, `docgen_odt_execute.py --count` prints a count for each key that holds an array, such as
`QuoteLineItems: 7`. For an answer that is a list, it prints `(root)` and counts a key only when the first entry holds
an array there.

## What they need

Python 3, and for a script that reaches an org the Salesforce CLI (`sf`) on PATH, signed in to the org. No clone.
Two packages from [requirements.txt](../scripts/requirements.txt) (`pip install -r "<skill_dir>/scripts/requirements.txt"`):

- `requests`: `docgen_template_manage.py create`, `upload`, `replace` and `download`. Without it they exit 2.
- `python-docx`: `docgen_template_build.py`, except `--help` and `--example`.

The five ODT scripts need neither. Before any other org call, a script that reaches the org checks that `sf` is there
and queries `Organization`; a failure is exit 2. `Org: <target>` goes to stderr once.

In the scripts that take an org, `--target-org` is the only option for it: `--org` is refused with one line that names
it, and options are spelled out in full.

## Exit codes

| Script | 0 | 1 | 2 |
|---|---|---|---|
| validate | no errors (there may be warnings) | errors found, a mapper the org does not hold, or a failed query | wrong options, no `sf` CLI, or an org that cannot be read |
| compare | equivalent | differences found, a mapper the org does not hold, or a failed query | the same as validate |
| inspect_hierarchy | no depth violation of HIGH severity | such a violation, a mapper the org does not hold, or a failed query | the same as validate |
| execute | the ODT ran and answered | the org holds no ODT of that name, its type could not be told, or the call failed | wrong options, an input file that cannot be used, an ODT of another type, no `sf` CLI, or an org that cannot be read |
| create | the ODT and all its items were created (or `--dry-run`, `--example`) | the ODT or an item is not shown to be created | wrong options, a spec that cannot be used, no `sf` CLI, or an org that cannot be read |
| template_manage | done, `--dry-run`, or nothing to change | a failed query, a template, or a file to download, that the org does not hold, a write that the org refused or that is not proven, a download into a folder whose file system takes no hard link | wrong options, a local file that is missing, not a ZIP archive, not writable or already there, no `sf` CLI, no `requests` package, an org that cannot be read, or `upload`/`replace` with a library file whose title only starts with the template's name |
| template_generate | the document was generated (or `--dry-run`) | a template the org does not hold, a failed lookup, a process that is not shown to be created, that ended in failure, that could not be read five times in a row, or that did not end within `--timeout` | wrong options, no `sf` CLI, or an org that cannot be read |
| template_extract_tokens | done, also when the template and the mapper differ | a mapper the org does not hold, or a failed query | wrong options, a template that is missing or not a readable `.docx`, no `sf` CLI, or an org that cannot be read |
| template_build | done | the work failed | wrong options or no command, a layout file or a `.docx` that is missing or cannot be read, a layout or `--tokens` that is not a JSON object, or no `python-docx` package |

`docgen_template_manage.py` exits 130 when stopped with Ctrl-C; during the final activation it may instead print a
recovery command, or send the activation again. `--help` prints each script's own statement of these.

## Writes and dry runs of the template scripts

`docgen_template_manage.py` takes `--dry-run` on `activate`, `deactivate`, `upload`, `replace`, `create` and `update`.
It reads the org, writes nothing and prints a line that starts `[DRY RUN]`: `Would deactivate: ...`,
`Would activate: ...`, `... would upload <file> ... as a new version of ContentDocument <id>, linked to the template
first if it has no link`, `Would create this DocumentTemplate...` or `Would write these fields...`, the last two followed
by the values. A template already in the asked state is reported as such, with exit 0.

A `manage` write counts only with proof. For a CLI write: exit 0, `status` 0, `success` true and the record's id. For a REST
create or upload: status 201, `success` true and the id; the activation in `create` answers 204. For a change of an
existing record the id must be that record's (first 15 characters). Otherwise one of two lines prints:

- `ERROR: <what> was refused, and nothing was written`, with the error code. Only for a REST 4xx answer whose list of
  errors has a code in every entry, so only for a create, an upload or the activation in `create`.
- `ERROR: <what> is not proven: the record may exist or be changed, so check the org before running again`, for every
  other case, any failed CLI write among them. A CLI that is not found says that the call was not sent.

The exit is then 1. When it is the final activation of `update --reactivate` or `replace` that is not proven, the
script reads the template back, and the exit code follows what it reads.

No write is sent a second time, with one exception: an activation that Ctrl-C interrupts in `update --reactivate` or
`replace` is sent again when the template reads inactive. When that read fails, nothing is sent, the command that puts
the template back is printed and the exit is 1. Read a template back with `status` after a write.

No message of the CLI or the REST API is printed by `manage`, nor the text of a connection error; a refusal shows its
HTTP status, code and fields. No REST call follows a redirect. `docgen_template_generate.py` prints the org's response
text for a process that ended in failure.

`upload` and `replace` make the template's link to its file when it is missing. A library file whose title only starts
with the template's name is exit 2, with its id: give it as `--content-doc-id` if it is the one. With no link,
`status` and `download` use a single partial match, with a warning; with two or more, `download` exits 1 before any token
request. With no link and no library file, `status` prints "not resolved" and exits 0.

`docgen_template_generate.py --dry-run` prints the template, the record, the type and `Dry-run DGP payload:` with the
JSON it would send, and creates no process. Without it, the process counts as created when the CLI exits 0 and its answer
shows success and an id; otherwise the line says that it "is not shown to be created" and the exit is 1.

## Download

Without `--output`, the file goes to the current folder under the base name of a name from the org: with `--template`, the
template's name and `.docx`; with `--version-id`, the version's title and extension (`.bin` if it has none; `download.bin` with no version row). Before it
asks for a token or the file, the command checks the destination: an existing name, a dangling link too, is exit 2, unless
`DOCGEN_FORCE_OVERWRITE` is exactly `1`. A destination that cannot be examined (a folder without search permission, for
example) is `cannot write the file`, exit 2, at the same point. The queries that find the file have run by then.
The bytes go to a temporary file `.docgen-*` in the destination's folder, which gets its name only when complete: through
a hard link, or under overwrite by replacing the old file. The saved file has a new file's normal permissions.

## How the ODT scripts behave

All five:

- A second, blank or control-character target is refused.
- A query counts only when the CLI exits 0 and the answer says that it is complete (`status` 0, `done` true,
  `totalSize` equal to the number of rows, with no Boolean in place of a number). A failed query, an incomplete answer, or one that cannot be read prints one fixed line, with the
  error's code when that is a plain identifier. The CLI's own message is not shown.
- `--help` prints the whole description, with the exit codes and the org access.

`docgen_odt_validate.py`, `docgen_odt_compare.py`, `docgen_odt_inspect_hierarchy.py`:

- A failed query for the mapper is not followed by `ODT '<name>' not found`; that line is for an answer with no
  row.
- A row without a field that the script asked for is a failed query: exit 1.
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
- Without a proven ODT the line is `ERROR: creating the ODT is not proven, and no item was sent: <why>`, exit 1. Where
  the record may exist, `<why>` says so and to check the org before running again.
- An item that does not count as created, a refused one, an empty or unreadable answer and a CLI that did not start
  among them, is one failed item. The run goes on, prints `Done: N created, M failed` and exits 1.
- A failed item's line has its number, its `OutputFieldName`, `creating the item is not proven:`, a fixed reason and, for a refusal, the org's error code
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
  non-empty text.  A list with a null or empty `errorCode` in a row is
  the ODT's result.

## Reading a refusal

A refused creation of a record shows the org's error code and field names, not its sentence. A code is shown only in capitals,
digits and underscores (at most 60 characters), and a field name only when it starts with a letter, has at most 80
characters and is not shaped like a record id. To see the full sentence, repeat the one
refused creation by hand with `sf api request rest` (`--method POST`, the record as `--body`, the same path and
`--target-org`). A call that the org then accepts creates the record.

## Limits

Template scripts:

- `download` needs a file system with hard links; on one without, it exits 1 and saves nothing. `DOCGEN_FORCE_OVERWRITE=1`
  gets round that, without the protection against a file that appears meanwhile.
- Under overwrite the old file is replaced, not written into: its permissions are not kept, a link at that name is
  replaced and not followed, and the folder must be writable.
- A folder that another user or program can write to during the run is not protected. Inherited access lists are not
  modelled.
- A refused cleanup, or a kill that Python cannot catch, leaves the temporary `.docgen-*` file.
- A title that ends in `/` gives the bare extension as the file's name.
- An interrupt in the instant the temporary file is made can leave it behind.
- A destination folder reached through a link with an absolute target, whose real path is near the system's path limit,
  fails with `File name too long`: exit 2, and nothing is written.
- If the temporary file cannot be opened for writing after it was made, it is removed, and its descriptor stays open
  until the command ends.
- An output name that the terminal's encoding cannot print gives an error from Python, not one line.
- `download` saves a direct 200 answer as it is; the content is not checked.
- The REST calls of `manage` have no timeout: a connection that hangs, hangs the command.
- Ctrl-C during a write gets no line about its outcome: look in the org.
- A change of activation that lands after the script read the state is not seen. A line that the template reads back
  active is printed after a Ctrl-C too.
- An `sf` that is there and cannot be run is reported as not proven, although nothing was sent.
- A dry run of `upload` or `replace` does not say whether the file link is missing.
- Wrong options that the parser itself finds, and no command at all, print its usage lines before the error.
- `generate` does not check the ids in the answer it polls. Each run starts a new process: after a timeout, look at the
  `Status` of the printed DGP Id before you run again.

ODT scripts:

- `Done: N created, M failed` counts an item whose answer is unclear as failed, although it may exist.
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
