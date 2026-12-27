# QuantumBit Guided Selling Metadata

The two guided selling scripts for the QuantumBit products, with their 13 assessment questions and the question set `qb_guided_selling`:

| OmniScript | Name in **Guide Me** |
|---|---|
| `GuidedSelling_Wizard_English_1` | QuantumBit Solution Builder |
| `QuantumBit_GuidedSelling_English_1` | Solution Explorer |

`prepare_guidedselling` step 10 → `deploy_post_qb_guidedselling` deploys it when `guidedselling` and `qb` are on. The flag is `qb` because both scripts ask about QuantumBit products, which load with `qb`, as do the product values behind Solution Builder's questions (`qb-guidedselling-products`). In a build without them, **Guide Me** would offer two scripts for products that the org does not have.

It needs [`post_guidedselling`](../post_guidedselling/README.md), deployed first: both scripts embed its integration script, and the product fields are there. That page also has [what a seller needs](../post_guidedselling/README.md#access-for-sellers) and the note on product search.

**Existing orgs.** An org built with `guidedselling` on and `qb` off, before the scripts moved here, still has both. To take them out of **Guide Me**, deactivate them in Omnistudio.

## Step Images

The `Solution Explorer` OmniScript (`omniScripts/QuantumBit_GuidedSelling_English_1.os-meta.xml`) shows the QuantumBit logo in the instruction text of `Step1` and `Step2`. Each image references the `RLM_quantum_bit_logo` static resource by the relative path `/resource/RLM_quantum_bit_logo`, so it resolves in whichever org the bundle is deployed to. The resource ships in `force-app/main/default/staticresources/` (deployed by `deploy_full` on every build) rather than in this bundle or `unpackaged/post_quantumbit`, so the resource does not depend on the `quantumbit` flag.

**Existing orgs.** An org built before this change with `guidedselling` on keeps the broken step images (they point at a deleted trial org) until guided selling is redeployed. If that org was built with `quantumbit` off, it also lacks `RLM_quantum_bit_logo`, so deploy that one static resource first (`sf project deploy start --metadata StaticResource:RLM_quantum_bit_logo --target-org <sf_alias>`). Then redeploy only this OmniScript: `sf project deploy start --metadata OmniScript:QuantumBit_GuidedSelling_English_1 --target-org <sf_alias>`. Do not use `deploy_post_qb_guidedselling` for this: it redeploys the whole bundle (assessment questions, the question set and the other OmniScript) and would overwrite any edits made to them on the org, while the targeted deploy replaces only this OmniScript. Both commands were checked on a built 264 org: the OmniScript stayed active, and the logo rendered in Solution Explorer `Step1` and `Step2` after the deploy. The old step can stay for a while. The org itself may still serve it after the redeploy ([how long](#save-for-later)). The browser caches it too: the step content is served as a generated Lightning component with `Cache-Control: public,max-age=900,immutable`, so a browser that loaded the old step keeps showing the broken image for up to 15 minutes more, and a normal reload does not refresh it. Clearing the browser cache helps once the org serves the new step. Do not rerun `deploy_full` on a built org for this: it redeploys force-app's expression set definitions, and the platform refuses an update to an active version. Orgs built from this version onward need nothing: `prepare_rlm_org` step 5 → `deploy_full` ships the logo before `prepare_rlm_org` step 25 → `prepare_guidedselling`.

To add or change a step image, ship the file as a static resource and reference it as `/resource/<name>`. Do not retrieve an image inserted through the designer's rich-text editor as it stands: the two images this bundle used to carry were stored that way, as absolute `servlet.ImageServer` URLs naming the source org's host, org ID and Document IDs, and broke once that org expired.

## Save for Later

**Save for later** is off in the `Solution Explorer` script, on both steps and on the script itself. Guided product selection does not support it ([Help](../../docs/salesforce/264/help/articles/ind.product_catalog_create_and_deploy_assessment_forms_guided_product_selection.htm.md)). While it was on, the build's sales rep got an error after confirming the save, and no saved session was stored [Measured: 2026-12-26, 264, scratch]. Leave it off in a script of your own.

**Existing orgs.** Redeploy only this OmniScript, with the command under [Step Images](#step-images). **The button does not go at once:** after a redeploy the org kept serving the old step for 15 minutes in one run and 6 in another, and a browser may keep its own copy for 15 more. In the second run the script was also deactivated and activated at once, and the old step still stayed for those 6 minutes [Measured: 2026-12-26, 264, one scratch org].
