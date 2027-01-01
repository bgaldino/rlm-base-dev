# Cursor Rules for File-Pattern Injection and Testing Non-Cursor Consumption

How a Cursor rule points at a skill, how to test that other tools consume it, and how to
check that it still works when installed without the repository. The first two sections moved
here from `SKILL.md`.

## Cursor Rules for File-Pattern Injection

Add a Cursor rule when all of these are true:

1. The guidance is useful exactly when editing files that one or more glob patterns can name.
2. Forgetting the guidance commonly causes review churn or unsafe changes.
3. A skill page or an `AGENTS.md` section holds the guidance already. If none does, write it there first.

Create `.cursor/rules/<topic>.mdc` with frontmatter like:

```yaml
---
description: Short reminder for the rule picker
globs:
  - path/or/glob/**/*.ext
alwaysApply: false
---
```

Then write a heading, one sentence that names the page to read, and the one to five blocks of it that an agent
must not miss, as a quote:

```markdown
# Apex classes

Read `skills/apex-authoring/SKILL.md` before you edit a matching file: it holds the guidance.

From `skills/apex-authoring/SKILL.md`:

> - **DO NOT** bind a raw `String` to an Id field or do DML with `Id = someString`.
> - **DO NOT** commit `System.debug` or `TEMP DEBUG` blocks.
```

The rules for a quote, which `scripts/ai/check_rule_quotes.py` (a `pr_gate` check) enforces:

- **A source line stands above it**: ``From `<path>`:`` on a line of its own. The path is `AGENTS.md` or a file in
  `skills/`; a symbolic link that leads elsewhere is refused. A rule may quote more than one page, each under its own
  source line.
- **At most five quoted blocks in a rule, and at least one.** A block is a list item or a paragraph, over as many lines
  as it needs, up to the next blank line, list marker, heading or line that starts with `|` (a table row). Blocks from
  all pages count together.
- **Every line of a quote starts with `> ` in column one.** A bare `>` may separate blocks. The check refuses a line that
  looks like part of a quote and is not written so: an indented `>`, a `>` inside a list item, a `>` without its space,
  and text right under a quote with no blank line between. It also refuses a list item or a quote with no text.
- **A rule holds no code fence and no HTML comment**, in a quote or outside one: a quote in either is not shown as
  guidance. The check refuses each line that opens or closes a fence, or contains `<!--`.
- **It is one whole block of that page, word for word.** Part of a block fails, because the part left out can be the
  exception that changes its meaning. If a block is too long to quote, shorten it in the page. A further paragraph
  indented under a list item is a separate block that the quote does not cover, so a reviewer reads the page around a
  quoted bullet.
- **It stands in that page once.** A block that the page has twice fails. Text in a fenced code block of the page does
  not count as the page's guidance.
- **Only whitespace is normalised:** wrapped lines are joined, and a run of spaces counts as one. The list marker is
  not compared, so `3.` in the page can be `-` in the rule. Copy a link with its target, as the page writes it, although
  a relative target does not resolve from `.cursor/rules/`: the line above the quote names the page.

The check is not a Markdown parser: it compares lines and blocks as written, and renders nothing. Five limits follow:

- A run of spaces counts as one inside a code span too, so the check does not see a change there.
- A wrapped line that begins with a list marker, or with a number and a full stop, is read as a new block. A correct
  quote can then fail, and a quote of the first part alone can pass without the rest of its bullet; wrap the line at
  another word.
- Text in an HTML comment of the page counts as the page's text.
- A code fence of the page ends only at its closing line. After a fence that is never closed (one that ends with its
  list item, say), the check can take text for code and code for text. The check also measures a closing line's indent
  from its opening line, where a renderer measures it from the margin, so a run of the fence's characters inside an
  indented example can end the fence for the check alone, and the example's text then counts as the page's text. Close
  every fence, and start its closing line in the same column as its opening line.
- In a rule, a quote counts wherever its line stands, also where a reader sees no quote: inside raw HTML (a `pre`
  element, say), or after an unusual line separator inside a code span. Write each quote as a plain, visible
  blockquote, and keep raw HTML out of a rule.

The check looks at the text outside the quotes only for the source lines and for the forms it refuses, so a line such as
`- >= 5` there is refused too: word it another way. It compares that text with nothing. Keep it to where to read, and
never to what to do.

After adding a rule, add it to the `skills/README.md` File-Specific Rules table, which is the canonical list, with the
same file patterns as its `globs`. `AGENTS.md` needs no edit.

---

## Testing Non-Cursor Consumption

Run these checks before committing a new or materially changed skill:

Run `python scripts/ai/analyze_agent_tooling.py check` first. It gates discovery
metadata, native link targets/Git modes, local navigation file targets, repository
paths cited in code spans, `scripts/` and `<skill_dir>` paths in code blocks too, and the
root byte ceiling alongside the existing baseline checks. Stage new symlinks before
checking their Git modes, and a new file before a skill cites it. A cited path that is absent on purpose needs an entry, with its reason,
in `CITED_PATH_ALLOWLIST`. See [scope and exclusions](../../../scripts/ai/README.md)
for link syntax and private-reference handling. Static checks complement the
client smoke tests below; they do not establish native client discovery.


1. **Discovery from repository entry points**
   - Parse the entry point's YAML frontmatter. Check that `name` matches the
     directory and that both fields meet the [constraints](front-matter.md#discovery-metadata). Read the
     description alone to confirm it identifies when to choose this skill.
   - For a **top-level skill**: confirm the generated `AGENTS.md` Skill Index lists its
     name and the router links it (`generate_skill_manifest.py --check` and the skill
     index parity check enforce both).
   - For a **sub-file**: confirm the parent `SKILL.md` describes it. That is the
     only registry — `AGENTS.md` deliberately has no second-level index, so a
     sub-file its parent omits cannot be found from any entry point. This is
     enforced: `python scripts/ai/analyze_agent_tooling.py check` fails on any
     sub-file its parent does not name.
   - Confirm `skills/README.md` lists top-level skills.
   - Confirm both native discovery link sets match the canonical skill
     directories and resolve to them, including their supporting files.
   - Confirm `.github/copilot-instructions.md` still points agents to
     `AGENTS.md` and `skills/*/SKILL.md`.
2. **Manifest resolution**
   - Run `python scripts/ai/skill_manifest.py --check` when the manifest changes.
   - Run `python scripts/ai/skill_manifest.py --list-skills foundations` and
     confirm the new skill appears when it is manifest-registered.
3. **Plain-file readability**
   - Open the skill with `sed -n '1,160p' skills/<name>/SKILL.md` and
     confirm a non-Cursor agent can understand the entry conditions, DO NOT
     rules, examples, and validation checks without hidden Cursor context.
4. **Rule parity**
   - If a page that a Cursor rule quotes changed, run
     `python scripts/ai/check_rule_quotes.py` and bring the quote into line.
5. **Doc consistency**
   - Follow `skills/doc-consistency/SKILL.md` before PR.

---

## Testing a no-clone install

A skill reaches people three ways besides a clone: the skills zip, `npx skills add`, and a
plugin. The zip carries the skill folders and `LICENSE.txt`, the installer the skill folders;
neither carries `scripts/` or `docs/`. A plugin install is a copy of the whole repository, but
not a clone to build from. The routes, and which have
been tried in which client, are in the
[install guide](../../../docs/guides/agent-skill-discovery.md); do not restate them in a skill.

Before committing a new or materially changed skill:

1. **Packaging.** `python scripts/ai/check_skill_packaging.py` passes: the plugin manifests and
   `skills.sh.json` still point at `skills/`, and no skill holds a symlink.
2. **The zip holds the skill.** Build one into a scratch folder with
   `python scripts/ai/build_skills_zip.py --out <dir> --version test` and list it: the skill's
   folder is there with every file its `SKILL.md` links to inside the folder. Only git-tracked
   files are packed, so stage new files first.
3. **It reads without the repository.** Open the packed `SKILL.md` alone. The Needs line names
   what a reader needs; a link that leaves `skills/` is dead there, so anything the
   reader must have to plan is in the folder, and the rest is named as a repository path.
4. **Its needs are honest.** A step that runs a repository script needs the repository's files
   (plugin or clone); a step that runs `cci` or the build harness, with no stated
   alternative, needs a clone with the build toolchain. The rule is under
   [Index metadata](front-matter.md#index-metadata), and
   `python scripts/ai/propose_skill_doors.py` gives a first pass.

These are static checks. They do not show that a client discovers the installed skill; record a
client test in the install guide's verified table, not here.
