# Manufacturing Guided Selling Metadata

Guided selling for generators and for chemicals: eight assessment questions, two OmniScripts, and eight product fields that hold the answers each product fits.

**It needs `index_and_search` on.** Guided selling reads custom product fields only with product search on, and that flag is off by default, so the flag check stops a build without it. QuantumBit's guided selling also finds no product with product search off (264, 2026-12-26), but no rule stops that build.

With product search on, these things change for every product in the org, not only the manufacturing ones:

- Product Discovery lists and searches the index. A product loaded later does not appear, and an edited one is found only by its old values, until `rebuild_search_index` has run and finished.
- QuantumBit's guided selling starts to find products.
- The List Products API sorts only by Name, accepts only `eq` and `in` filters, and ignores an `in` filter on Product Code.
- Turning product search off again in Setup may not stick.

[Index and Search](../../datasets/search_index/README.md#index-and-search-index_and_search-flag-off-by-default) has the details.

## Limits

- **The power management script gives the same product whatever is answered:** `FESBA-FRD`, the one generator with the five attributes the questions ask about. The exception is `Emergency Standby Power (ESP)`, which also finds `CUGR-FRD`, on a judgement.
- **No answer finds the generators `AMEL-FRD` and `GAMD-FRD`.** The catalog gives a power range for the first, and low power and low fuel consumption for the second. No question asks about either, and neither product has any of the five attributes. Certifications were not made up for them.
- **When no product fits every answer, the list is not empty.** The search then shows the products that match any of the words. `PCB cleaning` with `Durable`, for example, lists eleven chemicals.
- **A seller needs more than this bundle gives.** With `personas` on, the build's sales rep gets it. Any other seller needs [the four things for sellers](../post_guidedselling/README.md#access-for-sellers), the same as for QuantumBit's scripts; without them **Guide Me** says "No guidance is available yet".

## Deploy

The `mfg_guidedselling` flag, off by default, runs steps 6 to 9 of `prepare_guidedselling`:

1. `deploy_post_manufacturing_guidedselling` deploys this bundle.
2. `RLM_MFG_Guided_Selling` is assigned to the running user, who needs it to load the fields. Nobody else gets it, as with QuantumBit's `RLM_Guided_Selling`, and a seller does not need it: the search finds the products without the seller's having access to the fields.
3. `insert_mfg_guidedselling_products_data` sets the fields on 27 products ([the plan](../../datasets/sfdmu/mfg/en-US/mfg-guidedselling-products/README.md) says which and why). The values are sample data, and about half the answers [rest on a judgement](../../datasets/sfdmu/mfg/en-US/mfg-guidedselling-products/README.md#matches-that-rest-on-a-judgement).
4. `configure_search_index` makes the fields searchable (`datasets/search_index/mfg_guidedselling.json`). The build rebuilds the index later, in `prepare_pricing_discovery`.

The flag also needs `mfg`, whose products the questions are about, and `guidedselling`. The flag check stops a build without either.

`guidedselling` deploys [`post_guidedselling`](../post_guidedselling/README.md), which ships two things this bundle uses and does not repeat:

- `ProductGuidedSelection_Integration_English_1`, the script both OmniScripts embed as their last element to save the answers.
- The Product Discovery setting `enableGuidedSelling`. The other Product Discovery settings apply to the whole org and are managed elsewhere, mainly in `unpackaged/pre/2_settings`, so do not add a settings file here.

## Contents

| OmniScript | Questions it asks, in order |
|---|---|
| `RLMMFGGuidedSelling_PowerManagement_English_1` | `RLM_MFG_Generator_Application`, `RLM_MFG_Emission_Certification`, `RLM_MFG_Seismic_Certification`, `RLM_MFG_Special_Application`, `RLM_MFG_Standards_and_Compliance` |
| `RLMMFGGuidedSelling_Chemicals_English_1` | `RLM_MFG_Customer_Industry`, `RLM_MFG_Chemical_Application`, `RLM_MFG_Chemical_Performance` |

Each question is also an `AssessmentQuestion` in `AssessmentQuestions/`.

- **Text and answers.** The OmniScript element repeats the question's text and answers, and the field of the question's name (`RLM_MFG_Customer_Industry__c`, for example) has the answers as its values. Change all three together, and the plan. `tests/metadata/test_flag_rules.py` compares them.
- **Names.** A script finds its question by the element's `uniqueIndex`, not its `name`. To rename a question, change both, the question's file and `developerName`, and the field, which is also named in the permission set, in `datasets/search_index/mfg_guidedselling.json`, and in the plan's query and CSV header. A script's type and subtype take no underscore, so its name starts with `RLMMFG`.
- **Usage type.** `discoveryFrameworkUsageType` is `GsUsageType`, as in the scripts of [`post_qb_guidedselling`](../post_qb_guidedselling/README.md). A retrieve returns it as `2`. Keep `GsUsageType` in the files.
- **Save for later** is off in both scripts, on purpose. Guided product selection does not support saving a partly complete form and finishing it later, and Help says to deselect Allow Save for Later on each step ([Help](../../docs/salesforce/264/help/articles/ind.product_catalog_create_and_deploy_assessment_forms_guided_product_selection.htm.md)).

## Use it

On a quote, choose **Browse Catalogs**, pick the catalog, then choose **Guide Me** and the script. Pick the catalog first: Power Management for generators, Badger Chemicals for chemicals.

## What has been checked

On a Release 264 scratch org with product search on and the index rebuilt (2026-12-26):

- Each of the 36 answers alone finds exactly the products the plan gives it.
- An administrator answered both scripts to the end on a quote. The right products were listed, and every answer was saved as an `AssessmentQuestionResponse`.
- The build's sales rep did the same, with one set of answers for each script. The answers were saved, and the products and their order were the administrator's.
- A second run of `prepare_guidedselling` and `prepare_pricing_discovery` changed no product value and added no question, version, script or link.
- The deploy creates the eight `OmniProcessAsmtQuestionVer` records that link each question to its script, so those links need no data rows.

Test answers one call at a time. When several Guided Selection API calls ran at once, about one in a hundred returned another call's products.

The generator answers are the attribute values in `mfg-pcm`, word for word. The chemicals answers are in no picklist there.
