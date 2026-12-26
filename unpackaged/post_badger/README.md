# Badger Brand

The manufacturing demo brand: the theme `RLM_MFG_Badger` (labeled Badger) and its branding set of the same name, the logos, and the setting that makes the theme active (`settings/LightningExperience.settings-meta.xml`). It holds the brand only. The products and other data are in `datasets/sfdmu/mfg`, the product images in [`post_mfg_images`](../post_mfg_images/README.md), and the manufacturing capability (settings, fields, flows, Apex, permission sets) in `post_manufacturing_settings`, `post_manufacturing_core` and `post_manufacturing`. An unused static resource, also named `RLM_MFG_Badger`, an archive with copies of the logos and product images, is still in `post_manufacturing/core_assets`.

`deploy_post_badger`, step 20 of `prepare_quantumbit`, deploys this bundle when the `badger` flag is on (off by default). Turn `quantumbit`, which is on by default, off with it. Except on a `tso` build, the page assembler then also sets the Revenue Cloud app's header color to red (`templates/applications/patches/badger`), but the app does not override the org's theme, so the active theme decides the colors it sets. In one full build of the `ent-badger` profile, this theme, then named `Badger`, was the active theme, and the Home page and the Revenue Cloud app both showed a white header with the Badger wordmark (`RLM_Brand_Logo`) and red accents [Measured: 2026-12-24, 264, ent-mfg harness build].

| Content asset | Image | Size | Used by |
|---|---|---|---|
| `RLM_Brand_Logo` | The wordmark | 600 x 120 | The theme's header logo, and the quote document page (`post_docgen`) |
| `RLM_Brand_Logo_Square` | The badger from the full logo, without the wordmark, centered on a transparent background | 114 x 101 | Named by the Revenue Cloud app. In one full build of the `ent-badger` profile the app showed the theme's header logo instead [Measured: 2026-12-24, 264, ent-mfg harness build] |
| `RLM_MFG_BadgerEquipmentprimarylogocolor1`, `RLM_MFG_BadgerEquipmentprimarylogocolor2` | The full logo, the same file twice | 1200 x 564 | Nothing. `RLM_Brand_Logo_Square` was cropped from it |

**Never deploy this bundle to an org that has, or will get, `post_quantumbit` or `post_brand_placeholders`.** All three ship the two `RLM_Brand_` names, and the first file deployed under a content asset's name stays ([why](../post_brand_placeholders/README.md)). A build keeps them apart: `deploy_post_brand_placeholders` runs only with both brand flags off, and `check_flag_rules` stops a build with both on.

The names start with `RLM_MFG_`, the prefix of the manufacturing components. The two `RLM_Brand_` names are the exception, because three bundles share them.

**An org that has the bundle from before the prefix** gets the renamed theme beside the old one when `deploy_post_badger` runs again, and the setting makes the renamed one active. Themes and Branding then lists two themes labeled Badger: tell them apart by Developer Name. Pages look as before [Measured: 2026-12-25, 264, scratch]. The old theme `Badger`, its branding set `LEXTHEMINGBadger` and the two old logos stay, unused: no task deletes them.

See [Lightning themes](../../docs/guides/lightning-themes.md#brand-images-with-neutral-names).
