# Pricing Procedures: How a Custom Element Is Encoded

> Sub-file of `skills/pricing-procedures/SKILL.md`. Release 264 / API v68.0. Source tags are defined there.

Most pricing elements are `stepType: BusinessKnowledgeModel` steps with an `actionType`
and a flat list of `customElement.parameters` (`customElement` is the nested payload, not
the step type). Each parameter has a `name`, a `type`
(`Literal` = a fixed value, `Parameter` = a context tag or variable, `Formula`,
`Lookup`, `PickList`), a `value`, and `input`/`output` flags [Dev guide, Repo]. Repeating
structures differ per element, so copy the element file's shape [Repo]:

- Aggregate Price: zero-based `section-0-…` with a hyphenated `section-count`, and
  `condition-0-…` with `where-condition-count`.
- Most others (Assignment, Map Line Item and the lookup elements): camel-case `sectionCount`.
- Map Line Item and Assignment read one-based `sectionJsonString1`, `2`, … until the
  first missing number, so a gap silently drops every later part; `sectionCount` does not
  drive that read [Platform behaviour, traced].
- Formula-Based Pricing counts its formulas in `formulaSectionCount`.

Keep counts and indexes consistent anyway. List Group and List Operation are step types
with no custom-element parameters [Repo].

The parameter **names** are what the element files document. The step envelope
(`name`, `label`, `sequenceNumber`, `parentStep`, `shouldExposeConditionDetails`, …) and
how to round-trip it are expression-sets territory.
