# Manufacturing Core

The fields, Apex classes, the Aura action that opens a record at the end of six flows (`RLM_MFG_OpenSObject`), permission set (`RLM_MFG_RCA`) and permission set group (`RLM_MFG_scratch`) behind the manufacturing flows, which are in `post_manufacturing/flows_and_actions`. `prepare_manufacturing` deploys this bundle when the `mfg_core` flag is on (off by default), after `post_manufacturing_settings` and before the flows.

The org needs:

- The Manufacturing licenses. The `ent-mfg` scratch shape has them.
- Multiple currencies on. Six of the flows name a currency field, which an org with one currency does not have, so they do not deploy there. No build flag turns multiple currencies on, and the setting cannot be turned off again.
- `constraints` on. `RLM_MFG_RCA` grants two fields that `post_constraints` ships.

`RLM_MFG_RCA` holds only what the flows and classes need beyond the other sets in the group. It grants no object access to quotes, products, price book entries or selling models, so a seller who is not an administrator needs another permission set for them.

See [Manufacturing core](../../docs/guides/prepare-rlm-org-build-guide.md) in the build guide, and [the permission sets](../../docs/references/revenue-cloud-permissions.md).
