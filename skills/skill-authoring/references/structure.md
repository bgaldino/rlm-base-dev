# Scope and Structure of a Skill

Read this when you write a new skill, decide between a new skill, an existing one and `AGENTS.md`,
lay out a skill's body, add a script, tag a claim, or split a sub-file out. It has the do and don't table for real names, good
skill candidates, what each section holds, the script contract, the source tags, and every reason and rule for a split.
For these topics [`SKILL.md`](../SKILL.md) states the rules in short; the full text is here.

## Instances vs. mechanism

A skill that hardcodes the instances it happened to be written against becomes a runbook
for one scenario and quietly wrong for every other. It also ages badly: the moment a
vertical is added or a name changes, the skill is misleading rather than merely
incomplete.

**Write procedures against a placeholder, and give the reader a way to fill it in:**

| Do | Don't |
|----|-------|
| `-o version_full_names "<Version>"`, with a query that finds `<Version>` | `-o version_full_names "QuantumBitBundle_V1"` as the instruction |
| "the discriminator is `UsageType = 'Constraint'`" | "the constraint models are X, Y and Z" |
| A **Discovery** section near the top: what the org has, what the repo ships, what the flow uses | An inventory presented as the operative list |

**Real names are still valuable — in three specific places:**

1. **A clearly-labelled examples/worked-example section.** "Worked example — adding
   `QB-CMT-TKN-BND` to `QB-COMPLETE`; substitute your own."
2. **A "what this repo ships today" table**, marked as a snapshot that will age, with the
   discovery command that supersedes it.
3. **Recording a deliberate policy decision** that is genuinely repo-specific — e.g.
   "exactly one model per family may be active; Bundle is the chosen one, Complete and PCM
   are kept inactive for A/B". That is real, durable knowledge and belongs written down.

The distinction is whether the name is the **instruction** (wrong) or the **illustration
or recorded state** (right).

`skills/expression-sets/references/expression-set-types.md` is the model to copy: it grounds its type table
in a live query, then lists instances in a column explicitly headed *"Shipped example(s)
in this repo"*.

**Scope the claim, too.** "Only one X may be active" is a different statement from "only
one X per family may be active"; the second is true here and the first is not. An
over-broad rule reads as authoritative and sends someone deactivating unrelated records.

---

## New Skill vs. `AGENTS.md`

### Create a new skill when guidance is specialized

Create a new skill when it answers a different user question from every existing skill
and at least two of these are true:

- The workflow applies to a specific task family, not every repository action.
- The guidance needs examples, decision tables, validation commands, or
  troubleshooting branches.
- The content would make `AGENTS.md` longer without helping every agent.
- Agents should load it only after recognizing a task type.
- The workflow may grow sub-files, references, scripts, or templates.

Good skill candidates:

- Authoring release enablement exercises.
- Creating SFDMU data plans.
- Validating ERD/schema drift.
- Writing Robot Framework tests.
- Authoring and registering AI-agent skills.

### Update `AGENTS.md` when guidance is universal

Update `AGENTS.md` when the rule must be visible before an agent chooses a
skill, including:

- Safety-critical DO NOT rules.
- Repository-wide conventions.
- Entry-point changes that affect all tools.

### Update an existing skill instead of creating a new one when it fits

Update an existing skill when the new guidance is an extension of an existing
workflow and does not require independent routing. If the new content is large
or optional, add a linked sub-file rather than a new top-level skill.

---

## Instruction body

Every top-level `SKILL.md` should include these sections near the top, in this
order where practical:

1. `# <Skill Name> — <Short Purpose>`
2. Intro paragraph: what the skill is for and who can consume it.
3. `## Quick Rules`
   - 5-8 numbered rules.
   - State the most important decisions and commands.
4. `## DO NOT`
   - Explicit safety constraints.
   - Include destructive actions, generated-output rules, source-of-truth rules,
     and tool-specific traps.
5. `## Entry Conditions`
   - Table or bullets describing when to read the skill.
   - Include adjacent cases that should use another skill or `AGENTS.md`.
6. Main workflow sections.
7. `## Examples`
   - Small, concrete examples that demonstrate routing and expected edits.
8. `## Validation Checks`
   - Commands and review checks agents should run before commit/PR.
   - `### Org read-back` when the skill guides writes to an org (see [`org-read-back.md`](org-read-back.md)).

Use imperative wording. Prefer concise tables and short examples over long
narrative. Keep detailed reference material in linked sub-files.

---

## The script contract

A tool that belongs to one skill lives in that skill's `scripts/` folder, so that it is there when the skill
is installed alone. A tool that only works on this repository's own files (`templates/`, `docs/`, `datasets/`)
stays under the top-level `scripts/`. Some skills' tools are still under the top-level `scripts/` and move over
time, so a tool's place there does not make it a repository tool. One exception: a tool there that imports
only the standard library and that a skill's text tells people to run can go on the list in
`sync_skill_copies.py`, together with the data files it reads. The skill gets generated copies, its text gives
the command as `python3 "<skill_dir>/scripts/_shared/<tool>.py"`, and the tool meets the table below. Private modules of a larger tool go in a package folder,
`scripts/<package>/`.

**Each script:**

| Rule | How it is checked |
|---|---|
| takes `--target-org <alias or username>` if it touches an org; has no argument whose name begins with `org`, whatever its dashes or case, or with `target-org` and goes on (`--target-orgs`), and no option for an access token or session id. argparse takes `--org` as short for `--organization`, so the old name would still work. A short name goes into the same call, `add_argument("--target-org", "-o", ...)`; no other argument writes to its `dest` | Lint. It refuses a `dest` as it refuses an option's name: `dest="org"`, `dest="access_token"` |
| if it acts on an org: takes the org from the person on every run. No default in the code, none from an environment variable, no falling back to the CLI's default org: every `sf` command names the org. With no org given it stops before any call, with exit 2 and one line that names the option; `required=True` does that. A client's configuration file that names the org as an argument names it. CumulusCI tasks are not meant: they take the org from CumulusCI | Lint (`org-named`), here and in every Python file under the top-level `scripts/`: defaults, `nargs="?"`, environment variables, and `sf` commands written as a list. Reviewer: an option that is not `required`, an org that the code sets when none is given, and commands put together in another way |
| if it needs a second org, such as a source and a target: calls the target `--target-org`, and the other a name that does not begin with `org`, such as `--source-org` | Lint: the name. Reviewer: which org is which, and that each of the two options refuses a second value |
| if it works on one org: refuses a second `--target-org`, in any spelling, and a blank one, while argparse reads the options and before it calls anything: exit 2 and an error that names the option. (On the side of a subcommand that does not take the option, `parse_args` refuses it with an error of its own. `parse_known_args` hands it on without a word, and also one behind `--`; a script for one org that uses it is for the reviewer.) argparse keeps the last one without a word, so the option needs an `action` of its own that refuses: `OneOrg` below. `allow_abbrev=False` alone lets the full name through twice. The option is in the main parser or in subcommands, not in both: a subcommand's default would replace the org given before it | `tests/test_check_script_contract.py`. The test tries the org twice in the usual spellings, in each place where argparse takes it. A script that handles its arguments in its own way is for the reviewer. A blank org on its own is tried only on the code below; for a script with another action, that is for the reviewer too |
| if it works on several orgs: takes `--target-org` more than once, `add_argument("--target-org", action="append")` | Lint: the name. Reviewer: it acts on every org it is given. A script for one org does not use `append` |
| says once in its docstring `Org access: none.`, `Org access: reads.`, `Org access: writes.` or `Org access: deletes.`, on a line of its own: one word, the strongest that is true. `deletes` includes overwriting data that cannot be restored | Lint: it is there in one of these forms and agrees with the options and `writes_org`; without it, a script with `--target-org` has to meet the rules for one that deletes. Reviewer: it is true |
| has `--dry-run`, `--preview`, `--confirm` or `--execute` if it writes or deletes. The last two are for a script that previews by default. An option with another name for this (`--apply`, `--yes`) is renamed when the script moves | Lint: it has one of the four. Reviewer: the preview sends no write |
| if it deletes: the skill has `destructive: "true"` in its metadata, and its DO NOT section names the script, outside a code block | Lint |
| exits 0 when done, 1 for a failed check or failed work, 2 for bad input, a missing tool or no sign-in; its docstring lists the codes, and `--help` prints it | Lint: `--help` prints the docstring, and the docstring has a line that starts with "Exit" or "Exits". The first such line and the lines below it, up to the first blank line, name 0 and 2 as numbers, so put no blank line between `Exit codes:` and the list. Reviewer: the codes are right |
| prints the org it acted on | Reviewer |
| reads back what it wrote, names the read-back in its help, or writes an expected-state file for `verify_org_state.py` | Reviewer |
| writes files under `skill_output_root` (`scripts/_output_root.py`), or to a path the caller gave | Checked by the reviewer, not by the lint: the run without a clone, below, shows where every file landed and that nothing was written outside the output folder |
| when it is started, leaves its skill's folder as it was: nothing new, changed or deleted, Python's `__pycache__` included. (A process that imports the script may cache the script itself.) A script that imports a helper or a module of its skill does so at the top and not inside a function, with the lines below that switch the bytecode off and give the setting back | `tests/test_check_script_contract.py`, for what `--help` and, if the script is for one org, starts with one org and with two leave behind. It does not see code that these starts do not reach, such as an import inside a function. Reviewer: the setting is given back; the run without a clone, below, shows the rest |
| reads no file outside its skill, or says "needs a clone" in its docstring | Checked by the reviewer, not by the lint: the run without a clone, below, finds a file that is missing there |
| imports only the standard library, the skill's own modules, helpers from `scripts/` and listed packages; the skill names each package, and the script says so when one is missing, after it has read its options, so that `--help` works without the package | `sync_skill_copies.py`. Reviewer: the last part |
| imports a helper by its plain name (`from sf_errors import ...`), never as `scripts.<helper>` | `check_helper_imports.py` |
| if it is directly in `scripts/`: has the two path lines below before it imports a helper, and also when a script imports a module of its own skill, because that module may import a helper | Lint |
| if it is directly in `scripts/`: has an `if __name__ == "__main__":` block, or another file in the skill's `scripts/` imports it. An `__init__.py` needs neither. A skill's tests go in its `tests/` folder | Lint |
| calls no model | Reviewer |

**Two scripts are excepted: `skills/mcp-integration/scripts/mcp_multiplex_proxy.py` and `mcp_auth.py` beside it.** Both are
an MCP client's own programs and take the org's address, `--instance <address>`, on every run that reaches an org, in place of `--target-org`. The
proxy is excepted because a client starts it and it forwards the client's calls, writes included: it says `Org access: writes.` and has
no preview option, since the confirm step is the client's. `mcp_auth.py` is excepted because it authenticates against an address
and touches no record. It says `Org access: signs in.`: the script signs in to the org it is given and mints tokens for it, and
reads and writes none of its records. The list `EXCEPTIONS` in the lint names the two files, with the access line of each. No
other script may use that line, and a test fails when the list holds any other file.

`tests/test_check_script_contract.py` starts every script directly in `scripts/`, and each listed tool in `_shared/`, in a copy of its skill: with
`--help`, and a script for one org also with one org and with the org given twice. A script without `--target-org` is
started with one, and has to refuse it. For these starts the test makes every other argument optional. The only
program that a script finds is a fake `sf`; any other one that is started in one of Python's usual ways is blocked,
and so is the network. That guards against accidents. It is no sandbox. If a script needs more than that to answer,
or the test says "cannot classify", change the script so that it reads its options before it does anything else and
checks how they fit together only after argparse has read them. If that cannot be done, or the script is of another
kind (a tool in a package folder, a script that is not Python), teach the test the new form in the same PR; there is
no list of exceptions. If `--help` fails because a helper is missing, run `sync_skill_copies.py` first. The same test
runs the code block below as it stands, in the main parser and in subcommands.

**Required evidence in every PR that moves a script into a skill: the run without a clone.** Copy the skill's folder
out alone, and run the script from there, started from an empty folder. A plugin install does not do: it is a copy of
the whole repository, so a file that is missing from the skill is found there. The PR names the commands that were
run, says where every file landed, and says that nothing was written outside the output folder, except to a path
given on the command line. The run does the script's real work, not only `--help`, with `PYTHONDONTWRITEBYTECODE` and
`PYTHONPYCACHEPREFIX` both not set (the repository's `.envrc` sets the second, so start it with
`env -u PYTHONDONTWRITEBYTECODE -u PYTHONPYCACHEPREFIX`): with either one nonempty, bytecode that the script would leave
in the skill does not show. The PR says that the skill's folder is as it was before. The reviewer checks this, and the PR does
not merge without it. A script that says it needs a clone is run in one instead, started from an empty folder outside it.

**Known gaps.** The three scripts that were in skills before this contract, and the MCP scripts, do not meet every row, and the lint
has two limits to know about when a script moves. The changes to `ledger.py` and `org_truth.py` are tracked.

- `ledger.py` writes under the folder it is started from, not under `skill_output_root`.
- `ledger.py` ends with 1, not 2, when one of its own files was edited by hand into something it cannot use: a
  ledger of another shape, or a `regen-scores.md` it cannot read.
- `org_truth.py --only <sections>` does not name the org it read, unless `org` is one of the sections.
- The four MCP scripts of `mcp-integration` keep the resolved settings, the sign-in and the tool lists in the home folder (the
  sign-in in the Keychain on macOS), not under `skill_output_root`: every client and every folder shares them. The stored
  sign-in is a refresh token, valid for up to a year, and the last access token. `write_connector_config.py` without a folder
  writes `.mcp.json` into the folder it is started from.
- `mcp_auth.py status`, and `--prime` of the proxy and of `write_connector_config.py`, end with 1, not 2, when nobody is signed in
  to the gateway. `mcp_auth.py` also ends with 4 when it could not refresh the cached sign-in and kept it, and with 5 when
  the org refused `client_credentials`.
- The commands of the Transaction Data Harness (`python skills/txn-data-harness/scripts/txn_harness.py`) that start a run (`plan`, `run`,
  `quote-to-cash`) also end with 3 when the org lacks an account, a product or a setting that the run needs or does not
  answer the reads for them, and with 4 when the config cannot be used or no folder can take the run files.
- `detect_doors.py` exits 0 when `sf` is missing or nobody is signed in, where the table says 2. To report that
  is its purpose, so this stays.
- `detect_doors.py` says `Org access: none`. It names no org, but it runs `sf org list`, which may ask a dev hub
  about its scratch orgs. The line below the access line says so.
- When a script's `--target-org` is defined in another module of its package, the lint accepts no access line but
  `Org access: none`, a word that skips the preview and destructive rules. The PR that moves such a script
  settles it.
- `ui_check.py shot` and `user-shot` close the browser in a `finally`: an error there hides a pending exit 2 and its line.
- `diff_context.py` and `manage_context_filter.py` do not check whether a definition or filter read was refused; a refused
  one can read as empty.
- The mapping lookup shared by `context_session.py`, `create_context_instance.py`, `persist_context_instance.py` and
  `build_hydration_data.py` does not check it either: a refused definition that still has a usable mapping is used.
- `context_session.py` takes a null or a text as the answer to an attribute update or a tag write as no failure.
- `context_session.py` still polls a refused persist that came with a `referenceId` or an `id`, so it can print an OK
  outcome before it exits 1.
- A `Completed` tracker row with an empty `Response` object counts as a confirmed persist, and one without a `Response` as not
  confirmed. Whether the platform sends either is not measured.
- The lint accepts a positional argument named `token`.
- The three scripts of `usage-consumption` end with 1, not 2, on no sign-in. `qb_usage.py orchestrate` also uses 2 for a
  stall and adds 3 for a class or flow it does not find, and `build_quote_to_asset.py` without `--ramp-years` does not refuse a
  `--start` or `--end` that is not a calendar date. Its `references/orchestration-and-reset.md` has each script's exits.

The two path lines, the import of a helper (here `sf_token`) that leaves no bytecode, and an action that refuses a second
or a blank org and names the option it is on (`parser.add_argument("--target-org", action=OneOrg, required=True, ...)`):

```python
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    from sf_token import org_auth
finally:  # a process that imports this file, such as a CumulusCI task, keeps its own setting
    sys.dont_write_bytecode = _no_bytecode


class OneOrg(argparse.Action):
    # The parsed options then carry a mark, `_target_org_given`, also in vars(args). An org read into them again is refused.

    def __call__(self, parser, namespace, value, option_string=None):
        name, mark = max(self.option_strings, key=len), f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error(f"{name} is given more than once; give it once")
        if not (value or "").strip():  # None: a bare option with nargs="?", which the lint refuses
            parser.error(f"{name} is blank, as an unset shell variable gives; name an org")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)
```

The lint is `scripts/ai/check_script_contract.py`; its docstring lists each rule and what it does not see. A
script meets the contract before it moves into a skill, or in the PR that moves it: the lint has no exceptions but the two above.
A finding that is wrong for a real file is handled with that file, in the PR that moves it.

A helper gets to the skill as a generated copy in a `_shared/` folder beside the script: run
`python scripts/ai/sync_skill_copies.py` and commit the result.

**Old option names.** When a script moves, its org option becomes `--target-org`, and nothing else. The PR that
renames it changes every caller: tasks, tests, documents, other scripts. The old name is not kept as an alias.

**How a skill writes the command:**

- Its own script: `python3 "<skill_dir>/scripts/<tool>.py"`. `SKILL.md` says once that `<skill_dir>` is the
  absolute path of the folder that holds it. A tool started as a module, which finds its helpers through
  the second folder: `PYTHONPATH="<skill_dir>/scripts:<skill_dir>/scripts/_shared" python3 -B -m <package>.cli`.
  `-B` keeps Python from writing bytecode into the skill.
- A path that starts with `scripts/`, `tasks/`, `docs/` or another top-level folder is relative to the
  repository root. For a script it also tells the reader that the step needs the whole repository.
  Some skills name the root from their own folder instead, `<skill_dir>/../../scripts/verify_org_state.py`, so that the command also
  starts from a person's own folder. A file started that way finds its root with `Path(__file__).resolve()` or
  `os.path.realpath`: in a clone the client can give the link under `.claude/skills/` as `<skill_dir>`, and `os.path.abspath`
  drops the `..` without following it.
- Another skill's script: name that skill and give no command. `setup` is an exception, because it runs the
  detector in `setup-tiers`. The `expression-sets` and `decision-tables` commands are another: other skills'
  pages give them from the repository root, as `python3 skills/expression-sets/scripts/<command>.py`, and a step
  written that way needs the whole repository; the commands themselves need only the skill's folder. The
  `document-generation` ODT commands on the `odt-authoring` page are written the same way.
- Files outside `skills/` use the path from the repository root. Markdown links stay relative to their file.

`analyze_agent_tooling.py check` fails a `<skill_dir>` path or a `scripts/` path that does not exist.

---

## Source tags

Tag a claim about product behavior with its source, adding a parameter where it helps. The
common tags are `[Help: <article>]`, `[Dev guide: <page>]`, `[Repo: <path>]`,
`[Measured: <date>, <release>, <org shape>]`, `[Platform behaviour, traced]` and `[inferred]`;
other source names follow the same pattern.
A tag names the kind of evidence, never an internal source: this repository is mirrored publicly,
so no tag, claim or note may cite a core path, class, method or line, a branch, a ticket or work
item id, a chat or an internal tool by name. `[Platform behaviour, traced]` stays bare; describe an
internal gate by its effect. Keep the claim and drop the source (`check_mirror_safety.py`, gated
as `mirror_safety`; `mirror-safety: allow` exempts a line). Internal repo and tool names are matched from a private denylist the maintainer holds; without it only structural patterns run, so run it with the denylist before each push (see `scripts/ai/README.md`).
When a claim is not settled, add `[Open: <the check that would settle it>]`. If a live check
ran, first state what it showed with a `[Measured: …]` tag. List every open item with
`rg -n '\[Open:' skills`.

---

## When to split

Split a sub-file when any of these are true:

- The top-level skill is becoming difficult to scan or its `SKILL.md` body is over 18,000
  characters. That is the target, which leaves headroom under the length some clients flag;
  `python scripts/ai/check_skill_size.py` measures it, and the gate only prints a notice.
- Only some tasks need the content, such as one product domain, one framework,
  one release, or one advanced troubleshooting path.
- The content is reference-heavy: generated indexes, object maps, feature
  inventories, examples, or large decision tables.
- The content changes on a different cadence from the parent skill.
- A Cursor rule or another skill needs to point agents directly to that focused
  topic.

Sub-file rules:

1. Place the file in the parent skill's `references/` folder: a worked example in `examples/`, a
   template to copy or a data file in `assets/`, a script in `scripts/`. Only `SKILL.md`, an
   optional `README.md` and these folders (plus `tests/`) may sit at a skill's root;
   `check_skill_packaging.py` fails anything else. A shared docs artifact stays where it is.
2. Link the sub-file from the parent `SKILL.md` with a clear "read this when..."
   condition.
3. Describe it in the parent `SKILL.md`'s own sub-file list. That list is the
   only registry — `AGENTS.md` carries no second-level index, so a sub-file that
   is not described by its parent is effectively undiscoverable. **Write the
   filename as a code span (`` `references/sub-file.md` ``) or a Markdown link** — those are
   the two forms `analyze_agent_tooling.py check` recognizes as registration, so
   a name mentioned only in running prose fails the gate. A path relative to the
   skill directory, to `skills/`, or to the repo root all work, as does a
   glob (`` `references/domains/*.md` ``) for a whole sub-directory.
4. Keep sub-files directly in `references/` when possible; a group folder inside it, such as
   `references/elements/`, is fine. Avoid nested reference chains.
5. If a sub-file is generated, mark it as generated and document the command
   that refreshes it.
6. Start a sub-file of more than 500 lines with a `## Contents` list of its sections.
7. After you shorten or split a skill, run
   `python scripts/ai/check_skill_coverage.py --base origin/main --verbose <skill>`. It lists the names,
   text, files and routes that are gone. Restore a lost name or route, or be able to say why it went, and
   read the text list: a changed number or a reversed rule shows only there. The gate only prints a notice.
