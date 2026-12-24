# Attributes and display order: measured behavior (264)

> Sub-file of [`SKILL.md`](../SKILL.md). `[M]` = `[Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`.
> Extends [`attributes-and-classifications.md`](attributes-and-classifications.md).

## Values and limits

- `DefaultValue` is limited to 255 characters on `ProductAttributeDefinition`,
  `ProductClassificationAttr` and `AttributeDefinition`. For longer values add a custom Long Text
  Area field. [M]
- Number attributes store whole values as `x.0` at record save, independent of Price Impacting; the
  Summary and a focused input reopen as `12.0`. A Number-type picklist stores whole values the same
  way. Workaround: a Text attribute, at the cost of numeric comparison and numeric validation. [M]
- A `ProductAttributeDefinition` needs a classification attribute; create a `ProductClassification`
  first. [M]

## Replace and migrate

An attribute assignment's `AttributeDefinitionId` cannot be repointed (delete and recreate to change which attribute it carries) [M]. `AttributeCategoryId` is create-only too; a classification attribute's overrides such as `AttributeNameOverride` and `IsRequired` update in place (both in [`attributes-and-classifications.md`](attributes-and-classifications.md#loading-attributes)). Conditions can be repointed, `Code` is the stable key, and a
picklist's `DataType` is editable only in Draft. [M]

## Picklist exclusions

Exclusions are a deny list read from one row (the `ProductAttributeDefinition`, otherwise the
`ProductClassificationAttr`) with no parent merge. A new PAD copies the PCA's rows. Draft values
show at runtime. A new picklist value is therefore visible everywhere until it is added to the deny
list. The textarea reference for exclusions is stale. [M]

## Display order and labels

- Reorder Attribute Categories is a classification quick action. `CategorySequence` must be unique.
  The configurator honours it; the line editor side panel does not (alphabetical by definition
  name). [M]
- Side panel labels: a product-level Name Override beats the classification's. The panel needs
  `QuoteLineItemAttribute` rows. [M]
- Attribute columns in the configurator work up to 8 or 12, and inline attributes honour `IsReadOnly`
  and CML `disable`. [M]
- Inline attributes need `ConfigureDuringSale = Allowed` and are read-only while the option is
  unselected. Configurator render rules also cover Add/Select, Display Clone Option and Compact
  Mode. [M]
- The Add Components picker columns come from the `Bundled_Products_List_View` list view; edit it by
  Metadata API. A filter plus a search term behaves unexpectedly. [M]
