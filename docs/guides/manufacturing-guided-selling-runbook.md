# Manufacturing Runbook: Guided Selling

Answer a few questions and get the products that fit: chemicals by industry and use, or a generator by application and
certification.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md). The administrator and the build's sales
rep can both do this. The sales rep needs a quote of their own: they do not see the administrator's.

## Find a chemical

1. Make a quote for any account, as in the [sales agreement
   runbook](manufacturing-sales-agreement-runbook.md#1-quote-the-parts).
   On it choose **Browse Catalogs** and change the catalog to **Badger Chemicals**. Do this first: the script searches
   the chosen catalog.
2. <a id="step-chemical-2"></a>Choose **Guide Me**, then **Chemicals Guided Selling**, then **Start**.
3. <a id="step-chemical-3"></a>Answer **Electronics**, **Component Encapsulation**, then both **Durable** and **High-Strength**, and choose
   **Next**.

**Expect** the two Epoxy Resins, and nothing else.

Another set: **Electronics**, **PCB cleaning**, **Fast Evaporating** gives the two Acetones.

## Find a generator

1. Change the catalog to **Power Management**.
2. Choose **Guide Me**, then **Power Management Guided Selling**, then **Start**.
3. <a id="step-generator-3"></a>Answer **Prime Power (PRP)** and choose **Next**.

**Expect** the FESBA Generator Set.

## Limits to know before a demo

- **Check the count.** Once, the Acetone answers listed the whole catalog, with no message; the same answers were right the
  next two times [Measured: 2026-12-26, 264, ent-mfg harness build]. The cause is not known. If it happens, choose
  **Guide Me** again.
- **The generator script gives the same product for nearly every answer.** Only that generator has the certifications the
  questions ask about.
- **When no product fits every answer, the list is not empty:** it shows products that match some of them.
- **You cannot stop halfway and continue later.** Save for later is off, because guided product selection does not support it
  ([Help](../salesforce/264/help/articles/ind.product_catalog_create_and_deploy_assessment_forms_guided_product_selection.htm.md)).
- **A product loaded after the build is not found** until the search index is
  [rebuilt](../../datasets/search_index/README.md).

Which answer finds which product is in the
[data plan's README](../../datasets/sfdmu/mfg/en-US/mfg-guidedselling-products/README.md); how it is built is in the
[bundle's README](../../unpackaged/post_manufacturing_guidedselling/README.md).
