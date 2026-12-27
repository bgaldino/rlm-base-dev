# E2E Test Framework

End-to-end functional tests for Revenue Cloud (RLM) using Robot Framework + SeleniumLibrary. Validates the core sales workflow against a fully provisioned Salesforce org.

## Test Flow

**Quote-to-Order** (`quote_to_order.robot`) — full end-to-end flow. Two test cases share the
`Run Quote To Order Flow` keyword, and a third renews what the first one sold:

- **Quote To Order** — the flow below. The Order has no Contract, so the renewal Opportunity's
  ContractId stays blank.
- **Quote To Order With Contract** (tag `contract`) — the same flow, contract-first. Before the
  order is created, `Create Contract From Quote` clicks the Quote's **New Contract** action,
  which runs the `RLM_CreateContractFromQuote` flow. It checks the contract and renewal terms
  the flow set (12 months, 1 Annual term) and activates the Contract. It doesn't set the
  renewal term itself: the standard `createContract` action leaves it blank, and with no
  renewal term no renewal Opportunity is created, so patching it would hide a flow
  regression. The test then checks the Order carries the Contract. The keyword's
  `contract_price_option` argument (`None` by default, `Discount` or `Net Unit Price`) picks the
  flow's contract-price choice; with Discount or Net Unit Price it also requires an EndDate on
  every ContractItemPrice before activation. The test passes `Net Unit Price`
  (`${CONTRACT_PRICE_OPTION}`), so every priced line gets one.
- **Generate Renewal Quote** (tag `renewal`) — runs after Quote To Order and needs it to have
  passed. On that test's renewal Opportunity it clicks the repo's **Generate Renewal Quote**
  action (flow `RLM_CreateQuoteFromRenewalOpp`, `unpackaged/post_utils`) and confirms with
  **Create Quote**. It then checks the new quote on that Opportunity has a line for the bundle
  option whose `QuoteAction.Type` is `Renew`. It fails first if the Opportunity already has a
  quote, since the flow's repeat guard would then stop without one. Reset Test Account deletes
  the account's quotes but not its renewal Opportunities, so a rerun reaches the step with the
  earlier run's Opportunity and no quote. The action is on the Revenue Cloud app's Opportunity
  page only, so the keyword opens that app first.

```
Revenue Cloud App
  -> Reset Account (clear transactional data)
  -> Create Opportunity (QuickAction)
  -> Create Quote (QuickAction / Flow)
  -> Browse Catalogs -> Select Catalog -> Search Product -> Add -> Close
  -> Configure Bundle Line (row actions -> Configure -> tick option -> Save & Exit)
  -> Create Order (Select Single Order -> Finish)
  -> Activate Order (confirm dialog)
  -> Wait For Assets From Order (async poll, scoped to the order)
  -> Verify Renewal Opportunity Includes Product (async poll)   <- the issue #63 detector
```

`Verify Renewal Opportunity Includes Product` also checks the fields the flow copies onto the
renewal Opportunity it creates: ContractId and CurrencyIsoCode must equal the Order's, Type
must be `Existing Business`, and the Name must contain ` - Renewal - `. Only the contract-first
test exercises ContractId with a real value.

⚠ **The last step is not decoration.** The renewal Opportunity is written by
`RLM_CreateUpdateRenewalOpportunities`, a **PlatformEvent**-triggered flow: when it fails, the
Order still reaches `Activated`, no error toast appears and no `AsyncApexJob` is marked Failed.
Asserting the Order status therefore cannot detect that class of bug — asserting the flow's
**output** is the only thing that can.

The flow is also available as two modular tests that can be run independently:

**Setup Quote** (`setup_quote.robot`) — Part 1: Reset Account → Create Opportunity → Create Quote.
Can be run standalone to prepare a Quote for other tests.

**Order From Quote** (`order_from_quote.robot`) — Part 2: Add Products → Create Order → Activate Order → Verify Assets.
If no `QUOTE_ID` is provided, creates a fresh Quote automatically.

**Reset Account** (`reset_account.robot`) — Standalone utility to reset an Account before re-running tests.

**Line Editor Helpers** (`line_editor_helpers.robot`) — live checks for two line editor
keywords. Each test makes its own Opportunity and Quote on the test Account through the API, on
the standard price book, so it needs no account reset:

- **Quick Add Product** — `Add Product Via Quick Add` adds the bundle option product from the
  line editor's Add Product box twice and checks each line was saved: once from the box an
  empty quote already shows, once after clicking Add Product Row.
- **Create Group Ramp Schedule** — `Create Group Ramp Schedule` creates a 36-month Annual
  schedule with no trial and checks the parent group and its three ramped Yearly segments.
  Adding products to the segments is not automated: its segment-choice radio needs a real
  pointer click (`ramped-quotes/references/ui-group-ramp.md`).

## Repository Layout

```
robot/rlm-base/
  resources/
    E2ECommon.robot           # Shared keywords (navigation, shadow DOM, workflows)
    SalesforceAPI.py          # REST API keyword library (query, create, poll)
    ChromeOptionsHelper.py    # Headless Chrome options; ChromeDriver 158+ synthetic shadow fix
    ChromeDebugHelper.py      # Headed Chrome with CDP (port 9222)
    WebDriverManager.py       # ChromeDriver path resolution
    AnalyticsSetupHelper.py   # CRM Analytics enablement keyword library (Getting Started page)
    RecordActionHelper.py     # Record page actions ribbon click (Click Highlights Panel Action)
    SetupToggles.robot        # Keywords for Setup page toggles (e.g. Revenue Settings)
    SessionUrlGuard.py        # Authenticated navigation that keeps the session URL out of Robot logs
  variables/
    E2EVariables.robot        # Test data, timeouts, feature flags
  tests/e2e/
    quote_to_order.robot      # Full Quote-to-Order E2E tests (no contract, renewal quote, contract-first)
    line_editor_helpers.robot # Quick add and group ramp schedule helpers
    setup_quote.robot         # Part 1: Reset Account + Opportunity + Quote
    order_from_quote.robot    # Part 2: Add Products + Order + Activate + Verify
    reset_account.robot       # Account reset utility
  results/                    # Output (gitignored)
    e2e_<timestamp>/          # Timestamped run folder
      log.html, report.html, output.xml, *.png
tasks/
  rlm_robot_e2e.py            # CCI task wrapper (RunE2ETests)
```

## Prerequisites

### Environment

1. **CumulusCI** with Robot Framework dependencies installed:
   ```bash
   pipx runpip cumulusci install -r robot/requirements.txt
   ```
   Or run `cci task run validate_setup` which auto-installs them.

2. **Chrome browser** installed (headless or headed mode).

3. **A provisioned org** with `prepare_rlm_org` completed and `qb`, `utils`, `ux` and `sample_data` on (the defaults). The
   [build harness](../guides/build-harness.md#before-the-first-build) creates the org and builds it,
   and can `resume` a failed build:
   ```bash
   python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
   ```
   The report it prints at the end shows the org's CCI alias; pass that to `--org` below.
   The org lasts one day unless you raise `days` in a copy of the scenarios file. To use plain
   CumulusCI, which can't resume, run `cci flow run prepare_rlm_org --org <alias>` on a scratch org
   you created.

### Required Org State

- QuantumBit product catalog loaded (`qb=true` in project config)
- Built with `utils=true` (the default): Reset Account, Generate Renewal Quote and the `RLM_CreateContractFromQuote` flow ship in `unpackaged/post_utils`
- Built with `ux=true` (the default), which puts those actions on the pages
- Test Account exists (default: "Global Media" from sample data)
- Account must have the "Reset Account" QuickAction available, and the run must sign in as an admin with Modify All Data and View All Data: the action is hidden from anyone else, and the reset refuses them
- Browse Catalogs must be enabled on the Quote page

### Test Data Defaults (overridable)

| Variable | Default | Override |
|----------|---------|----------|
| `TEST_ACCOUNT_NAME` | Global Media | `-v TEST_ACCOUNT_NAME:"My Account"` |
| `TEST_CATALOG_NAME` | QuantumBit Software | `-v TEST_CATALOG_NAME:"My Catalog"` |
| `TEST_PRODUCT_NAME` | QuantumBit Complete Solution | `-v TEST_PRODUCT_NAME:"My Product"` |
| `TEST_BUNDLE_OPTION_NAME` | Software Maintenance | `-v TEST_BUNDLE_OPTION_NAME:"My Option"` |
| `TEST_BUNDLE_OPTION_TAB` | Maintenance & Support | `-v TEST_BUNDLE_OPTION_TAB:"My Tab"` |
| `ASYNC_TIMEOUT` | 180s | `-v ASYNC_TIMEOUT:300s` |
| `ASYNC_POLL_INTERVAL` | 10s | `-v ASYNC_POLL_INTERVAL:5s` |

## Running Tests

⚠ The `robot_e2e*` and modular `robot_*` tasks' **feature flags come from `cumulusci.yml` defaults, not from the org** — a TSO org still
gets `TSO:false`. Only `QB` is consumed by the suites today.

```bash
# The robot_e2e* and modular robot_* tasks below take --org <cci_alias>; without it,
# the CCI default org is used (robot_testdoc, CCI's own task, takes no org)

# Full Quote-to-Order flow (headless): no contract, renewal quote, contract-first
cci task run robot_e2e

# By tag: include_tags contract runs only the contract-first test; exclude_tags contract runs
# Quote To Order and Generate Renewal Quote (renewal needs Quote To Order in the same run)
cci task run robot_e2e -o include_tags contract
cci task run robot_e2e -o exclude_tags contract

# Full flow — headed with CDP debugging (connect via chrome://inspect)
cci task run robot_e2e_debug

# Full flow — headed with pause points for DOM inspection
cci task run robot_e2e_debug -o pause_for_recording true

# Part 1 only: Reset Account + Create Opportunity + Create Quote
cci task run robot_setup_quote

# Part 2 only: Add Products + Create Order + Activate + Verify Assets
cci task run robot_order_from_quote

# Reset Account only
cci task run robot_reset_account

# Line editor helpers (quick add, group ramp schedule), through the robot_e2e task
cci task run robot_e2e -o suite robot/rlm-base/tests/e2e/line_editor_helpers.robot

# Override test data (run Robot directly to pass --variable)
robot -v TEST_ACCOUNT_NAME:"Acme Corp" -v ORG_ALIAS:rlm-base__beta robot/rlm-base/tests/e2e   # SF CLI alias
```

### CCI Task Reference

| Task | Suite | Browser | Description |
|------|-------|---------|-------------|
| `robot_e2e` | `quote_to_order.robot` | Headless | Full Quote-to-Order flow: no contract, Generate Renewal Quote (tag `renewal`) and contract-first (tag `contract`). `-o suite <path>` runs another suite, e.g. `line_editor_helpers.robot` |
| `robot_e2e_debug` | `quote_to_order.robot` | Headed + CDP (port 9222) | Same flow, visible browser for debugging |
| `robot_setup_quote` | `setup_quote.robot` | Headed | Part 1: Reset Account + Opportunity + Quote |
| `robot_order_from_quote` | `order_from_quote.robot` | Headed | Part 2: Add Products + Order + Activate + Verify |
| `robot_reset_account` | `reset_account.robot` | Headed | Reset Account only |

### Output

Results are written to `robot/rlm-base/results/e2e_<YYYYMMDD_HHMMSS>/`:
- `log.html` — detailed step-by-step log with screenshots
- `report.html` — pass/fail summary
- `output.xml` — machine-readable results
- `e2e_*.png` — screenshots captured at each step

## Architecture Decisions

### Shadow DOM Traversal (the core challenge)

Salesforce Lightning Web Components (LWC) use shadow DOM extensively. Standard Selenium XPath selectors (`//button[text()='Save']`) cannot cross shadow DOM boundaries. This affects:

- Flow navigation bars (`flowruntime-navigation-bar` > `lightning-button` > shadow > `button`)
- Action ribbon buttons (`runtime_platform_actions-actions-ribbon` > `lightning-button` > shadow > `button`)
- Modals (`lightning-modal` > `lightning-modal-footer` > shadow > `slot` > `lightning-button` > shadow > `button`)
- Toast notifications (`lightning-notification-toast` > shadow > `button`)
- Browse Catalogs components (`runtime_industries_cpq-product-row` > shadow > `button`)

**Solution**: Recursive JavaScript traversal via `Execute JavaScript`. Every keyword that interacts with LWC components uses a `findAllButtons(root)` or `deepQueryAll(root, selector)` pattern:

```javascript
function findAllButtons(root) {
    var btns = [];
    var all = root.querySelectorAll('*');
    for (var i = 0; i < all.length; i++) {
        if (all[i].tagName === 'BUTTON') btns.push(all[i]);
        if (all[i].shadowRoot) btns = btns.concat(findAllButtons(all[i].shadowRoot));
    }
    return btns;
}
```

For slotted content (e.g., `lightning-modal-footer`), the `deepQueryAll` variant also traverses `slot.assignedElements()`.

**Why not UTAM?** Salesforce's UI Test Automation Model was evaluated and rejected:
- No CumulusCI integration (Robot Framework is CCI-native)
- No pre-built page objects for the components we need (flow modals, CPQ catalogs)
- JavaScript-only toolchain in a Python-centric project
- Enormous migration cost vs. fixing specific shadow DOM issues with JS helpers

### Keyword Architecture: XPath First, JS Fallback

Most keywords follow a three-tier strategy:

1. **XPath** — fast, works for light DOM and synthetic shadow (under ChromeDriver 158+ only because every browser the resources open calls `Allow Synthetic Shadow Element References`, `ChromeOptionsHelper.py`)
2. **Scoped JS** — searches within a specific component's shadow root
3. **Broad JS** — `findAllButtons(document)` as a last resort

This makes tests resilient across LWC rendering modes (synthetic vs. native shadow).

`Click Highlights Panel Action` is the exception: it is JavaScript only (`RecordActionHelper.py`). It waits until the highlights-panel actions ribbon keeps the same button nodes for 1.5 s, then clicks in the same call that re-checks them, in the ribbon or its "Show more actions" menu; there is no page-wide fallback. Record page actions depend on the app: open the Revenue Cloud app (`Navigate To App    Revenue Cloud`) before navigating to an Account, Quote or Order whose action you click.

### Composite Workflow Keywords

Test steps are composed from high-level keywords in E2ECommon.robot:

| Keyword | Description |
|---------|-------------|
| `Reset Test Account` | Navigate to Account, run Reset Account flow (open the Revenue Cloud app first: the action is on its Account page only, and shows only to admins with Modify All Data and View All Data) |
| `Create Opportunity From Account` | QuickAction + API lookup, returns Id |
| `Create Quote From Opportunity` | QuickAction flow + API lookup, returns Id |
| `Add Products Via Browse Catalogs` | Full catalog workflow (Price Book modal, catalog select, search, add, save). Retried once from a fresh page if no line is saved |
| `Create Order From Quote` | Create Order flow with single order selection, returns Id |
| `Activate Order` | Click Activate, confirm dialog, poll for status |
| `Confirm Modal Action` | Generic Aura modal footer button click with retry |
| `Generate Renewal Quote From Opportunity` | Opens the Revenue Cloud app, runs Generate Renewal Quote on a renewal Opportunity, returns the new quote's Id |
| `Verify Renewal Quote Renews Product` | Polls for a quote line of the product whose quote action is Renew |
| `Add Product Via Quick Add` | Line editor quick add: opens the Add Product box, searches (Enter), picks the result, saves, returns the new line's Id |
| `Create Group Ramp Schedule` | Create Ramp Schedule window: sets duration and Trial No, checks the preview, creates, verifies the segments via API, returns the parent group Id |

These keep the test file readable while encapsulating shadow DOM complexity in the resource file.

### Async Polling

Salesforce platform operations (Order activation, Asset creation) are asynchronous. The framework uses `Wait Until Keyword Succeeds` with configurable timeouts:

- **Record creation** — `Wait For Related Record Via API` polls a SOQL query until a record appears
- **Field value** — `Wait For Field Value Via API` polls until a field matches the expected value
- **Asset verification** — `Wait For Assets From Order` polls until an asset action records one of the order's products as its source, so assets from an earlier run don't count
- **Quote pricing** — `Wait For Quote Calculation` polls `Quote.CalculationStatus` (180s, every 5s)
  until it settles. It runs before Browse Catalogs, after the configurator, and before Create Order
  and New Contract (these need a priced quote). `RLM_CreateOrdersFromQuote` no longer checks the
  status itself, so starting Create Order mid-reprice fails with "the calculation status of the
  quote is invalid".
- **Quote readiness for Create Order** — `RLM_CreateOrdersFromQuote` stops at a screen that names what is
  missing unless the quote has a Bill To Contact, at least one line, and Bill To and Ship To street, city and
  country (formula `fxn_Quote_Ready_For_Ordering`). The shipped `RLM_Create_New_Quote` flow fills the Bill To
  Contact from the first contact on the account and the Bill To address from the account, so quotes built
  through it pass. A quote created some other way (API, Place Sales Transaction, a data load) does not get
  them: give the account a contact and set the Bill To Contact and addresses on the quote before ordering.

Default: 180s timeout, 10s poll interval.

#### Platform transients: one retry, logged

On a fresh 264 build, Revenue Cloud intermittently fails a step the test did nothing wrong in.
Each such step is retried once, logged as a Robot `WARN` (with the first attempt's error where there is one) so the
rate stays visible in the report, and a second failure fails the test. Each pricing wait reprices
at most once; the reprice that clears a quote before a retry doesn't reprice again:

| Symptom | Retry |
|---------|-------|
| Quote ends `SaveFailedOrIncomplete`, `TaxCalculationFailed` or another `*Failed` status | `Wait For Quote Calculation` reprices once (Place Sales Transaction, `pricingPref: Force`) and waits again |
| Browse Catalogs lists no products ("Something went wrong when calculating product prices"), or an Add saves nothing | `Add Products Via Browse Catalogs` reprices the quote, checks the API, then repeats the catalog pass from a fresh page |
| Configurator shows "Something went wrong while hydrating the context", or Save & Exit saves no option line | `Configure Bundle Line` reprices the quote, checks the API (a late save means the first pass landed), then repeats the configurator pass from a fresh page |
| Create Order produces no Order within 45s (intermittent `createOrdersFromQuote` gack) | `Create Order From Quote` reruns the flow once (the single-order method creates the order synchronously, so 45s with none means the attempt failed) |
| New Contract flow shows "The contract could not be created" | `Create Contract From Quote` reruns the flow, only when that message is on screen |
| No assets from the order 90s after activation (no assetization job started) | `Wait For Assets From Order` calls `createOrUpdateAssetFromOrder` once and keeps waiting (needs Assetize Order, granted via `RLM_PSL`; a refusal is logged and the wait goes on) |

A failed catalog or configurator step leaves the quote failed too (`SaveFailedOrIncomplete`), and
repeating the step onto it fails the same way, so those two retries start by repricing the quote
(`pricingPref: Force`) and waiting for it to settle.

Right after Save & Exit, `CalculationStatus` can still read the previous settled status (`CompletedWithPricing`, or `CompletedWithTax` where estimated tax is on), so
`Configure Bundle Line` doesn't trust it alone: the pass only counts once the API shows the option's
quote line. That proves the save landed, not that repricing started; what lets repricing begin
before Create Order checks the status again is time (a fixed 8s, then the navigation), so a reprice
that starts much later would still be missed. The recovery reprice itself is synchronous (Place
Sales Transaction returned with the quote repriced in every one of ~500 probe calls), so the status
read after it is the new one.

Residual risks: if a catalog Add that looked lost saves more than about a minute later, after the
retry's API check, the retried pass adds the bundle a second time. And when `order_from_quote.robot`
is given a `QUOTE_ID` that already carries the product, that existing line satisfies the retry's
API check, so a failed catalog pass isn't retried and adds nothing.

The one detailed error captured so far (live 2026-10-13, from a repeated-reprice probe through
the API) was `ContextBuilderException: Lifecycle hook 'postContextCommit' failed in strict mode:
Index: 0`.

### Price Book Modal Race Condition

After clicking Browse Catalogs, a "Choose Price Book" modal may appear. Its render timing is unpredictable — it can appear before or after the catalog datatable. The fix:

- `_Dismiss Price Book Modal If Present` is called inside the `_Dismiss Or Select Catalog` retry loop
- If the modal appears late, it's dismissed on the next retry iteration
- Uses `deepQueryAll` with slot traversal because the modal's Save button is inside nested shadow DOM + slotted content

### LWC Input Handling

Setting values on LWC input components requires the native HTMLInputElement setter to trigger reactivity:

```javascript
var nativeSetter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
nativeSetter.call(input, value);
input.dispatchEvent(new Event('input', {bubbles: true, composed: true}));
```

For pressing Enter, Selenium's `Press Keys RETURN` is used instead of JS `KeyboardEvent` dispatch, which LWC components often ignore.

## Extending the Framework

### Adding a New Test

1. Create `robot/rlm-base/tests/e2e/my_test.robot`
2. Import shared resources:
   ```robot
   Resource    ../../resources/E2ECommon.robot
   Resource    ../../variables/E2EVariables.robot
   ```
3. Use `Lookup Test Account` in suite setup
4. Compose test steps from existing keywords

### Adding a New Workflow Keyword

Add to the `# -- Composite Workflow Keywords` section of `E2ECommon.robot`:

```robot
My New Workflow
    [Documentation]    Description of what this does.
    [Arguments]    ${record_id}
    Navigate To Record    MyObject    ${record_id}
    Click Highlights Panel Action    My Action
    Advance Through Flow Screens
    Dismiss Toast If Present
```

### Interacting with New LWC Components

If a component uses shadow DOM, follow this pattern:

```robot
_My Internal Keyword
    ${result}=    Execute JavaScript
    ...    return (function(){
    ...        function findAll(root, tag) {
    ...            var found = [];
    ...            var all = root.querySelectorAll('*');
    ...            for (var i = 0; i < all.length; i++) {
    ...                if (all[i].tagName === tag) found.push(all[i]);
    ...                if (all[i].shadowRoot) found = found.concat(findAll(all[i].shadowRoot, tag));
    ...            }
    ...            return found;
    ...        }
    ...        /* Your component-specific logic here */
    ...        return 'result';
    ...    })()
```

Key rules:
- Always use `Wait Until Keyword Succeeds` for retryable operations
- Set `composed: true` on events that need to cross shadow boundaries
- Check `offsetParent !== null` to filter hidden elements
- For slotted content, use `slot.assignedElements({flatten: true})`
- Prefix internal keywords with `_` (Robot Framework convention for private keywords)

### Adding a New CCI Task

In `cumulusci.yml`:

```yaml
robot_my_test:
  group: E2E Testing
  description: >
    Description of what this test validates.
  class_path: tasks.rlm_robot_e2e.RunE2ETests
  options:
    suite: robot/rlm-base/tests/e2e/my_test.robot
    outputdir: robot/rlm-base/results
    headed: true
```

### Debugging Tips

- **CDP debugging** — headed mode opens Chrome with remote debugging on port 9222. Connect via `chrome://inspect` or paste the CDP WebSocket URL from the test log.
- **Pause points** — use `Pause For Recording If Enabled` at any step; requires `-o pause_for_recording true`. When a pause is hit, the terminal shows a banner with the message and CDP URL. Press Enter to resume:
  ```
  ============================================================
    PAUSED: About to Browse Catalogs and add products.
    CDP: ws://127.0.0.1:9222/devtools/browser/abc123
  ============================================================
    Press Enter to resume...
    RESUMED
  ============================================================
  ```
  Pause points are placed before each major step (Reset, Create Opportunity, Create Quote, Browse Catalogs, Create Order, Activate Order) and after final verification. They have no effect in headless mode (`PAUSE_FOR_RECORDING` defaults to `false`).
- **Screenshots** — every step captures a screenshot; check `results/e2e_<timestamp>/log.html`.
- **Shadow DOM inspection** — in Chrome DevTools, enable "Show user agent shadow DOM" in Settings to see shadow roots in the Elements panel.
- **Test isolation** — `cci task run robot_reset_account --org beta` to clear transactional data before re-running.
- **`*_retry` screenshots are NOT failures** — the configurator's menu items, tabs and footer each miss on their first attempt and succeed on a retry. `configurator_tab_retry.png` in a results folder is normal for a passing run.

## Keyword Reference (E2ECommon.robot)

### Navigation
| Keyword | Arguments | Description |
|---------|-----------|-------------|
| `Navigate To App` | app_name | Opens a Lightning app by display name |
| `Navigate To Account` | account_id | Opens Account record page |
| `Navigate To Opportunity` | opportunity_id | Opens Opportunity record page |
| `Navigate To Quote` | quote_id | Opens Quote record page |
| `Navigate To Order` | order_id | Opens Order record page |
| `Click Record Page Tab` | tab_label | Clicks a tab on a record page |

### Actions
| Keyword | Arguments | Description |
|---------|-----------|-------------|
| `Click Highlights Panel Action` | action_label | Clicks a button/menu item in the highlights panel |
| `Save Modal` | button_label=Save | Clicks a button in a modal (shadow DOM aware) |
| `Advance Through Flow Screens` | | Iterates through flow screens clicking Next/Finish/Done |
| `Confirm Modal Action` | button_label=Activate | Clicks a confirmation button in a modal footer |

### Browse Catalogs
| Keyword | Arguments | Description |
|---------|-----------|-------------|
| `Click Browse Catalogs` | | Clicks Browse Catalogs, handles Price Book modal |
| `Select Catalog By Name` | catalog_name | Ensures the catalog is active. The current UI lands **pre-selected** with a combobox — only the legacy radio path clicks Next |
| `Search Product In Catalog` | product_name | Types product name + presses Enter |
| `Add Product By Name` | product_name | Clicks Add in the matching product's own row (the rows sit several shadow roots deep; there is no page-wide fallback). The line is saved asynchronously, not at the click |
| `Click Save Quote In Catalog` | quote_id, product_name | Commits and closes. Clicks legacy **Save Quote** if present, otherwise **Close**. It waits up to 60s, via the API, for the product's saved quote line: after Save Quote, or before Close, since closing before the save lands discards it |

### Bundle Configurator
| Keyword | Arguments | Description |
|---------|-----------|-------------|
| `Configure Bundle Line` | quote_id, line_name, option_name, tab_label= | Opens the configurator on a bundle **parent** line, ticks an option, commits with **Save & Exit**, then waits for the option's quote line (via the API) and a priced quote. Retried once from a fresh page |

⚠ The configurator is reached from the **row-level actions dropdown on the right of each line**
("Show Actions" → Configure) — not a gear icon. **Configure the bundle parent only.** The DOM
contract (ag-Grid split containers correlated by vertical position, which the keyword still
does; on 264 the `row-id` is shared across them and is the preferred address — async menu
render, shadow-boundary text) is documented in
`skills/robot-testing/references/patterns.md`.

### Async / API
| Keyword | Arguments | Description |
|---------|-----------|-------------|
| `Wait For Field Value Via API` | sobject, record_id, field_name, expected_value | Polls until field matches |
| `Wait For Related Record Via API` | soql | Polls until SOQL returns a record, returns Id |
| `Wait For Assets From Order` | order_id, first_wait=90s | Polls until an asset action records one of the order's products as its source; after `first_wait`, requests assetization once directly, then keeps polling |
| `Wait For Quote Calculation` | quote_id, require_priced=False, timeout=180s, reprice=True | Polls `Quote.CalculationStatus` until settled; with `require_priced`, until `CompletedWithPricing`, `CompletedWithTax` or `TaxCalculationSuccess`. A failed status gets one reprice (unless `reprice` is off), then fails |
| `Lookup Test Account` | | Queries Account by TEST_ACCOUNT_NAME, sets ACCOUNT_ID |

### Utilities
| Keyword | Arguments | Description |
|---------|-----------|-------------|
| `Dismiss Toast If Present` | | Closes any visible toast messages |
| `Capture Step Screenshot` | step_name | Captures a numbered screenshot |
| `Pause For Recording If Enabled` | message | Pauses for DOM inspection (when enabled) |
