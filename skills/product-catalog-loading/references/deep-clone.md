# Product Deep Clone

> Sub-file of [`SKILL.md`](../SKILL.md). Release 264. Read when copying a product with its attributes, components and selling models, or when
> telling a product clone from a quote clone. Source tags follow [`source-tags.md`](../../product-catalog-modeling/references/source-tags.md); `[M]` =
> `[Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`. Moved from `product-catalog-modeling` unchanged.

## Product deep clone

Deep clone copies a product with its attributes, child components and selling models into an independent product.
[Help: `ind.product_catalog_deep_clone_a_product`]

- **UI:** Product Catalog Management, Products list, quick action Deep Clone, name, Deep Clone. The summary lists
  record counts per object. [Help: same article]
- **API:** `POST /connect/pcm/deep-clone`, v63.0 and later, one `mainRecordId` per call, `mainObjectApiName` must be
  `Product2`, and `mainRecordFieldValues` accepts the `Name` field only. [Dev guide: `connect-resources-deep-clone`, `connect-requests-deep-clone-input`]
  Any other object is refused. [Platform behaviour, traced]
- **One product per call.** There is no multi-product or bulk call, no invocable action and no ConnectApi Apex method for
  product deep clone in the 264 dev guide; loop the single-product call from a script or an Apex callout through a Named
  Credential. A loop is not atomic: a mid-batch failure leaves earlier clones, so log per product and retry. [Dev guide: `connect-resources-deep-clone`]
  [Platform behaviour, traced] The loop itself is [inferred].
- **MCP:** a hosted catalog MCP server exposes a `deepClone` tool wrapping the same single-record API. [Platform behaviour, traced]
  This repo does not activate that server (`mcp-integration` and `tasks/rlm_mcp.py` list no catalog server). [Repo: `skills/mcp-integration/SKILL.md`]
  [Open: how the catalog server is enabled on 264]
- **Customizing what is copied:** Setup, Deep Clone Product Settings selects a context definition (only
  `ProductDeepCloneContext` or one extended from it) and an expression set. Extend the context definition to carry
  custom fields or related objects, map them to SObject fields, define context tags on relationship nodes (not canonical
  nodes), and use expression set rules to transform values (for example a date set to today plus ten days). [Help: `ind.product_catalog_set_up_product_deep_clone`]
- **Limits:** whether a record-count limit applies (including nested bundles) is not stated in the 264 Help or dev
  guide. [Open: clone a bundle with many components, including a nested bundle, and record whether it is refused, at what size and with what message]
- **Other changes after cloning** (product code, active flag, dates) need a follow-up update, since only `Name` is overridable. [Dev guide: `connect-requests-deep-clone-input`]
- Not the same as quote cloning; see [quote-negotiation-rounds](../../quote-negotiation-rounds/SKILL.md) for sales transactions.
- [Open: loop `POST /connect/pcm/deep-clone` over several products, including a bundle with components and attributes,
  from a script; confirm each clone is complete (summary counts match the source), a forced failure on one product
  leaves the others intact, and compare with a single-call control]

## Two clone routes

Two routes; do not apply one's prerequisites to the other.

- **Product clone.** `/connect/pcm/deep-clone` is documented [Dev guide: `connect-resources-deep-clone`]
  and worked; no standard invocable route is documented. Same-org OAuth for it needs PKCE plus an
  Auth Provider secret. [M]
- **Quote clone** ([quote-negotiation-rounds](../../quote-negotiation-rounds/references/deep-clone.md)). An
  inactive entry fails the clone and leaves an empty Copy header; new entries give a missing-label
  `ProductDetailsNotFound` until the price book entry decision table is refreshed. [M]
