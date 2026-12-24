# Measuring the Build Against the Plan

Read this when freezing the approved plan, recording outcomes in the ledger (step 9), or testing how well a plan or a
planner predicts a build (steps 8 and 9). Moved from [SKILL.md](../SKILL.md) unchanged; step and rule numbers are that file's.

## Reviewing a plan that will be measured

When the build also measures how well the plan predicted it (a test of this skill or
of the planner), review in three steps:
1. **Blind generation:** a fresh session with only the source, the intake answers and
   the skills writes the plan.
2. **Independent audit:** a second fresh agent checks it against the source and the
   skills, and lists the edits the build needs.
3. **Edits on a copy:** the edits go into a copy that becomes the build plan, with a
   section listing them. The blind plan is kept unchanged, for measurement.

## The verification ledger

Keep a verification ledger with [`scripts/ledger.py`](../scripts/ledger.py); its `--help`
has the commands. Run it from the plan's folder, by its full path in the Foundations clone
(`skills/implementation-planning/scripts/ledger.py`); for a private plan that folder
is in the pack's repo, since the ledger copies the plan's rows.
- **Freeze the plan at approval.** Copy it to `plan-as-approved.md` and commit the copy;
  `init --plan` reads that copy, as do the converter's plan-anchor tests. `plan.md` then
  tracks the build: revise it to as-built, with each change citing the ledger ID or
  decision it comes from, and the evidence log (section 7) holds the trail. A prior
  build ran it this way.

The ledger reads the plan's decision, rule decision record and spike tables by their
headers ([plan-template.md](../assets/plan-template.md)); every table line starts with `|`. It gives
each row:
- an **origin:** in the blind plan unchanged, edited, or added; or given to the planner
  (an intake answer, or a decision a person settled later), which doesn't count toward
  accuracy;
- an **outcome,** the latest recorded (name the gate in the evidence): `affirmed`, `modified` (held
  with different values or configuration), `refuted` (failed) or `inconclusive` (not tested).

For an edited row, the evidence also says whether the blind text would have held.
Sessions report each outcome with its evidence; the main session records it. Findings
go to the ledger and the evidence log, and into `plan.md` as as-built revisions that
cite them; never into `plan-as-approved.md`, so the predictions stay measurable. A
refuted skill claim is fixed in that skill
([knowledge-sources.md](knowledge-sources.md) → After the build).

**Score each later blind regeneration against the measured outcomes.** When the
planning skill or the domain skills change, a fresh session regenerates the plan blind
from the same source (step 8), and its accuracy is scored:
1. `ledger.py truth` writes `truth.json` beside the ledger: every measured item
   except intake and owner rows, with what the plan predicted and what the build measured.
2. A fresh judge agent, given only the regenerated plan and `truth.json`, labels every
   item by topic, since the regeneration's IDs won't match: **hit** (predicts the
   measured result), **hedged** (doesn't assert it, but routes it to a live measurement
   that would find it), **miss** (asserts what the build refuted or changed) or
   **absent** (doesn't address it). The judgments file format is in `--help`.
3. `ledger.py score <judgments.json> <label>` writes the tally to `regen-scores.md`,
   beside the measured plan's own baseline (affirmed = hit, modified or refuted = miss,
   inconclusive = hedged), and lists what is still missed or absent. Those items point
   at the next skill fixes ([knowledge-sources.md](knowledge-sources.md) → After the
   build).
