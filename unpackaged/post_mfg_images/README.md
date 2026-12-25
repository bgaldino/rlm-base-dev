# Manufacturing Product Images

Static resources the manufacturing product data names: `Product2.DisplayUrl` holds `/resource/<name>` or `/resource/<number>/<name>` ([the plan](../../datasets/sfdmu/mfg/en-US/mfg-pcm/README.md)). `generators` is an archive of four images, named as `generators/<file>`. They belong to the data, not to the Badger brand ([`post_badger`](../post_badger/README.md)).

`deploy_post_mfg_images` deploys this bundle with the `mfg` flag on (off by default), just before `insert_mfg_pcm_data` loads the plan. If you load the plan by hand, deploy it first. Keep the names: the data uses them.

`tests/test_brand_independence.py` fails when the plan names an image this bundle does not ship, or the bundle ships one the plan does not name.
