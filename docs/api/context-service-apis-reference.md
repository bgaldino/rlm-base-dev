# Salesforce Context Service APIs - Complete Endpoint Reference
## Revenue Lifecycle Management API v68.0 (Winter '27)

This document provides a comprehensive reference of all REST API endpoints for the Salesforce Context Service APIs. **Provenance:** these five endpoints are documented in the 264 (v68.0) Industries Common Developer Guide, Context Service section (snapshot: `docs/salesforce/264/dev-guide-industries/`), not in the Revenue Management Developer Guide. Treat a live 264 org as ground truth over the guide. Endpoints are organized by functional area and include HTTP method, URI path, description, and notable request/response fields.

The Context Service is the backbone of Revenue Cloud's pricing and entitlement system. A context definition describes the input data structure for a pricing or configuration operation, and a context mapping binds Salesforce object fields to that structure. Together, they allow the pricing engine to hydrate a context instance at runtime — pulling account attributes, product characteristics, and transaction data into the input record that pricing procedures operate on.

---

## CONTEXT DEFINITION APIs

### 1. Create Context Definition (POST)
- **HTTP Method:** POST
- **URI Path:** `/connect/context-definitions`
- **Full URL:** `https://yourInstance.salesforce.com/services/data/v68.0/connect/context-definitions`
- **Description:** Create a context definition, clone an existing context definition (`sourceDefinitionId`), extend a standard (file-based) definition, or persist an entire context definition with its nodes and mappings (`payload`).
- **Available Version:** 59.0
- **Request Body Fields:**
  - `developerName` (String, Required): Developer name.
  - `name` (String, Required): Name of the context definition.
  - `startDate` (String, Required): Start date from when the context definition is valid.
  - `contextTtl` (Integer, Optional): Time to live (TTL) of the context.
  - `description` (String, Optional): Short description of the context definition.
  - `endDate` (String, Optional): End date until which the context definition is valid.
  - `isActive` (Boolean, Optional): Whether the context is active.
  - `payload` (String, Optional): JSON payload containing all the definitions and mappings.
  - `sourceDefinitionId` (String, Optional): Source context definition ID (to clone or extend).

---

### 2. List Context Definitions (GET)
- **HTTP Method:** GET
- **URI Path:** `/connect/context-definitions`
- **Full URL:** `https://yourInstance.salesforce.com/services/data/v68.0/connect/context-definitions`
- **Description:** Retrieve the context definitions in the org. Each entry returns the name, developer name, ID, active version ID, TTL, active and editable flags, start date, and audit fields.
- **Available Version:** 59.0

---

### 3. Get Context Definition (GET)
- **HTTP Method:** GET
- **URI Path:** `/connect/context-definitions/{contextDefinitionId}`
- **Full URL:** `https://yourInstance.salesforce.com/services/data/v68.0/connect/context-definitions/{{contextDefinitionId}}`
- **Description:** Query a context definition by ID. The same resource also supports PATCH (update) and DELETE.
- **Available Version:** 59.0
- **Path Parameters:**
  - `contextDefinitionId` (String, Required): ID of the context definition. Use `{{contextDefinitionId}}` from the Setup Runner.

---

## CONTEXT NODE APIs

Context nodes define the hierarchical structure within a context definition. Each node holds context attributes and can have child nodes.

### 4. Create Context Nodes (POST)
- **HTTP Method:** POST (the same resource supports PATCH to update nodes)
- **URI Path:** `/connect/context-definitions/{contextDefinitionId}/context-nodes`
- **Full URL:** `https://yourInstance.salesforce.com/services/data/v68.0/connect/context-definitions/{{contextDefinitionId}}/context-nodes`
- **Description:** Create context nodes in a context definition.
- **Available Version:** 59.0
- **Path Parameters:**
  - `contextDefinitionId` (String, Required): ID of the context definition. Use `{{contextDefinitionId}}`.
- **Request Body Fields:**
  - `contextNodes` (Context Nodes Input[], Required): List of context nodes, each containing:
    - `name` (String, Required): Name of the context node.
    - `contextNodeId` (String, Required per the property table; the create example omits it): ID of the context node.
    - `attributes` (Context Attributes Input[], Optional): List of context attributes. The doc example wraps them as `{"contextAttributes": [...]}` and `childNodes` as `{"contextNodes": [...]}`. Each attribute has `name`, `dataType` and `fieldType` (Required), `contextAttributeId` (Required per the table), and optional `domainSet`, `isKey`, `isValue` and `tags`.
    - `childNodes` (Context Nodes Input[], Optional): List of child context nodes.
    - `isTransposable` (Boolean, Optional): Whether the node is used for the transposable feature.
    - `parentNodeId` (String, Optional): ID of the parent context node.
    - `tags` (Context Tag Input[], Optional): List of context tags.

---

## CONTEXT MAPPING APIs

Context mappings bind context definition nodes and attributes to data sources, such as Salesforce objects, for hydration, persistence, association or translation.

### 5. Create Context Mappings (POST)
- **HTTP Method:** POST (the same resource supports PATCH to update mappings)
- **URI Path:** `/connect/context-definitions/{contextDefinitionId}/context-mappings`
- **Full URL:** `https://yourInstance.salesforce.com/services/data/v68.0/connect/context-definitions/{{contextDefinitionId}}/context-mappings`
- **Description:** Create context mappings for a context definition.
- **Available Version:** 59.0
- **Path Parameters:**
  - `contextDefinitionId` (String, Required): ID of the context definition. Use `{{contextDefinitionId}}`.
- **Request Body Fields:**
  - `contextMappings` (Context Mappings Input[], Required): List of context mappings, each containing:
    - `name` (String, Required): Name of the context mapping.
    - `contextMappingId` (String): ID of the context mapping, required for update. The property table marks it Required, but the create example omits it.
    - `description` (String, Optional): Description of the context mapping.
    - `isDefault` (Boolean, Optional): Whether this is the default mapping for the context definition.
    - `intents` (List<String>, Optional, 61.0+): Type of context mapping: `HYDRATION`, `PERSISTENCE`, `ASSOCIATION` or `TRANSLATION`.
    - `contextNodeMappings` (Context Node Mappings Input[], Optional): List of context node mappings.
  - `generateInputMappings` and `generateSObjectMappings` (Boolean): shown only in the doc's JSON example (both `false`); not in the property table.

---

## Context Service Architecture

### Key Concepts

**Context Definition** — The schema for a context instance. Defines what input data the pricing engine expects. Referenced by name in pricing procedure configurations and in the `contextDefinitionId` field of pricing API calls.

**Context Node** — A structural unit within a context definition. Nodes represent logical groupings (e.g., buyer attributes, product attributes, transaction attributes) that are populated independently.

**Context Mapping** — A binding rule that tells the runtime engine which Salesforce object field to read when populating a context attribute. Mappings eliminate the need to manually pass every field in every API call.

**Context Instance** — The runtime-hydrated record created when a pricing API call is executed. The instance contains the actual field values resolved by the mappings, which the pricing procedure then processes.

### Context Types in the Setup Runner

The Setup Runner populates four context variable sets, each corresponding to a different pricing scenario:

| Variable Prefix | Context Type | Use Case |
|-----------------|--------------|----------|
| `contextDefinitionId` | Default | Standard pricing context |
| `customContextDefinitionId` | Custom | Custom pricing rules |
| `cartContextDefinitionId` | Cart | eCommerce cart pricing |
| `pdContextDefinitionId` | Product Discovery | Catalog context |

Each has a paired context mapping ID (`contextMappingId`, `customContextMappingId`, `cartContextMappingId`, `pdContextMappingId`) and pricing procedure ID (`defaultPricingProcedureId`, `customPricingProcedureId`, `cartPricingProcedureId`, `pdPricingProcedureId`), populated by the Setup Runner.

---

## Typical Context Service Workflow

```
1. List Context Definitions  → Find the contextDefinitionId for your scenario
2. Get Context Definition    → Inspect the schema (nodes, mappings, attributes)
3. Pricing API call          → Pass contextDefinitionId + contextMappingId in the request body
                               (Runtime automatically hydrates the context instance)
```

For new context definitions (admin setup, not runtime):
```
1. Create Context Definition → name, developerName, startDate
2. Create Context Nodes      → Add structural nodes to the definition
3. Create Context Mappings   → Bind data sources to nodes and attributes
4. Configure Pricing Procedure → Reference the new definition
```

---

## Environment Variables Used

| Variable | Description | Set By |
|----------|-------------|--------|
| `{{_endpoint}}` | Salesforce org base URL | Manual setup |
| `{{version}}` | API version (e.g., `68.0`) | Manual setup |
| `{{contextDefinitionId}}` | Default context definition ID | Setup Runner |
| `{{contextMappingId}}` | Default context mapping ID | Setup Runner |
| `{{customContextDefinitionId}}` | Custom context definition ID | Setup Runner |
| `{{customContextMappingId}}` | Custom context mapping ID | Setup Runner |
| `{{cartContextDefinitionId}}` | Cart context definition ID | Setup Runner |
| `{{cartContextMappingId}}` | Cart context mapping ID | Setup Runner |
| `{{pdContextDefinitionId}}` | Product Discovery context definition ID | Setup Runner |
| `{{pdContextMappingId}}` | Product Discovery context mapping ID | Setup Runner |
| `{{defaultPricingProcedureId}}` | Default pricing procedure ID | Setup Runner |

---

## Related Domains

- **[Pricing APIs](pricing-business-apis-v68.md)** — All pricing calls consume context definitions and mappings. The `contextDefinitionId` and `contextMappingId` are required fields in most pricing requests.
- **[Product Discovery APIs](product-discovery-apis-reference.md)** — Product Discovery uses context to apply buyer-specific entitlements and pricing.
- **[Transaction Management APIs](transaction-management-apis-reference.md)** — Sales transactions use the pricing context to calculate line item prices.
- **[Usage Management APIs](usage-management-apis-reference.md)** — Usage-based pricing uses context to interpret consumption dimensions.

---

*Reference for: Agentforce Revenue Management APIs v68.0 (Winter '27) | Industries Common Developer Guide v264 (Context Service)*
