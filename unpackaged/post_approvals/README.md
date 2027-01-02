# Approvals

The shipped quote approval: fields, flows, the submit action and permission sets. `prepare_approvals` deploys it when the `approvals` flag is on (the default). It needs no other flag. How the workflow behaves is in [Composable Quote Approvals](../../docs/features/composable-quote-approvals.md).

| Component | What it is |
|-----------|------------|
| Fields on Quote, QuoteLineItem and OrderItem | Approval level, status and flag, payment terms, discount percent. The two line fields are written by the pricing procedure once it has the approval steps: `prepare_rlm_org` steps 18 and 19 add them, or `prepare_approvals_pricing` on an org already built |
| `RLM_Quote_Smart_Approval` and five supporting flows | The approval orchestration, its data and comments, and the quote status updates |
| `RLM_AA_Submit_Approval` + test | The Apex action that starts the orchestration |
| `Quote.RLM_Submit_for_Approval` | The quick action on the Quote page |
| Two `RLM_Quote_*_Approval_Template` pages | Reference copies only: the Metadata API can't deploy them, so `create_approval_email_templates` creates the templates |

## Access

| Permission set | Who gets it | What it grants |
|----------------|-------------|----------------|
| `RLM_Approvals` | The build's running user; the sales rep persona with `personas` | Read on the approval fields, edit on `Quote.RLM_Payment_Terms__c`, the submit action's Apex class |
| `RLM_ApprovalStatusEdit` | The build's running user on a `tso` build | Edit on `Quote.RLM_Approval_Status__c`. A holder can mark a quote approved without an approval, so don't give it to sales users |

Partner users read the approval fields through `RLM_Partner_Community_User_Perm_Set`, which gets those grants only when `approvals` is on ([post_prm](../post_prm/README.md)).

## Keep it separate

Nothing that deploys with `approvals` off may name a component of this bundle: that deploy would fail. Put a field grant in a permission set here, a page element in `templates/flexipages/patches/approvals/`, and a grant that must stay in another bundle's set in a `DeployWithFragments` fragment with `flag: approvals`. `tests/cci_tasks/test_access_catalog.py` checks the permission sets and `tests/ux/test_ux_tool.py` the page templates.
