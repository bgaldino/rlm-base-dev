# Lightning Themes: Deploy and Activate Without Clicks

[Home](../../README.md) · [Documentation](../index.md)

A Lightning Experience theme (Setup > Themes and Branding) can be created **and activated** by a
Metadata API deploy. No one has to open Themes and Branding and click **Activate**. The build
already does this for the QuantumBit theme; this guide explains how, and how to ship your own
theme the same way.

## How the build activates QuantumBit

`deploy_quantumbit` (step 3 of `prepare_quantumbit`, when the `quantumbit` flag is on) deploys
`unpackaged/post_quantumbit/`. Four kinds of metadata in that bundle make up the theme:

| Metadata | Files | What it does |
|---|---|---|
| `ContentAsset` | `contentassets/RLM_quantumBit_rectangle.asset` and others | The images. Each is managed by the `sfdc_asset_company_assets` workspace and is referenced as `/file-asset/<name>?v=<version>` |
| `BrandingSet` | `brandingSets/LEXTHEMINGQuantumBit*.brandingSet-meta.xml` | Colors and images: `BRAND_COLOR`, `HEADER_BACKGROUND_COLOR`, `PAGE_BACKGROUND_COLOR`, `BRAND_IMAGE` (the header logo), `BANNER_IMAGE` and the rest |
| `LightningExperienceTheme` | `lightningExperienceThemes/QuantumBit*.lightningExperienceTheme-meta.xml` | The theme Themes and Branding lists. `defaultBrandingSet` names its branding set; `designSystemVersion` is `SLDS_v2` for the SLDS 2 theme |
| `LightningExperienceSettings` | `settings/LightningExperience.settings-meta.xml` | `<activeThemeName>QuantumBitSLDSv2</activeThemeName>`: **this is the activation** |

Deploying the theme alone only adds it to the list. The settings file is what activates it, and
deploying it has the same effect as the **Activate** button.

## Brand images with neutral names

Two images are named outside the theme, by a page or an app that every build can have. Those use
neutral names, so the page or app does not depend on which brand is deployed:

| Content asset | Named by | Size of the QuantumBit file |
|---|---|---|
| `RLM_Brand_Logo` | The header of the quote document page (`RLM_QuantumBit_Quote`, `docgen` flag) | 453 x 291 |
| `RLM_Brand_Logo_Square` | The Revenue Cloud app | 114 x 101 |

Exactly one bundle deploys these names. With `quantumbit` on it is `unpackaged/post_quantumbit`, with
`badger` on `unpackaged/post_badger`, and with both off `deploy_post_brand_placeholders` deploys a plain
grey image under each name. No two of them deploy together, because a content asset deployed again under the same name keeps its first
image, although the deploy succeeds [Measured: 2026-12-22, 264].

Badger is the manufacturing demo brand, off by default. `quantumbit` is on by default, so turn it off when
you turn `badger` on: `check_flag_rules` stops a build with both. `deploy_post_badger` (step 20 of
`prepare_quantumbit`) deploys its theme, logos and the setting that activates the theme in one deploy, as
`deploy_quantumbit` does. Deploying that bundle to a scratch org changed `activeThemeName` from
QuantumBit's theme to this one, then named `Badger` and now `RLM_MFG_Badger` [Measured: 2026-12-24, 264, ent-mfg scratch]. In one full
build of the `ent-badger` profile, the Home page and the Revenue Cloud app both showed a white header with
the Badger wordmark and red accents [Measured: 2026-12-24, 264, ent-mfg harness build].

To show your own logos, build with both brand flags off and replace the two `.asset` files in
`unpackaged/post_brand_placeholders/contentassets/` first, keeping the names. On an org that already
has an image under these names, deploying another does not change it: see the
[bundle's README](../../unpackaged/post_brand_placeholders/README.md).

The images only the theme uses keep their QuantumBit names, because the branding sets that name
them ship in the same bundle.

## Ship your own theme

1. Add the images as `ContentAsset` files (`<Name>.asset` holds the image bytes, and the meta file
   names the `sfdc_asset_company_assets` workspace), modeled on `post_quantumbit/contentassets/`.
2. Add a `BrandingSet` (the QuantumBit ones are named `LEXTHEMING<ThemeName>`, the Badger one as its theme) whose `BRAND_IMAGE` and `BANNER_IMAGE` point at
   `/file-asset/<AssetName>?v=1`.
3. Add a `LightningExperienceTheme` whose `defaultBrandingSet` is that branding set. Use the same
   `designSystemVersion` as the theme it replaces.
4. Add a `settings/LightningExperience.settings-meta.xml` that contains only `activeThemeName`, set
   to your theme's API name (`MyTheme` here). A settings deploy changes only the fields in the file,
   so the org's other Lightning settings are left alone.

   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <LightningExperienceSettings xmlns="http://soap.sforce.com/2006/04/metadata">
       <activeThemeName>MyTheme</activeThemeName>
   </LightningExperienceSettings>
   ```
5. Deploy the assets, branding set and theme first, then the settings file. The setting can only
   name a theme that already exists in the org.

Measured on one org built with this repo (2026-12-03): a theme added by a downstream repo
(content assets, branding set, `SLDS_v2` theme) deployed, then a settings file with only
`activeThemeName` made it the active theme. Retrieving `Settings:LightningExperience` before and
after showed that `activeThemeName` was the only change.

## Order matters

The last deploy that includes `activeThemeName` wins. Rerunning `prepare_quantumbit` on an
org deploys that setting again for the brand whose flag is on: QuantumBit SLDSv2 with `quantumbit`
(as `deploy_quantumbit` does on its own), `RLM_MFG_Badger` with `badger`. A downstream project with its own
theme therefore has to deploy its settings file after any rebuild with this repo.

## Check and roll back

- **Check:** retrieve `Settings:LightningExperience` and read `activeThemeName`, or open Setup >
  Themes and Branding, where the active theme is marked.
- **Roll back:** activate the previous theme in Themes and Branding, or deploy a settings file that
  names it, for example `QuantumBitSLDSv2`.
