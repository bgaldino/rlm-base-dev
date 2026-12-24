# Manufacturing Product Images

Static resources the manufacturing product data names: `Product2.DisplayUrl` holds `/resource/<name>` or `/resource/<number>/<name>` ([the plan](../../datasets/sfdmu/mfg/en-US/mfg-pcm/README.md)). `generators` is an archive of four images, named as `generators/<file>`. They belong to the data, not to the Badger brand ([`post_badger`](../post_badger/README.md)).

**No build step deploys this bundle yet**, and it is not a package directory in `sfdx-project.json`. Deploy it before you load the plan by hand. Keep the names: the data uses them.

`tests/test_brand_independence.py` fails when the plan names an image this bundle does not ship, or the bundle ships one the plan does not name.
