# Manufacturing Core

The fields, Apex classes, the Aura action that opens a record at the end of six flows (`RLM_MFG_OpenSObject`), permission set (`RLM_MFG_RCA`) and permission set group (`RLM_MFG_scratch`) behind the manufacturing flows, which are in `post_manufacturing/flows_and_actions`. `prepare_manufacturing` deploys this bundle when the `mfg_core` flag is on (off by default), after `post_manufacturing_settings` and before the flows.

The org needs:

- The Manufacturing licenses. The `ent-mfg` scratch shape has them.
- Multiple currencies on. Six of the flows name a currency field, which an org with one currency does not have, so they do not deploy there. No build flag turns multiple currencies on, and the setting cannot be turned off again.
- `constraints` on. `RLM_MFG_RCA` grants two fields that `post_constraints` ships.

`RLM_MFG_RCA` holds only what the flows and classes need beyond the other sets in the group. It grants no object access to quotes, products, price book entries or selling models, so a seller who is not an administrator needs another permission set for them. It also shows the Sales Agreements tab.

**Cost visibility.** `RLM_MFG_RCA` lets its holder read the quote's total cost and margin, and read and edit the unit cost of a sales agreement's product. To take that away, remove the entries for `Quote.RLM_MFG_Total_Cost__c`, `Quote.RLM_MFG_Margin__c` and `SalesAgreementProduct.RLM_MFG_Unit_Cost__c` from [the set](permissionsets/RLM_MFG_RCA.permissionset-meta.xml). The cost and margin of a quote's lines and of a sales agreement do not come from this set, and removing it does not hide them: see [who sees cost and margin](../../docs/features/dynamic-ux-assembly.md#manufacturing-parts-of-the-pages).

The buttons, fields and page that show these fields and flows come from `templates/`, with the UX step: see [Manufacturing parts of the pages](../../docs/features/dynamic-ux-assembly.md#manufacturing-parts-of-the-pages).

See [Manufacturing core](../../docs/guides/prepare-rlm-org-build-guide.md) in the build guide, and [the permission sets](../../docs/references/revenue-cloud-permissions.md).
