# Cursor Rules for File-Pattern Injection and Testing Non-Cursor Consumption

Moved from `SKILL.md`; text unchanged except one link (the Discovery step's "constraints" now points at `SKILL.md#discovery-metadata`). How a Cursor rule points at a skill, and how to test that other tools consume it.

## Cursor Rules for File-Pattern Injection

Add a Cursor rule when all of these are true:

1. The guidance is useful exactly when editing a predictable file pattern.
2. Forgetting the guidance commonly causes review churn or unsafe changes.
3. The rule can be short and point to a canonical skill or `AGENTS.md` section.
4. Non-Cursor agents have an equivalent readable source.

Create `.cursor/rules/<topic>.mdc` with frontmatter like:

```yaml
---
description: Short reminder for the rule picker
globs:
  - path/or/glob/**/*.ext
alwaysApply: false
---
```

Then include:

- A short heading.
- 3-6 quick checks.
- A link to the canonical skill or `AGENTS.md` section.

After adding a rule:

1. Add it to the `.cursor/skills/README.md` File-Specific Rules table, which is
   the canonical list. `AGENTS.md` points at it and needs no edit.
2. Confirm it does not replace the skill; it should only route or remind.

---

## Testing Non-Cursor Consumption

Run these checks before committing a new or materially changed skill:

Run `python scripts/ai/analyze_agent_tooling.py check` first. It gates discovery
metadata, native link targets/Git modes, local navigation file targets and the
root byte ceiling alongside the existing baseline checks. Stage new symlinks
before checking their Git modes. See [scope and exclusions](../../../scripts/ai/README.md)
for link syntax and private-reference handling. Static checks complement the
client smoke tests below; they do not establish native client discovery.


1. **Discovery from repository entry points**
   - Parse the entry point's YAML frontmatter. Check that `name` matches the
     directory and that both fields meet the [constraints](SKILL.md#discovery-metadata). Read the
     description alone to confirm it identifies when to choose this skill.
   - For a **top-level skill**: confirm the generated `AGENTS.md` Skill Index lists its
     name and the router links it (`generate_skill_manifest.py --check` and the skill
     index parity check enforce both).
   - For a **sub-file**: confirm the parent `SKILL.md` describes it. That is the
     only registry — `AGENTS.md` deliberately has no second-level index, so a
     sub-file its parent omits cannot be found from any entry point. This is
     enforced: `python scripts/ai/analyze_agent_tooling.py check` fails on any
     sub-file its parent does not name.
   - Confirm `.cursor/skills/README.md` lists top-level skills.
   - Confirm both native discovery link sets match the canonical skill
     directories and resolve to them, including their supporting files.
   - Confirm `.github/copilot-instructions.md` still points agents to
     `AGENTS.md` and `.cursor/skills/*/SKILL.md`.
2. **Manifest resolution**
   - Run `python scripts/ai/skill_manifest.py --check` when the manifest changes.
   - Run `python scripts/ai/skill_manifest.py --list-skills foundations` and
     confirm the new skill appears when it is manifest-registered.
3. **Plain-file readability**
   - Open the skill with `sed -n '1,160p' .cursor/skills/<name>/SKILL.md` and
     confirm a non-Cursor agent can understand the entry conditions, DO NOT
     rules, examples, and validation checks without hidden Cursor context.
4. **Rule parity**
   - If a Cursor rule was added, confirm the rule points to the skill and the
     same guidance is available outside Cursor.
5. **Doc consistency**
   - Follow `.cursor/skills/doc-consistency/SKILL.md` before PR.

