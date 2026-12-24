# Discovery queries

Read before modeling on top of an existing catalog, or when comparing an org with a plan. Read-only. Moved from [SKILL.md](../SKILL.md) unchanged.

Find what exists before you model on top of it. Use `--target-org <sf_alias_or_username>`
(an `sf` alias, not a CCI alias; see `AGENTS.md`).

```bash
# Products by modeling shape: Type x ConfigureDuringSale, with lifecycle flags
sf data query --target-org <sf_alias> -q "SELECT Type, ConfigureDuringSale, IsAssetizable, IsSoldOnlyWithOtherProds, COUNT(Id) n FROM Product2 WHERE IsActive = true GROUP BY Type, ConfigureDuringSale, IsAssetizable, IsSoldOnlyWithOtherProds"
# Classification tree and the attributes each level carries
sf data query --target-org <sf_alias> -q "SELECT Code, Name, Status, ParentProductClassification.Code FROM ProductClassification ORDER BY Code"
sf data query --target-org <sf_alias> -q "SELECT ProductClassification.Code, AttributeDefinition.Code, AttributeNameOverride, IsRequired, IsPriceImpacting, DefaultValue FROM ProductClassificationAttr ORDER BY ProductClassification.Code"
# One bundle's groups and components (replace <SKU>)
sf data query --target-org <sf_alias> -q "SELECT Code, Name, MinBundleComponents, MaxBundleComponents, ParentGroup.Code FROM ProductComponentGroup WHERE ParentProduct.StockKeepingUnit = '<SKU>'"
sf data query --target-org <sf_alias> -q "SELECT ProductComponentGroup.Code, ChildProduct.StockKeepingUnit, ChildProductClassification.Code, IsComponentRequired, IsDefaultComponent, IsQuantityEditable, Quantity, MinQuantity, MaxQuantity, QuantityScaleMethod, DoesBundlePriceIncludeChild FROM ProductRelatedComponent WHERE ParentProduct.StockKeepingUnit = '<SKU>'"
# Selling models, and which ones each product can be sold on
sf data query --target-org <sf_alias> -q "SELECT Name, SellingModelType, PricingTerm, PricingTermUnit, Status FROM ProductSellingModel"
sf data query --target-org <sf_alias> -q "SELECT Product2.StockKeepingUnit, ProductSellingModel.Name, IsDefault, ProrationPolicy.Name FROM ProductSellingModelOption WHERE Product2.StockKeepingUnit = '<SKU>'"
# Catalogs, category tree, Family values in use
sf data query --target-org <sf_alias> -q "SELECT Catalog.Code, Code, Name, ParentCategory.Code FROM ProductCategory ORDER BY Catalog.Code, Code"
sf data query --target-org <sf_alias> -q "SELECT Family, COUNT(Id) n FROM Product2 GROUP BY Family"
```

What the repo ships, offline: the PCM plans `datasets/sfdmu/qb/en-US/qb-pcm/`,
`datasets/sfdmu/q3/en-US/q3-pcm/` and `datasets/sfdmu/mfg/en-US/mfg-pcm/`, each with a
README that lists its objects, keys and counts. `python scripts/ai/query_erd.py describe <Object>`
gives fields offline. `python scripts/sfdmu_product_view.py capture` reads what the
configurator sees for a built org (see `sfdmu-data-plans`); outside the qb and q3 PCM plans,
pass `--sku` for your products.
