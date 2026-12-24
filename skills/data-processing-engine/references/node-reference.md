# DPE node reference — BatchCalcJobDefinition elements

Parent: [SKILL.md](../SKILL.md). Condensed from the repo's own definition and a retrieved platform
definition; the field-by-field type reference is
`docs/salesforce/264/dev-guide-industries/articles/meta_batchcalcjobdefinition.htm.md` (its field tables did
not survive capture: read the live page for allowed values). Wiring is always by node `name`.

## Document shape

`<BatchCalcJobDefinition xmlns="http://soap.sforce.com/2006/04/metadata">` holds repeated top-level
elements, one per node, plus `<processType>`, `<status>` (`Active` | `Inactive`), `<dataSpaceApiName>default`,
and `<isTemplate>`. Every node has `<name>` (API name, spaceless), `<label>` and optional `<description>`.
[Repo: unpackaged/post_quantumbit/batchCalcJobDefinitions/RLM_Import_Quote_Lines_With_Multi_Currency_Billing.batchCalcJobDefinition-meta.xml]

| Element | Reads | What it does |
|---------|-------|--------------|
| `datasources` | nothing | `<type>` `StandardObject`, `CSV` or (Context Service) context; `<sourceName>` the sObject or definition; `<fields>` each `{name, alias, dataType, isPrimaryKey}`. Only listed fields exist downstream |
| `filters` | one `<sourceName>` | `<criteria>` rows `{sourceFieldName, operator, value | inputVariable, sequence}` combined by `<filterCondition>` (e.g. `1 AND 2`); `<isDynamicFilter>` |
| `transforms` | one `<sourceName>` | `<transformationType>Expression` with `<expressionFields>` each `{alias, dataType, decimalPlaces, length, expression}`; expressions reference `{Alias}` and use the functions below. Appends computed columns |
| `joins` | `<primarySourceName>`, `<secondarySourceName>` | `<joinKeys>` `{primarySourceFieldName, secondarySourceFieldName}`; `<fields>` pick output columns `{alias, sourceFieldName, sourceName}` from either side. Name a column twice with different aliases to keep both |
| `appends` | `<sources>` (repeated) | stacks datasets with the same shape; `<isDisjointedSchema>` |
| `aggregates` | one `<sourceName>` | `<groupBy>` (repeated; Text, Date, Date/Time only) and `<fields>` `{aggregateFunction, sourceFieldName, alias}`. Functions: Unique (distinct count), Count, Sum, Min, Max, Avg, Std, Stdp, Var, VarP. The Repo's usage definition uses Max and Sum. [Help: ind.dpe_group_aggregate] |
| `writebacks` | one `<sourceName>` | `<storageType>` `sObject` with `<targetObjectName>`, `<operationType>` (Insert, ...), `<fields>` `{sourceFieldName, targetFieldName}`, `<writebackSequence>`, `<writebackRecordMaxLimit>`; or JSON (Context Service: `context-service-transforms.md`) |

Run-time inputs are `inputVariable` names a filter or data source refers to; the action's GET lists them.

## Formula functions

Arithmetic `+ - * / ABS ROUND`; logic `AND OR`; comparison `> < <= >= ==`; conditional `IF CASE ISBLANK
BLANKVALUE`; string `CONCAT SUBSTR UPPER TRIM`; date `FORMATDATETIME DATEDIFF ADDDAYS`; window `ROWNUMBER
RANK SUM LAG`. [Help: ind.sf_docgen_ctxtransform_reference] Seen in the repo: `IF(ISBLANK({X} ),1,0)`.
[Open: whether a formula can reference a text field with an apostrophe or a picklist label; settle by a deploy]

## Limits worth remembering

- On-demand runs: 25 nodes, 10 s sync / 60 s async, 50,000 input records, 14 MB JSON, 10,000 writeback
  records. [Help: ind.dpe_on_demand_limits]
- A context data source rejects forecasting and statistical functions (Std, Var and kin). [Help: ind.dpe_configure_ctx_datasources]
- Aliases drop double underscores (`Foo__c` becomes `Foo_c`). [Help: ind.dpe_configure_ctx_datasources]
- Group-by fields: Text, Date or Date/Time. [Help: ind.dpe_group_aggregate]
