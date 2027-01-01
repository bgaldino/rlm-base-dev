# Working documents: where AI-generated analysis, notes and handoffs go

Part of the `todo-tracker` skill ([`SKILL.md`](../SKILL.md)), which owns the private repository named here. This rule
binds every agent working in this repository, with or without access to the tracker. Read it before you save an
analysis, audit, research, handoff or scratch document, or cite a private path from a tracked file.

AI-generated analysis, investigation, audit, research, handoff and scratch documents are **private working output**.
They go in `.agents/artifacts/`, a separate private git repository that this repository gitignores (with any
`.agents/artifacts*` copy). They are never committed here.

## If `.agents/artifacts/` does not exist

You are not working with the private repository. Do **not** create it, and do not put working documents anywhere
tracked. Use `$TMPDIR` for scratch, or say in your reply where the content should live. Public contributors use issues
and pull requests; maintainers with access clone it there instead ([First run](../SKILL.md#first-run-on-a-workstation)).

## Where inside it (first match wins)

A scheduled routine writes to the fixed series path the private repository's README gives it. Everything else:

1. Evidence for one todo pack → `todos/attachments/<id>/`.
2. Work for an existing topic (`ls .agents/artifacts/topics/`) → `topics/<slug>/`, and add a line to that topic's
   `README.md`.
3. Anything else, or unsure → `inbox/<yyyy-mm-dd>-<kebab-name>.md`. Do not invent a topic.

Never create a new entry at the top level of `.agents/artifacts/`, and never write under its `archive/` (frozen
history: never cite it as current behavior). The private repository's `README.md` is authoritative for its layout, and
its pre-commit hook, once enabled as that README describes, rejects misplaced files. A path that a pack or doc cites
and that no longer exists has moved: `python .agents/artifacts/tools/where.py <path>`.

## Distinction

- `docs/analysis/` holds **curated, human-intended** product analysis. Do not add agent working documents there. When
  unsure, treat a document as working output.
- Citing private paths from tracked files: cite a path under a tier (`todos/`, `topics/`, `archive/`, `memory/`,
  `inbox/`, or the routine and tool areas `reports/`, `todo-audit/`, `tools/`) or one of the private repository's own
  root files (`README.md`, `MOVED.tsv`, `.gitignore`, `.ignore`, `.githooks/`), never another top-level entry.
  `scripts/ai/check_private_refs.py` (a `pr_gate` check) fails top-level citations and, where the private clone is
  present, citations that do not resolve.
- If a generated document is tracked in the public repository, move it into the private tree under the placement above,
  `git rm` it here, and update references.

## Example

```
# ❌ public, tracked
docs/analysis/collections-ux-baseline-feature-gaps.md
# ❌ private but unfiled at the top level
.agents/artifacts/collections-ux-baseline-feature-gaps.md
# ✅
.agents/artifacts/topics/collections/collections-ux-baseline-feature-gaps.md
```
