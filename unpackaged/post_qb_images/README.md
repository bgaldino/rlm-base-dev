# qb Product Images

Static resources the qb product data names: `Product2.DisplayUrl` holds `/resource/<name>` ([the plan](../../datasets/sfdmu/qb/en-US/qb-pcm/README.md)). They belong to the data, not to the QuantumBit brand, so `deploy_post_qb_images` deploys them when `qb` is on, whatever `quantumbit` says, as step 1 of `prepare_product_data`, before the plan loads.

Keep the names: the data uses them. `RLM_quantumBit_logo_sq` here is the shared image of products without art of their own. The app logo is a different component, the content asset `RLM_Brand_Logo_Square` ([Lightning themes](../../docs/guides/lightning-themes.md#brand-images-with-neutral-names)). Six more images the plan names ship in `force-app/main/default/staticresources/`.

`tests/metadata/test_brand_independence.py` fails when the plan names an image no bundle ships.
