# Brand Placeholders

Plain grey images for a build with no brand. The quote document page (`post_docgen`) names the content asset `RLM_Brand_Logo` and the Revenue Cloud app names `RLM_Brand_Logo_Square`, so both must exist on every build. A brand bundle ships its own files under those names (`post_quantumbit` for QuantumBit; `post_badger` for Badger). This bundle ships them when no brand is on: `deploy_post_brand_placeholders`, step 18 of `prepare_quantumbit`, runs only with `quantumbit` and `badger` both off.

**Never deploy this bundle and a brand bundle to the same org.** The first file deployed under a content asset's name stays. After a second deploy under the same name, which reported success, each asset still had one version, with the size and checksum of the first file [Measured: 2026-12-22, 264].

- **A new brand:** ship both assets in its bundle, add its flag to the `when` of `deploy_post_brand_placeholders`, and add a rule to `config/flag_rules.yml` that stops a build with two brands on, so that only one of the bundles deploys.
- **Your own logos without a brand bundle:** replace the two `.asset` files here before you build. Keep the names.
- **An org that already has the placeholders:** deploying a brand later does not change the images. The two content assets have to be deleted first. Whether the org lets you delete them while the page and the app name them is not measured, so building a new org with the brand on is the sure way.

See [Lightning themes](../../docs/guides/lightning-themes.md#brand-images-with-neutral-names).
