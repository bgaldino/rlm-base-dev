# MCP Tool Design: Apex Invocables as Server Tools

Sub-file of [SKILL.md](SKILL.md). How to write an `@InvocableMethod` so an AI client can
choose it, call it safely and read its errors, and how to bind it to a server. Binding
shapes and error text are measured on 264; design rules are guidance and say so.
Standard tag: [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

## Design rules (guidance)

1. **One intent per tool.** One `@InvocableMethod` per action a client would name (show,
   build, preview, submit). A client picks a tool from its name and description, so a
   "do everything" tool with a mode input is picked wrongly.
2. **Type and default every input.** Each `@InvocableVariable` description states the
   format (`YYYY-MM-DD`, a JSON example) and its default.
3. **Read-only tools write nothing.** Set `readOnly` on the tool (below) and do no DML.
4. **A destructive or structural write takes an explicit confirm input, default false.**
   Without it the tool refuses and returns what it would change, so the client can ask the
   user. Set `destructive` on the tool, too.
5. **Make a repeated call safe.** A second submit returns the existing result. Set
   `idempotent` on the tool.
6. **End each message with the next step**, and name what was kept or dropped.

## Binding styles

A tool binds through `McpServerToolApiDefinition` (`ApiSource`, `ApiIdentifier`, `Operation`).
Three sources accept a tool in 264: `CONNECT`, `CLASSIC` and `API_CATALOG`
[Core: core-264-public p4/264-patch ApiSource.java; McpServerToolApiDefinitionFunctions.java].

| Style | Identifier | Operation |
|---|---|---|
| `API_CATALOG` | `aa:apex-<Class>` | `<Class>` |
| `CLASSIC` | `/actions/custom/apex/<Class>` | `<Class>` |
| `CONNECT` | `<api-domain>-<api-sub-domain>`, lowercased | an operation of that API |

`aa` and `fa` are the Apex-action and Flow-action source prefixes
[Core: core-264-public p4/264-patch Source.java]. [Open: Flow identifier form and
operation not tested.] Deploy the class first, then the server.

- `McpServerDefinition` is deployable metadata **with its tools inline**: `tools` carries
  `apiDefinition` (`apiIdentifier`, `apiSource`, `operation`), `descriptionOverride`,
  `destructive`, `idempotent`, `openWorld`, `readOnly`, `returnDirect`, `toolName`,
  `toolTitle` and `uiResource`
  [Core: core-264-public p4/264-patch ComplexType_McpServerDefinition.xml, ComplexType_McpServerToolDefinition.xml].
  A source deploy of a server with one `API_CATALOG` tool created one `McpServerToolDefinition`
  and one `McpServerToolApiDefinition` (`API_CATALOG`, `aa:apex-<Class>`, `<Class>`) and
  stored `destructive=false`, `idempotent=true`, `readOnly=true`, `openWorld=false` and the
  description override. A second server with a `CLASSIC` tool on the same class was accepted
  the same way. [Measured]
- The server `DeveloperName` must start with a letter and allows only letters and digits.
  An underscore fails the deploy: "Server name must start with a letter, contain only
  alphanumeric characters, and be 2-40 characters long". [Measured] The 2-40 range comes
  from that message; the length boundaries were not probed.
- A tool name with a space and punctuation (`Bad Name!`) fails the deploy: "Name can only
  contain alphanumeric characters and underscores, and must be 1-64 characters long".
  [Measured] The 1-64 range comes from that message; the length boundaries were not
  probed. [Open: whether a tool name may start with a digit or underscore]
- A wrong identifier or operation fails the deploy, so a bad tool never lands:
  `No "aa:apex-<X>" identifier found for source "API_CATALOG"`, and
  `No operation "<op>" found for identifier "aa:apex-<Class>" from source "API_CATALOG".
  Valid operations for this identifier are [describe_<Class>, <Class>]`. [Measured]

A `CONNECT` tool (`revenue-transactionmanagement`, `placeSalesTransaction`) deployed the
same way and read back as one tool row and one binding row. [Measured] Metadata carries
tools for all three sources, so Foundations' own custom server binding through the Tooling
API (`tasks/rlm_mcp.py`) is that task's choice, not a platform limit.

## Errors a client can read

Throw a plain custom exception from an invocable, or return `success=false` with an
`errorMessage`. A plain exception reaches an invocable caller with its text:
`An Apex error occurred: <Class>.<Name>Exception: <message>`. [Measured, REST invocable
action call.] [Open: text as seen through an MCP `tools/call` not measured.] An
`AuraHandledException` thrown from the same invocable fails with
`System.LimitException: Can only throw this exception type from VisualForce or Aura
context`, and the message is lost. [Measured]

A controller shared with an Aura or LWC screen therefore needs both paths. Branch on
`Request.getCurrent().getQuiddity()`: `AURA` or `VF` throws `AuraHandledException`,
anything else throws the plain exception. An invocable called by REST reports
`INVOCABLE_ACTION`, and anonymous Apex reports `ANONYMOUS`. [Measured] Core sets
`INVOCABLE_ACTION` around an invocable run when no quiddity is already set
(`setQuiddityIfNull`) [Core: core-264-public p4/264-patch InvocableApex.java:295]. The
test therefore does not identify an MCP call, and should not try to.

## Description checklist

For each tool's `descriptionOverride`: when to use it; each input and its format; limits and
refusals; whether it writes; which tool to prefer over it; what to do next.
