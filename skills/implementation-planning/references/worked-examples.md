# Worked Examples: a Pricing Workbook and a Web Store

Read this when planning from a workbook or a public store and you want to see the inventory, mapping, knowledge sources
and golden tests for one source of each kind. Moved from [SKILL.md](../SKILL.md#examples) unchanged.

**Example 1 — a pricing workbook.** A price list tab, a tab of bundles with their
options, a tab of discount tiers, and a calculator tab that prices a sample order.
- **Inventory:** each tab's named ranges and formulas. The calculator's cached totals
  become golden values once the parity check recomputes them.
- **Mapping:** bundles → configurable bundles with component groups; options →
  attributes or components; tiers → volume and tier discounts.
- **Knowledge sources:** run the sweep for each area and decide from what it finds:
    - An area a skill documents with measurements is **Repo**, unless a live trigger
      applies to one of its rules.
    - An area where only the Help or developer guide documents the mechanism its rules
      need is **Snapshot**, and a skill gap.
    - A rule that a skill's measured defect, or a measured contradiction of the docs,
      touches in the shape it was measured in is **Live (b)**; in another shape it follows
      [prediction-checks.md](prediction-checks.md) check 1. The area row only summarizes its rules.

  Don't carry a decision over from another plan or release; sweep again.
- **Golden tests:** the calculator's lines and totals, and every tier boundary
  (derived from the tier table).

**Example 2 — a public web store.** Configurable products with option deltas, presets,
service plans and trade-in credits.
- **Mapping:** one configurable root per model plus a root per preset; options as
  attributes with attribute-based price; service plans as bundle components with
  their own selling models, unless a plan must be renewed alone, or is required or evergreen
  and must be canceled alone. A component alone is refused (an optional Term Defined one can be
  canceled inside a bundle amendment; `asset-lifecycle-changes` Quick Rule 3), and a one-time root
  renewed to quantity 0 (Quick Rule 5), so a renewable plan under a one-time device
  root is its own line. Option exclusions and dependencies as CML.
- **Source handling:** captured with a browser; an independent re-capture of a sample
  verifies it.
- **Golden tests:** every preset price and a sample of custom configurations, plus an
  allowed-and-disallowed option matrix checked through the configure API with rules on.
