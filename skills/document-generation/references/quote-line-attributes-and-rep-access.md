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

Several access layers apply. The seeded rep lacked the first two for the shipped proposal template
[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. The build now gives both: library access through
`create_docgen_library` and read on the two missing fields (`docs/guides/docgen-setup.md`). Check them for your own personas:

| Symptom | Cause | Fix |
|---|---|---|
| Every generation fails: "contentVersion ... user does not have access" | The rep can't read the template's `ContentDocument` | Share it with the rep, or add the rep to the library that holds it. Sharing one template's document turned three failures into three successes; the shipped-template control failed the same way until shared |
| Generation succeeds but a field prints blank, no error | No field-level security on a printed field | Grant read on every printed field in a permission set. Granting it gave full parity with the admin's output |
| `DocumentTemplate` not visible, or `DocGenRuntimeUser` can't be granted | The separately licensed DocGen set is missing | See Runtime permissions in [SKILL.md](../SKILL.md) |
| Generation reports Success but the document is empty (the template frame only), no error, while an administrator's is full | Not known. Seen before any administrator has generated from the same data mappers, and after a mapper is saved | No access fix is known for a sales rep; Omnistudio User helped a billing persona on the invoice mappers. Workaround: an administrator generates once from a template that uses the same mappers. If it is still empty after that, check the persona's reads on the source records. See [When the first document is empty](#when-the-first-document-is-empty) |

The build makes all internal users members of the template library through a public group; `docs/guides/docgen-setup.md` has the records and why.
Child row order can vary between runs of the same quote [Open: generate the same quote three times and diff the child row order].

### When the first document is empty

A persona's first document from a template that uses data mappers can come back with no values, with status
Success and no error, until an administrator has generated once from a template that uses the same mappers.

**What was seen**

- On an org where nobody had generated a document, the build's sales rep got an empty document twice in a row from the
  shipped sales proposal. An administrator's document of the same quote was full, and so was the rep's next one. The
  administrator's run did not help a second template that uses other mappers: that one stayed empty for the rep until an
  administrator had generated from it too. These were requests through the API [Measured: 2026-12-26, 264, Enterprise
  scratch build].
- The Context Service template `RLM_QuoteProposal_CS` uses no data mapper, and the rep's first document from it had its
  values (same run).
- The same happened on a second route, on a manufacturing build: the sales rep, without Omnistudio User, was signed in
  through the org's Login link and used the quote's Create Proposal button. With the mappers just saved, the manufacturing
  and the shared sales proposal were empty. After an administrator's run both were full [Measured: 2026-12-25, 264,
  Enterprise scratch build].
- Saving the mapper records, even unchanged, brings the empty document back (both builds above). Editing the Extract mapper's
  description did the same for invoice documents [Measured: 2026-11-30, 264, fresh default scratch build]. The
  administrator's run is taken to cache the mapper's definition, and the save to drop it `[inferred]`.
- One case does not fit: on a new org `RLM_QuoteProposal` and `RLM_Sales_Proposal_Document` came out empty, for an administrator
  as well, for about half an hour of runs, and were full 13 hours later with nothing changed in the repository or the org's document generation setup
  [Measured: 2026-11-26, 264, fresh scratch build]. Whether it is the same fault is not known.

**The cause is not known.** Access that was tried, each time after a mapper record had been saved:

| Access added | Persona and mappers | First document |
|---|---|---|
| Omnistudio User (`OmniStudioExecution`) with its licence | billing persona, invoice mappers, UI button | full, twice [Measured: 2026-11-30, 264, fresh default scratch build] |
| the same | sales rep, quote mappers, request through the API | **empty**, four times [Measured: 2026-12-26, 264, Enterprise scratch build] |
| the same, and a Read share on both mapper records, which the rep could then query | sales rep, quote mappers, request through the API | **empty**, one run [Measured: 2026-12-26, 264, Enterprise scratch build] |

The two personas also differ in their other permission sets and in how the document was requested, and which difference
matters is not known. A sales rep has used the button only without the set [Open: assign Omnistudio User to a sales rep, save
the mappers, then generate with the Create Proposal button].

**Workaround, not a fix:** after the build, and after any mapper is saved, an administrator generates one document from
a template of each mapper pair in use, and reads it to see that it has its values. Do the same after the mappers are
redeployed, which was not measured [Open: redeploy the mappers, then generate as the persona before an administrator does].
Whether the cache also expires by itself was not measured either, so a persona can meet the empty document again.
`RLM_QuoteProposal_CS` avoids it for quotes. If the administrator's document is empty too, follow the row "One-time blank
OmniDataTransform documents" in `docs/guides/docgen-setup.md`.

**Testing a persona:** read the document each time, not the status.

1. On a scratch org, save both mapper records unchanged: PATCH each `OmniDataTransform` with the value a field already
   has, for example `Description`. Then generate as the persona before any administrator does,
   for example with Login As and the quote's Create Proposal action. This shows whether the
   persona meets the fault; a persona that passed only after an administrator's run has not been tested for it.
2. Generate as an administrator and check that this document is full. If it is empty too, the persona's access is not the
   reason: stop, and follow the "One-time blank" row named above. Otherwise generate again as the persona. This shows the persona's own access: if the document is still
   empty or has blanks, check the persona's object and field reads on the source records. Missing Product2 and
   UnitOfMeasure reads gave an empty invoice with status Success too [Measured: 2026-11-26, 264, scratch].

## Blank paragraphs and locked sections

- A blank paragraph left by an empty or false section: [Open: tag placement and paragraph marks not measured; see the page-break
  rules in [architecture-and-tokens.md](architecture-and-tokens.md)].
- Data true-up and locked sections (`DT_` tokens, add-in edit lists and lock profiles): not measured from
  document generation on this release; the Help summary and its Open are in
  [salesforce-contracts/references/content-and-migration.md](../../salesforce-contracts/references/content-and-migration.md) → Data
  True-Up.
