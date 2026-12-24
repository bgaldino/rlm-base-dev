# Badger Brand

The manufacturing demo brand: the `Badger` theme and its branding set, the logos, and the setting that makes the theme active (`settings/LightningExperience.settings-meta.xml`). It holds the brand only. The products and other data are in `datasets/sfdmu/mfg`, the product images in [`post_mfg_images`](../post_mfg_images/README.md), and the manufacturing capability (settings, fields, flows, Apex, permission sets) in `post_manufacturing` and `post_manufacturing_core`. An unused static resource named `Badger`, an archive with copies of the logos and product images, is still in `post_manufacturing/core_assets`.

**No build step deploys this bundle yet**, it is not a package directory in `sfdx-project.json`, and it has no flag.

| Content asset | Image | Size | Used by |
|---|---|---|---|
| `RLM_Brand_Logo` | The wordmark | 600 x 120 | The theme's header logo, and the quote document page (`post_docgen`) |
| `RLM_Brand_Logo_Square` | The badger from the full logo, without the wordmark, centered on a transparent background | 114 x 101 | The Revenue Cloud app |
| `BadgerEquipmentprimarylogocolor1`, `BadgerEquipmentprimarylogocolor2` | The full logo, the same file twice | 1200 x 564 | Nothing. `RLM_Brand_Logo_Square` was cropped from it |

**Never deploy this bundle to an org that has, or will get, `post_quantumbit` or `post_brand_placeholders`.** All three ship the two `RLM_Brand_` names, and the first file deployed under a content asset's name stays ([why](../post_brand_placeholders/README.md)). When this brand gets a flag, `deploy_post_brand_placeholders` must not run with it on, and only one brand may be on.

See [Lightning themes](../../docs/guides/lightning-themes.md#brand-images-with-neutral-names).
