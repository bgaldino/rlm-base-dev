# Quote Documents: Line Attributes, Line Order and Rep Access

Read this when a quote document must print the attributes a rep chose in the configurator, when its
lines must print in the line editor's order, or when a sales rep's generation fails or prints blanks while an admin's works. Parent:
[document-generation](../SKILL.md). Mapper mechanics: [data-mapper-authoring.md](data-mapper-authoring.md) and
`../../odt-authoring/SKILL.md`.

## Print selected attributes on a quote line

`QuoteLineItemAttribute` (QLIA) is a virtual object over the attribute value store, controlled by its parent quote. It is queryable
but not customizable or Apex-triggerable, so nothing can stamp values onto the line with a trigger or record-triggered flow
[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build; fields `AttributeName`, `AttributeValue`,
`AttributePicklistValueId`, `QuoteLineItemId`, `IsPriceImpacting`]. A DocGen extract can still read it. The recipe, built as a copy of the
shipped quote proposal extract and run for an admin, a rep (three runs) and a 200-line quote with zero mismatches
[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]:

1. **Extract:** add an object query on `QuoteLineItemAttribute` filtered on the direct `QuoteLineItemId` under the line node, and a second
   under bundle child lines. Filtering on the direct field avoids the 2,000-row limit that applies to queries filtered through a parent
   relationship such as `QuoteLineItem.QuoteId` [Help: `ind.qocal_limitations_for_using_quote_and_order_capture`]
   [inferred for QLIA; Open: run the extract on a quote with more than 2,000 attribute rows].
2. **Picklist labels:** `AttributeValue` holds the code. Add an FK object query on `AttributePicklistValue` (`Id` = the attribute's
   `AttributePicklistValueId`) for `DisplayValue`. Relationship traversal on the virtual QLIA inside a field mapping returned nothing; the FK
   query works.
3. **Map and pass through:** map `AttributeName`, `AttributeValue` and `DisplayValue`, and pass them through the Transform.
4. **Template:** loop them under each line, and under each child line, with distinct loop keys so mustache scopes do not leak between the
   line and child loops.
5. **Shapes:** a single child comes back as an object, not an array; mustache still renders it. A child with no attributes prints none.
6. **Names:** ODT names must be alphanumeric (a name with underscores failed the deploy).

Limits: two-level nested SOQL (Quote to line to QLIA) fails because QLIA is treated as an external object, so use the object-query
hierarchy above, not nested SOQL [Open: not re-run; run a nested Quote > line > QLIA query through the extract preview to confirm]. A Context Service template can't print attributes until its context has an attribute node and QLIA
mapping; the shipped `RLM_QuoteDocGenContext` has only Quote and line nodes [Repo: `datasets/context_plans/DocGen/contexts/quote_docgen.json`].
Copying attributes onto a line field with Apex is possible but any `QuoteLineItem` update outside the line editors invalidates pricing:
an API update of a line's `Description` set the quote's `ValidationResult` to `TransactionIncomplete` [Measured: same].
[Open: whether generation consumes a DocGen entitlement, and the UI Generate Document action; generation was driven through
`DocumentGenerationProcess` records.]

## Print lines in Sort Order

This build's quote templates, the extract-based one and the Context Service one, did not print lines in their Sort Order. A custom
extract template did, and the same template without the sort printed them in record Id order [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]:

1. In the Extract, give the `QuoteLineGroup` and the `QuoteLineItem` object queries an `ORDER BY` row on `SortOrder`
   ([filter operators](extract-engine-reference.md#filteroperator-values)).
2. Pass both through the Transform unchanged.

Fill Sort Order on every line first, in the line editor or with a before-save flow on line create; after an API update of the
lines, reprice before ordering, since that edit can leave the quote `TransactionIncomplete` (see the limits above). A line created without one stayed blank, a line added later got the quote's highest
value plus one, and a reprice changed none of them (same run). A blank value is expected to print first. [inferred]
`OrderItem` has no `SortOrder` field; Create Order wrote the quote line's value to `OrderItem.LineNumber` (same run).

## A rep can't generate, or prints blanks

Several access layers apply. The shipped seeded rep lacks the first two for the shipped proposal template
[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]:

| Symptom | Cause | Fix |
|---|---|---|
| Every generation fails: "contentVersion ... user does not have access" | The rep can't read the template's `ContentDocument` | Share it with the rep, or add the rep to the library that holds it. Sharing one template's document turned three failures into three successes; the shipped-template control failed the same way until shared |
| Generation succeeds but a field prints blank, no error | No field-level security on a printed field | Grant read on every printed field in a permission set. Granting it gave full parity with the admin's output |
| `DocumentTemplate` not visible, or `DocGenRuntimeUser` can't be granted | The separately licensed DocGen set is missing | See Runtime permissions in [SKILL.md](../SKILL.md) |
| Generation reports Success but the PDF is empty (the template frame only), no error | The data mapper's definition was not cached, and the user can't read `OmniDataTransform` and `OmniDataTransformItem` (no Omnistudio runtime access) [Measured: 2026-11-30, 264, fresh default scratch build] | Assign the Omnistudio User permission set (`OmniStudioExecution`) and its licence. See the cold-cache note below |

Cold data-mapper cache [Measured: 2026-11-30, 264, fresh default scratch build]. When a data mapper's
definition is not cached, server-side generation loads `OmniDataTransform` and `OmniDataTransformItem` as the
generating user. A user without Omnistudio runtime access then gets a Success with an empty PDF instead of an
error. Any earlier run by a user who can read those objects, such as an admin, warms the cache and hides the
gap. Editing the data mapper record drops the cache. To test a persona's access, edit the data mapper record
and generate as the persona before any admin run. A persona that passed on a warm cache has not been tested.

Which library membership a persona should hold is [Open: add the rep to the library holding the template, then generate as that rep and confirm no content-access error].
Child row order can vary between runs of the same quote [Open: generate the same quote three times and diff the child row order].

## Blank paragraphs and locked sections

- A blank paragraph left by an empty or false section: [Open: tag placement and paragraph marks not measured; see the page-break
  rules in [architecture-and-tokens.md](architecture-and-tokens.md)].
- Data true-up and locked sections (`DT_` tokens, add-in edit lists and lock profiles): not measured from
  document generation on this release; the Help summary and its Open are in
  [salesforce-contracts/references/content-and-migration.md](../../salesforce-contracts/references/content-and-migration.md) → Data
  True-Up.
