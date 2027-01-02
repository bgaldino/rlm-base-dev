# Manufacturing Product Images

Static resources the manufacturing product data names: `Product2.DisplayUrl` holds `/resource/<name>` or `/resource/<number>/<name>` ([the plan](../../datasets/sfdmu/mfg/en-US/mfg-pcm/README.md)). `RLM_MFG_generators` is an archive of four images, named as `RLM_MFG_generators/<file>`. They belong to the data, not to the Badger brand ([`post_badger`](../post_badger/README.md)).

`deploy_post_mfg_images` deploys this bundle with the `mfg` flag on (off by default), just before `insert_mfg_pcm_data` loads the plan. If you load the plan by hand, deploy it first. Keep the names: the data uses them. Every name starts with `RLM_MFG_`.

**An org built before the images had that prefix** (they were `AO1000Bag`, `generators` and so on) keeps the old resources, and its products keep the old paths, so its images still show. To move it to the new names, run `deploy_post_mfg_images`, then `insert_mfg_pcm_data`. If its manufacturing data is from before 2026-12-25, first change the two codes named in the [plans' README](../../datasets/sfdmu/mfg/README.md), or the load adds a second category and a second component group. The products keep their Ids, and a second run changes nothing [Measured: 2026-12-25, 264, scratch]. The old resources stay, unused: no task deletes them.

`tests/metadata/test_brand_independence.py` fails when the plan names an image this bundle does not ship, or the bundle ships one the plan does not name.
