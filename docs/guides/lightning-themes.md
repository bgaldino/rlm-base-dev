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

## Ship your own theme

1. Add the images as `ContentAsset` files (`<Name>.asset` holds the image bytes, and the meta file
   names the `sfdc_asset_company_assets` workspace), modeled on `post_quantumbit/contentassets/`.
2. Add a `BrandingSet` named `LEXTHEMING<ThemeName>` whose `BRAND_IMAGE` and `BANNER_IMAGE` point at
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

The last deploy that includes `activeThemeName` wins. Rerunning `prepare_quantumbit` (or
`deploy_quantumbit`) on an org reactivates QuantumBit SLDSv2. A downstream project with its own
theme therefore has to deploy its settings file after any rebuild with this repo.

## Check and roll back

- **Check:** retrieve `Settings:LightningExperience` and read `activeThemeName`, or open Setup >
  Themes and Branding, where the active theme is marked.
- **Roll back:** activate the previous theme in Themes and Branding, or deploy a settings file that
  names it, for example `QuantumBitSLDSv2`.
