# Guided Selling Metadata

This bundle deploys the guided selling metadata used by the QuantumBit setup. The current integration adds the retrieved `QuantumBit Solution Builder` OmniScript as `GuidedSelling_Wizard_English_1`, related AssessmentQuestion metadata, and the three RLM-prefixed Product2 fields used by the new guided-selling product attributes.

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

With `personas` and `guidedselling` on, `prepare_personas` step 19 (`grant_guided_selling_access`) gives all four to the build's sales rep user in one request. When the org has no free seat, or lacks the license or the platform's set, it gives nothing, logs a warning and passes, and **Guide Me** tells that user "No guidance is available yet". Free a seat and run it again. A user who already had some of the four keeps them, and the warning names them. It writes nothing for a user who already has all four.

The warning names what the org lacks, or the license that is full. A wrong name in `-o license`, or a license that a release renamed, gives the same warning as an org without the license, so check the name first.

To give another user the same access:

```bash
cci task run grant_guided_selling_access --org <cci_alias> -o user_alias <alias>
```

The user also needs the quote and product access that `RLM_Sales_Representative` and `RLM_QuantumBit_Sales_Representative` give the build's sales rep.

On an org built before this was added, deploy the group, the rules and the set first, then run the task. This deploy leaves your scripts and questions as they are:

```bash
cci task run deploy_post_guidedselling_access --org <cci_alias>
```

The access is a bundle of its own because an org refuses a sharing rule on a script type or usage type that no script in it has yet ("Picklist value does not exist"). Deploy the scripts first.

**What the rules need.** A sharing rule can only open up what the organization-wide default keeps closed. The rules were deployed on orgs where the internal and external defaults of both objects (`OmniProcess` and `AssessmentQuestion`) are Private, as they are on a new Enterprise or Developer scratch org [Measured: 2026-12-26, 264; on Developer the deploy was only validated]. Not measured on an org where the default is public: the org may refuse the rules, and the deploy would then stop the build. Sellers can already read the records there, so they need no rule.

**Products also need product search.** With `index_and_search` off, the default, the scripts open and save the answers but find no product, for an administrator too. A seller needs no access to the product fields that hold the answers (`RLM_Primary_Goal__c`, for example): the search matches on them anyway [Measured: 2026-12-26, 264, scratch, product search on].

**What the rules share.** A script counts as guided selling when its Discovery Framework usage type is `GsUsageType`, so your own scripts are shared too. The rule also names the type `ProductGuidedSelection`, the step every such script embeds to save its answers. The question rule shares every assessment question in the org, because no field marks a question as guided selling and a script silently drops the answer to a question its user cannot read. If the org uses assessments for something its sellers must not read, narrow that rule.

## Product Discovery Settings

This bundle deploys only `enableGuidedSelling: true` via `settings/ProductDiscovery.settings-meta.xml`. The remaining Product Discovery settings are not part of this bundle. `unpackaged/pre/2_settings` deploys the browse flow, qualification procedure, pricing procedure, context definition and promotion context mapping by name, with pricing and qualification turned on, so they need no browser step; `unpackaged/post_constraints` turns on constraint rules. The default catalog holds an org-specific record Id, so the `configure_product_discovery_settings` Robot task sets it.

## Step Images

The `Solution Explorer` OmniScript (`omniScripts/QuantumBit_GuidedSelling_English_1.os-meta.xml`) shows the QuantumBit logo in the instruction text of `Step1` and `Step2`. Each image references the `RLM_quantum_bit_logo` static resource by the relative path `/resource/RLM_quantum_bit_logo`, so it resolves in whichever org the bundle is deployed to. The resource ships in `force-app/main/default/staticresources/` (deployed by `deploy_full` on every build) rather than in this bundle or `unpackaged/post_quantumbit`, so the resource does not depend on the `quantumbit` flag.

**Existing orgs.** An org built before this change with `guidedselling` on keeps the broken step images (they point at a deleted trial org) until guided selling is redeployed. If that org was built with `quantumbit` off, it also lacks `RLM_quantum_bit_logo`, so deploy that one static resource first (`sf project deploy start --metadata StaticResource:RLM_quantum_bit_logo --target-org <sf_alias>`). Then redeploy only this OmniScript: `sf project deploy start --metadata OmniScript:QuantumBit_GuidedSelling_English_1 --target-org <sf_alias>`. Do not use `deploy_post_guidedselling` for this: it redeploys the whole bundle (assessment questions, the question set, the other OmniScripts, settings, the permission set and the Product2 fields) and would overwrite any edits made to them on the org, while the targeted deploy replaces only this OmniScript. Both commands were checked on a built 264 org: the OmniScript stayed active, and the logo rendered in Solution Explorer `Step1` and `Step2` after the deploy. The old step can stay for a while. The org itself may still serve it after the redeploy ([how long](#save-for-later)). The browser caches it too: the step content is served as a generated Lightning component with `Cache-Control: public,max-age=900,immutable`, so a browser that loaded the old step keeps showing the broken image for up to 15 minutes more, and a normal reload does not refresh it. Clearing the browser cache helps once the org serves the new step. Do not rerun `deploy_full` on a built org for this: it redeploys force-app's expression set definitions, and the platform refuses an update to an active version. Orgs built from this version onward need nothing: `prepare_rlm_org` step 5 → `deploy_full` ships the logo before `prepare_rlm_org` step 25 → `prepare_guidedselling`.

To add or change a step image, ship the file as a static resource and reference it as `/resource/<name>`. Do not retrieve an image inserted through the designer's rich-text editor as it stands: the two images this bundle used to carry were stored that way, as absolute `servlet.ImageServer` URLs naming the source org's host, org ID and Document IDs, and broke once that org expired.

## Save for Later

**Save for later** is off in the `Solution Explorer` script, on both steps and on the script itself. Guided product selection does not support it ([Help](../../docs/salesforce/264/help/articles/ind.product_catalog_create_and_deploy_assessment_forms_guided_product_selection.htm.md)). While it was on, the build's sales rep got an error after confirming the save, and no saved session was stored [Measured: 2026-12-26, 264, scratch]. Leave it off in a script of your own.

**Existing orgs.** Redeploy only this OmniScript, with the command under [Step Images](#step-images). **The button does not go at once:** after a redeploy the org kept serving the old step for 15 minutes in one run and 6 in another, and a browser may keep its own copy for 15 more. In the second run the script was also deactivated and activated at once, and the old step still stayed for those 6 minutes [Measured: 2026-12-26, 264, one scratch org].

## Follow-Up Work

- Cleanup or replacement of older guided selling artifacts is intentionally deferred.
