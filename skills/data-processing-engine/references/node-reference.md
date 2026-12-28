# DPE nodes: the elements of a BatchCalcJobDefinition

Read this when you write or change a definition. Parent: [SKILL.md](../SKILL.md). Source, unless a line says otherwise:
[Dev guide: meta_batchcalcjobdefinition], which also has the full list of process types. "67+" means API 67.0 or later.
For a `ContextService` definition the org takes values that the dev guide's tables do not list, or call reserved: storage type
`Json`, a writeback's `groupBy`, `fileSource` `ContextInstance`, the parameter type `ContextInstanceIdentifier` and a data
source `subtype` [Measured: 2026-12-27, 264, Enterprise scratch org].

## Definition

One element per node, plus the elements below. Keep elements of one type together: a deploy refuses a
file that comes back to a type, with "Element datasources is duplicated at this location"
[Measured: 2026-12-27, 264, Enterprise scratch org].

| Element | Values |
|---|---|
| `label`, `description`, `isTemplate` | |
| `status` | `Active`, `Inactive` |
| `processType` | What the definition is for, such as `DataProcessingEngine` (general) or `ContextService` (67+). It decides which custom nodes are offered |
| `definitionRunMode` | `Batch`, `OnDemand` |
| `executionPlatformType` | `CORE`, `CRMA`, `CDP` (Data 360); 59+. See [execution-platforms.md](execution-platforms.md) |
| `executionPlatformObjectType` | `None`, `DataLakeObject`, `DataModelObject`, `CalculatedInsightsObject`; 65+ |
| `dataSpaceApiName` | The Data 360 data space; 60+ |
| `doesGenAllFailedRecords` | `true` puts every failed record in the error file, not only the first; 65+ |
| `currencyConversion`, `targetCurrencyIsoCode` | 67+ |
| `parameters` | The input variables: `name`, `label`, `dataType`, `defaultValue`, `isMultiValue` |

## Nodes

Every node has a `name`, a `label` and an optional `description`. Another node refers to it by `name`.

| Element | Reads | Main fields |
|---|---|---|
| `datasources` | an object, file or context | `type`, `sourceName`, `fields` (`name`, `alias`, `dataType`, `isPrimaryKey`). Only the listed fields exist downstream |
| `filters` | `sourceName` | `criteria` (`sequence`, `sourceFieldName`, `operator`, and `value` or `inputVariable`), `filterCondition` such as `1 AND (2 OR 3)`. With `isDynamicFilter`, `filterParameterName` supplies the filter at run time |
| `joins` | `primarySourceName`, `secondarySourceName` | `type`, `joinKeys` (`primarySourceFieldName`, `secondarySourceFieldName`), `fields` (`sourceName`, `sourceFieldName`, `alias`) |
| `appends` | `sources` | `isDisjointedSchema` when the sources do not have the same fields |
| `transforms` | `sourceName` | `transformationType`, then `expressionFields` (`alias`, `dataType`, `expression`, `length`, `decimalPlaces`) or `droppedFields`; `partitionBy` and `orderBy` for a relative one |
| `aggregates` | `sourceName` | `groupBy` (repeat it for several fields), `fields` (`aggregateFunction`, `sourceFieldName`, `alias`) |
| `hierarchyPaths` | `sourceName` | `selfFieldName`, `parentFieldName`, `hierarchyFieldName`, `isSelfFieldValueIncluded` |
| `forecasts` | `sourceName` | 58+; CRM Analytics only |
| `customNodes` | `sources` | 57+; shipped by a product for its process type |
| `writebacks` | `sourceName` | `storageType`, `targetObjectName`, `operationType`, `fields` (`sourceFieldName`, `targetFieldName`), `writebackSequence` |
| `atomicWritebacks` | writebacks | The composite writeback; 62+. `writebackObjectRelationships`, each with the parent's and the child's `WritebackObjectName` and `WritebackObjectField` |

## Allowed values

- **Data source `type`**: `StandardObject`, `CRMObject`, `CSV`, `Analytics`, `DataLakeObject`, `DataModelObject`,
  `CalculatedInsightsObject`, `Context` (67+).
- **Field `dataType`**: `Text`, `Numeric`, `Date`, `DateTime`, `MultiValue`, `Boolean` (65+).
- **Filter `operator`**: `Equals`, `NotEquals`, `GreaterThan`, `GreaterThanOrEqual`, `LessThan`, `LessThanOrEqual`,
  `StartsWith`, `EndsWith`, `Contains`, `DoesNotContain`, `IsNull`, `IsNotNull`, `In`, `NotIn`.
- **Join `type`**: `LeftOuter`, `RightOuter`, `Inner`, `Outer`, `Lookup`. A join takes up to five keys of the same
  type; null keys do not match [Help: ind.dpe_join].
- **`aggregateFunction`**: `Sum`, `Count`, `Unique` (a distinct count), `Min`, `Max`, `Avg`, `Std`, `Stdp`, `Var`,
  `VarP`. On-demand runs refuse the last four [Help: ind.dpe_on_demand_nodes].
- **`transformationType`**: `Expression`, `ComputeRelative` (over a partition), `Slice` (drops fields). The dev guide's
  table calls the element `transformType`; a retrieved file has `transformationType`.
- **Writeback `storageType`**: `sObject`, `Analytics`, `DataLakeObject`, and `Json` for a context transformation.
  `operationType`: `Insert`, `Update`, `Upsert` (with `externalIdFieldName`), `Delete`, `Overwrite` (data lake only).

## Formulas

Refer to a field as `{Alias}`. A `Numeric` result needs `length` and `decimalPlaces`; a `Text` one takes only `length`.

- Usual functions: `ABS`, `ROUND`, `IF`, `CASE`, `ISBLANK`, `BLANKVALUE`, `CONCAT`, `SUBSTR`, `UPPER`, `TRIM`, `TEXT`,
  `DATEDIFF`, `ADDDAYS`.
- `FORMATDATETIME` is in the Help list for document transformations [Help: ind.sf_docgen_ctxtransform_reference], but a
  deploy refuses it [Measured: 2026-12-27, 264, Enterprise scratch org].
- `SUBSTR` counts from zero in a context transformation (`OnDemand`, `CORE`): of `abcdef`, `(0,3)` gives `abc` and `(1,3)`
  gives `bcd` [Measured: 2026-12-27, 264, Enterprise scratch org]. Help says that the first character is position 1, for
  CRM Analytics and Data 360 [Help: ind.dpe_formula]; those were not measured. Test it on the runtime you use.
- An aggregate over no rows is null after a `LeftOuter` join: write `BLANKVALUE({Total}, 0)` to get a zero.
