# Intro: the skills library (Amsterdam 60 min, Paris 30 min)

[Workshop index](README.md) · [Prep page](../partner-workshop-prep.md) · [Outcome guide](../outcome-guide.md) · [Skill catalog](../../../.cursor/skills/README.md)

**Goal:** by the end of this session you can say what the skills library is, what it is
for and what it is not, who it is written for, which setup suits you, and
how to read a skill well enough to judge an answer built on one. The labs assume this.

**Needs:** nothing installed. This session is a talk and a facilitator demo; follow the
links in a browser (`knowledge`).

| Amsterdam | Paris | Block |
|---|---|---|
| 0–5 | 0–3 | Why a library: an agent without Revenue Cloud context |
| 5–12 | 3–7 | What it is: the parts and where they live |
| 12–17 | 7–10 | What it does and does not do |
| 17–22 | 10–12 | Who it is for |
| 22–25 | 12–15 | Four setups, and what each can do |
| 25–45 | 15–27 | Demo A (facilitator): select a skill, plan a fixture, verify a record |
| 45–60 | 27–30 | Questions and lab preview |

Demo B (catalog to configurator) runs as Lab 2.4 in both cities.

## 1. Why a library

A general-purpose AI assistant knows Salesforce in outline. On Revenue Cloud it guesses:
object names that do not exist, a pricing procedure by its default name instead of
the one the org runs, a refresh that "should" have happened. The answer reads well and
is wrong in ways you only find in the org.

A skill is a plain-markdown guide that gives the assistant the missing context: which
objects, APIs and rules apply, in what order, what to check afterwards, and what not to
touch. The org stays the evidence. The skill makes the assistant's first answer closer
to right and tells you how to prove it.

## 2. What it is

| Part | Where | What it is for |
|---|---|---|
| Skills (52 at this release) | `.cursor/skills/<name>/SKILL.md` and linked sub-files | One task area each: pricing setup, decision tables, ramped quotes, DRO plans, implementation planning, and so on |
| Skill catalog (router) | `.cursor/skills/README.md` | "I need to…" → skill. The agent's index |
| Outcome guide | `docs/guides/outcome-guide.md` | The people's index: start from the result you want |
| Example prompts | `docs/guides/example-prompts.md` | Starters with the four-part shape (outcome, skill, scope, proof) |
| Project rules | `AGENTS.md` | Safety rules every agent reads first |
| What the skills point at | `datasets/`, `force-app/`, `scripts/`, `docs/` | The data plans, metadata, scripts and Help snapshots the skills cite. An agent that has these files (a plugin install or a clone) answers better than one given a pasted file |

The `.cursor` folder name is historical. The skills are plain Markdown and work with
any assistant that can read text. `.claude/skills/` and `.agents/skills/` are links to
the same files, so coding agents find them natively in a clone.

### Anatomy of a skill (show the decision-tables skill)

Open [decision-tables/SKILL.md](../../../.cursor/skills/decision-tables/SKILL.md)
and its linked [discovery.md](../../../.cursor/skills/decision-tables/discovery.md).

1. **Front matter `description`.** How an agent decides the skill applies. Read it first.
2. **Quick Rules.** The few rules that prevent most mistakes ("refresh after any
   catalog, pricing, rate or contract change; the refresh returns before the tables are
   fresh").
3. **DO NOT.** Actions the skill forbids. An assistant that proposes one has ignored the
   skill.
4. **Entry conditions.** What must be true before you start.
5. **Body and sub-files.** Procedures, platform facts, worked examples.
6. **Validation checks.** How to prove it worked: a query, a UI check, a script.

**Claim tags.** Skills that describe product behaviour mark where each statement comes
from: `[Help: …]`, `[Repo: …]`, `[Measured: …]`, `[Platform behaviour, traced]`,
`[inferred]`. Ask your assistant to keep the tags. `[inferred]` is a hypothesis until
the org confirms it.

## 3. What it does and does not do

| It does | It does not |
|---|---|
| Name the decisions, their options and their consequences | Make the commercial decision for you |
| Give the order to do things in and what each step depends on | Replace a live check. A pre-GA release can differ from its Help text, and the org wins |
| Say how to verify each step | Prove behaviour it has not measured. It says "not measured" instead |
| Point at where the repository already ships the pattern (data plans, flows, templates) | Carry your project's values. Examples use QuantumBit sample data |
| Cover one release per branch (see the README's branch information) | Apply unchanged to another release. Check the release before you trust a detail |
| Keep an agent inside safety rules (`AGENTS.md`, each skill's DO NOT) | Make an agent safe on its own. You still read every command before it runs, and you ask for read-only first |
| Work as plain text in any assistant | Give a full answer from one pasted file. Skills link to sub-files and data; paste what the assistant asks for, or install the skills in a coding agent, which then finds the sub-files itself |

It is also not a replacement for Salesforce Help, Trailhead or product training, and it
holds no customer data. Your facilitator will say how the library is supported and
where to report a gap.

## 4. Who it is for

| You are | Typical use | Start with |
|---|---|---|
| Solution architect or functional consultant | Learn a feature, plan from a customer's source, check a design against the platform | Outcome guide, implementation-planning, product-catalog-modeling, pricing-setup |
| Developer or technical architect | Build with a coding agent: data plans, procedures, Apex, LWC, APIs | rlm-business-apis, sfdmu-data-plans, expression-sets, apex-authoring |
| Admin or support (day 2) | Keep a built org healthy: stale lookups, index, approvals, billing runs | decision-tables, troubleshooting, billing-operations, headless-org-operations |
| Presales or SE | Prepare and run demos on a QuantumBit org | qb-demo-script, txn-data-harness, ramped-quotes |
| Trainer or enablement lead | Re-run these labs with your teams | This workshop, example prompts, outcome guide |
| Contributor | Fix a gap you found | skill-authoring, CONTRIBUTING.md |

## 5. Four setups, and what each can do

Every skill says under its title what it needs. There are four setups, each with a short
label. The [discovery guide](../agent-skill-discovery.md) has the install routes; the
[`setup-tiers`](../../../.cursor/skills/setup-tiers/SKILL.md) skill tells you which setups you have.

| Setup | You need | Good for | Limits |
|---|---|---|---|
| **The skill files only** (`knowledge`) | Either a browser, GitHub access and a chat assistant your employer allows, pasting skills; or a coding agent (Claude Code, Cursor, Codex, Copilot) with the skills installed. No clone | Every lab: ask with a skill, then verify in the org UI. Reading and planning with a skill whose Needs line asks for nothing more | The assistant cannot see your org. Pasting gives partial context: paste linked files when asked. A zip or installer install has the skills only: the data plans, scripts and Help snapshot they cite are read on GitHub |
| **A Salesforce MCP Server connector on a prepared org** (`mcp`) | The connector, set up for that org ([how](../../../.cursor/skills/mcp-integration/salesforce-mcp-server.md)) | Not used in these labs. Measured so far: two catalog reads that matched the `sf` CLI, and one record create ([the record](../../../.cursor/skills/mcp-integration/mcp-door.md)) | No lab or skill is verified through it. Do not plan a lab around it |
| **The Salesforce CLI, a signed-in org and the repository's files** (`workstation`) | The Salesforce CLI signed in to your training org (only the `sf org login web` step of [org operations](../org-operations.md#use-an-org-spun-from-a-trialforce-template)), Python, and the repository's files from a plugin install or a clone | The connected-agent path: the agent runs the labs' queries and the harness fixtures a lab offers | The plugin, tried in Claude Code and the Codex CLI, is the only no-clone route to the repository's files; on another agent, use a clone. Read every command before it runs |
| **A clone with the build toolchain** (`build`) | A clone, the toolchain in the `toolchain` skill ([local installation](../local-installation.md)) and a Dev Hub | Building orgs from scratch, facilitator fixtures, contributing | Not needed by attendees at this workshop |

**The Docker image** is a way to get the Salesforce CLI, CumulusCI and the skills without
installing them ([Docker path](docker-path-for-windows.md)): connect your training org, run
the labs' queries and read-only checks such as decision-table freshness. You need Docker Desktop (on
Windows, with WSL2) and the published image, pulled before the workshop (about 1 GB, 5+
minutes). Name your org on every `sf` command (`-o <alias>`). The bundled agent needs your
own Anthropic API key. On Windows, run plain `docker` commands in PowerShell (the `rlm`
launcher is a bash script). Browser login from the container is not yet verified on any
OS, so treat the Docker route as optional until your facilitator confirms it.

**If you clone on Windows,** clone inside WSL: a native Windows clone or GitHub's
"Download ZIP" of the repository turns the skill links into plain text files.

Every lab works with the skill files only. The other setups add depth; the facilitator
demonstrates the connected-agent path from the front. No approved assistant? Pair with a neighbour or
write the prediction from those files and compare it with the facilitator’s example.
Read only unless the exercise names a write; run one SOQL statement at a time.

Day 2's Planning I and II plan with the skill files, and set up their folder with a script
run from a clone ([planning setup](planning-setup.md)).

## 6. Demo A

The facilitator shows the same outcome twice: prepare a quote for a seller to
check, without creating an order. Start with one natural-language goal, let the
agent find the right skill, and ask what evidence will prove the result. With the
connected agent, show the [quote-only harness plan](README.md#plan-and-run-a-harness-fixture),
point out the exact scope, approve it and open the manifest's quote ID in Salesforce.
With browser/UI, paste the named skill and its relevant sub-file, then show where
to enter the same quote and read the same SKU, quantity and unit price. If time is
short, use a previously verified fixture from the assigned training org and label
it as a prepared example.

Ask the room to spot one claim each from the skill and the live org. A manifest is a
record locator and checkpoint, not proof the desired pricing or approval ran.
**Do not turn this demo into Lab 3 early:** no submission, orders or invoices.

## Check yourself

1. Name two things a skill gives you that the org cannot, and one thing only the org
   can give you.
2. Your assistant answers without any claim tags. What do you ask next?
3. You paste `pricing-setup/SKILL.md` and the answer cites a file you did not paste.
   What does that tell you?
