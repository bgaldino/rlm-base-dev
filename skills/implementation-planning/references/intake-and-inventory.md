# Intake, Source Inventory and Contradictions in the Source

Read this when running intake (step 1), when inventorying a source (step 2), when the source seems to contradict
itself, or when it gives lifecycle examples to replay. Moved from [SKILL.md](../SKILL.md) unchanged; step and rule numbers are that file's.

## 1. Intake

Ask these, one at a time, and record each answer as a decision with its date. Skip any
the request already answers, and say what you assumed instead.

| Question | Why it matters |
|---|---|
| What is the build for (demo, customer proof, benchmark, product extension)? | Sets "done": reproducing worked examples, a walkthrough, or a shipped feature |
| Where does it live (private pack first, public repo behind a flag, or both)? | Sets data handling and the promotion phase |
| What is in scope beyond catalog and standard pricing? | Cost and margin, negotiation and approvals, lifecycle changes and renewal, billing, usage and rating, order fulfillment, contracts and documents, policies not yet in force. A source that states billing per line (a cadence, a milestone, an in-advance or in-arrears term) brings billing into scope even when the answer here didn't name it |
| Is the source read once, or kept in sync? | Read once means one extraction with a parity check; kept in sync adds a generator to maintain |
| What runtime surface? | The standard Transaction Line Editor and configurator, or custom UI |
| How are quantities derived, and may a rep override them? | Rule-owned sizing or editable defaults (`constraint-models` → `quantities-from-attributes.md`), and the amendment path. A source can say both in different places |
| How should the work be split? | One session, sequential sessions, or parallel sessions each with its own org |
| What matters more: accuracy of the model or polish of the experience? | Decides where the effort and the live verification go |
| Who answers questions about what the source *means*? | The person who owns the source (a pricing team, a product manager), not always the person asking for the build. Some inconsistencies only they can settle |

## 2. Inventory the source

- **Workbook:** use a reader that returns formulas *and* cached values (for example
  `openpyxl` loaded twice, with `data_only=False` and `data_only=True`). List:
    - every tab, named range, data validation, merged range and long note;
    - hidden state: hidden sheets, rows and columns, cell comments, conditional
      formatting, and external links;
    - cell fills and fonts that a legend defines (input, calculated, needs attention).
      A legend is often plain fill color, which a values-and-formulas read misses; it
      tells an input cell from a calculated one.

  Read rules by named range rather than cell address where the workbook defines one.
- **Web store:** pages are usually rendered by JavaScript, so capture with a browser.
  For each product, record options, prices, option deltas, "not available with"
  states and images, with the capture date.
- **Document (PRD or RFP):** list every priced item, rule and example, citing page
  and section.
- Record the source's identity in the plan: file name, revision, date and a checksum,
  or capture dates.
- **Number the rules.** A rule is one behavior the source states and that can be
  tested on its own: a sizing rule, a discount program, a policy, an approval trigger,
  a change type. Use the source's own IDs where it has them; otherwise give each one
  an ID. The register goes in the plan's section 3.0
  ([plan-template.md](../assets/plan-template.md)). The mapping, the rule decision record and the
  golden tests all refer to these IDs, so the counts agree.

## When the source contradicts itself

**DO NOT** call something in the source an inconsistency until you have read the
source's own notes on it. A label that looks contradictory may be defined elsewhere,
for example a policy whose status a note defines as approved but not yet in the
calculator. Real inconsistencies become decisions, not silent choices. When a note
states a rule and a formula breaks it, recommend the stated rule, and keep the
formula's cached values only to check the extraction. When a stated rule breaks a
worked example's stated outcome, follow a resolution the source states itself (a note
on the example). Otherwise look for a reading that keeps both (a narrower scope, or a
data choice such as a line the rule never touches) and recommend it, with the literal
reading as the alternative; if more than one reading keeps both, recommend the one that
also keeps the examples' stated reasons; if none keeps both, recommend the stated rule.
Unless the source resolves it, list the recommended reading and the literal reading with their
numbers and the examples the literal reading breaks, and put the choice to the source's owner; don't adopt either
reading before the owner answers.

## Lifecycle examples as a dated sequence

**DO NOT** assume a source's lifecycle examples can run in the order it lists them. Replay them as
a dated sequence first. Whether a change dated before an existing later change is refused is open:
a traced gate (the amend-before-amend capability) predicts a refusal, but one quote-stage check,
on an org whose capability state is unknown and with nothing ordered, didn't reproduce it
(`asset-lifecycle-changes` → `verification.md`, Open), so an example that depends on it is a live
check. On a ramped asset it's refused either way (traced, and measured with a future renewal):
that case is a decision.
