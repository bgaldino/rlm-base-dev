# Guided Selling Metadata

This bundle deploys the shared part of guided selling, whatever the build's data: `ProductGuidedSelection_Integration_English_1`, which each script embeds to save the answers, and the Product Discovery setting. It also has three Product2 fields, which only QuantumBit Solution Builder uses, and their permission set `RLM_Guided_Selling`.

**It has no script for a seller to pick.** **Guide Me** offers every active guided selling script in the org, so a script belongs with the products it finds:

| Scripts | Bundle | Deployed when |
|---|---|---|
| QuantumBit Solution Builder, Solution Explorer | [`post_qb_guidedselling`](../post_qb_guidedselling/README.md) | `guidedselling` and `qb` |
| Chemicals Guided Selling, Power Management Guided Selling | [`post_manufacturing_guidedselling`](../post_manufacturing_guidedselling/README.md) | `mfg_guidedselling` |

With `guidedselling` on and neither of these, the build has no script, and it leaves out the access for sellers below.

## Product Fields

The connected org fields were renamed to the repo-standard `RLM_` API names before integration:

- `Primary_Goal__c` -> `RLM_Primary_Goal__c`
- `Timeline__c` -> `RLM_Timeline__c`
- `Platform_Control__c` -> `RLM_Platform_Control__c`

Product values are loaded separately by `datasets/sfdmu/qb/en-US/qb-guidedselling-products` after this metadata deploy. `RLM_Guided_Selling` grants Product2 object access and field-level access for the three guided-selling fields, and is assigned after this bundle deploys, to the running user only: it lets its holder change the answers stored on products.

## Access for sellers

An administrator can run the scripts after the build. A seller needs four things, and **with only some of them guided selling looks fine and fails later**: a script opens and then stops with an error, or runs to its end and saves no answers.

| What | Why |
|---|---|
| A seat of the license `OmniStudioDesigner` (its label is "OmniStudio") | `OmniStudioExecution` needs it |
| The permission set `OmniStudioExecution` (label "Omnistudio User"), which comes with the org | Runs OmniScripts |
| The permission set `RLM_Guided_Selling_Seller`, from `unpackaged/post_guidedselling_access` | Reads the compiled script and the script player's settings |
| Membership of the public group `RLM_Guided_Selling_Sellers`, from the same bundle | Its two sharing rules give the group Read on the guided selling scripts and on the assessment questions, both private by default |

With `personas` and `guidedselling` on, and a script from one of the bundles above, `prepare_personas` step 19 (`grant_guided_selling_access`) gives all four to the build's sales rep user in one request. When the org has no free seat, or lacks the license or the platform's set, it gives nothing, logs a warning and passes, and **Guide Me** tells that user "No guidance is available yet". Free a seat and run it again. A user who already had some of the four keeps them, and the warning names them. It writes nothing for a user who already has all four.

The warning names what the org lacks, or the license that is full. A wrong name in `-o license`, or a license that a release renamed, gives the same warning as an org without the license, so check the name first.

To give another user the same access:

```bash
cci task run grant_guided_selling_access --org <cci_alias> -o user_alias <alias>
```

The user also needs the quote and product access that `RLM_Sales_Representative` and `RLM_QuantumBit_Sales_Representative` give the build's sales rep.

On an org built before this was added, deploy the group, the rules and the set first, then run the task. This deploy leaves your scripts and questions as they are. It needs a guided selling script in the org:

```bash
cci task run deploy_post_guidedselling_access --org <cci_alias>
```

The access is a bundle of its own because an org refuses a sharing rule on a script type or usage type that no script in it has yet ("Picklist value does not exist"). Deploy the scripts first.

**What the rules need.** A sharing rule can only open up what the organization-wide default keeps closed. The rules were deployed on orgs where the internal and external defaults of both objects (`OmniProcess` and `AssessmentQuestion`) are Private, as they are on a new Enterprise or Developer scratch org [Measured: 2026-12-26, 264; on Developer the deploy was only validated]. Not measured on an org where the default is public: the org may refuse the rules, and the deploy would then stop the build. Sellers can already read the records there, so they need no rule.

**Products also need product search.** With `index_and_search` off, the default, the scripts open and save the answers but find no product, for an administrator too. A seller needs no access to the product fields that hold the answers (`RLM_Primary_Goal__c`, for example): the search matches on them anyway [Measured: 2026-12-26, 264, scratch, product search on].

**What the rules share.** A script counts as guided selling when its Discovery Framework usage type is `GsUsageType`, so your own scripts are shared too. The rule also names the type `ProductGuidedSelection`, the step every such script embeds to save its answers. The question rule shares every assessment question in the org, because no field marks a question as guided selling and a script silently drops the answer to a question its user cannot read. If the org uses assessments for something its sellers must not read, narrow that rule.

## Product Discovery Settings

This bundle deploys only `enableGuidedSelling: true` via `settings/ProductDiscovery.settings-meta.xml`. The remaining Product Discovery settings are not part of this bundle. `unpackaged/pre/2_settings` deploys the browse flow, qualification procedure, pricing procedure, context definition and promotion context mapping by name, with pricing and qualification turned on, so they need no browser step; `unpackaged/post_constraints` turns on constraint rules. The default catalog holds an org-specific record Id, so the `configure_product_discovery_settings` task finds the id by name and deploys it.

## Follow-Up Work

- Cleanup or replacement of older guided selling artifacts is intentionally deferred.
