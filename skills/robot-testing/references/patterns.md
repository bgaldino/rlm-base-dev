# Robot Framework — Patterns & Reference

Detailed patterns for Robot Framework tests in this repository.

Tags dated 2026-11-29: "fresh scratch" is the org of the first group-ramp runs; "second fresh scratch" is a later fresh default build the same day.

---

## Contents

- [Repository Structure](#repository-structure)
- [CCI Task Wiring](#cci-task-wiring)
- [Python Wrapper Pattern](#python-wrapper-pattern)
- [Authentication](#authentication)
- [Shadow DOM Traversal](#shadow-dom-traversal)
- [LWC Reactivity — Native Setter](#lwc-reactivity--native-setter)
- [Multi-Tier Fallback Pattern](#multi-tier-fallback-pattern)
- [E2E Keyword Groups (E2ECommon.robot)](#e2e-keyword-groups-e2ecommonrobot)
- [Quote line grid (ag-Grid) — vertical-position correlation (what `_Open Line Action Menu` does)](#quote-line-grid-ag-grid--vertical-position-correlation-what-_open-line-action-menu-does)
- [Sales Transaction Line Editor (STLE) grid — editing cells](#sales-transaction-line-editor-stle-grid--editing-cells)
- [Ramp segment choice (Browse Catalogs from a ramp segment)](#ramp-segment-choice-browse-catalogs-from-a-ramp-segment)
- [⚠ `Execute JavaScript` continuation lines are joined WITHOUT newlines](#-execute-javascript-continuation-lines-are-joined-without-newlines)
- [Variables](#variables)
- [Naming Conventions](#naming-conventions)
- [Writing New Tests](#writing-new-tests)
- [Salesforce Interaction Layers](#salesforce-interaction-layers)

## Repository Structure

```
robot/rlm-base/
├── tests/
│   ├── e2e/                          # E2E functional tests
│   │   ├── quote_to_order.robot
│   │   ├── setup_quote.robot
│   │   ├── order_from_quote.robot
│   │   └── reset_account.robot
│   └── setup/                        # Org setup automation
│       ├── configure_revenue_settings.robot
│       ├── configure_core_pricing_setup.robot
│       ├── configure_product_discovery_settings.robot
│       ├── enable_analytics.robot
│       ├── enable_clm_context_service.robot
│       ├── enable_document_builder.robot
│       ├── enable_constraints_settings.robot
│       ├── enable_timeline.robot
│       ├── read_default_pricing_procedure.robot
│       └── reorder_app_launcher.robot
├── resources/
│   ├── E2ECommon.robot               # main E2E keywords
│   ├── SetupToggles.robot            # ~320 lines — setup toggle keywords
│   ├── SalesforceAPI.py              # REST API keywords (SOQL, DML)
│   ├── ChromeOptionsHelper.py        # Headless Chrome options; ChromeDriver 158+ synthetic shadow fix
│   ├── ChromeDebugHelper.py          # Headed Chrome + CDP
│   ├── AnalyticsSetupHelper.py       # Enable CRM Analytics button (JS only, no WebDriver lookups)
│   ├── RecordActionHelper.py         # Record page actions ribbon click (JS only, settle then click)
│   └── WebDriverManager.py           # ChromeDriver path resolution
├── variables/
│   ├── E2EVariables.robot            # Test data + feature flags
│   └── SetupVariables.robot          # Setup page URLs + toggle labels
└── results/                          # Test output (gitignored)
```

---

## CCI Task Wiring

### Setup tasks (run during `prepare_rlm_org`)

| CCI Task | Python Class | Suite |
|----------|-------------|-------|
| `configure_revenue_settings` | `ConfigureRevenueSettings` | `robot/rlm-base/tests/setup/configure_revenue_settings.robot` |
| `configure_core_pricing_setup` | `ConfigureCorePricingSetup` | `robot/rlm-base/tests/setup/configure_core_pricing_setup.robot` |
| `configure_product_discovery_settings` | `ConfigureProductDiscoverySettings` | `robot/rlm-base/tests/setup/configure_product_discovery_settings.robot` |
| `enable_analytics_replication` | `EnableAnalyticsReplication` | `robot/rlm-base/tests/setup/enable_analytics.robot` (clicks "Enable CRM Analytics" on `InsightsSetupGettingStarted/home` via in-page JS that walks shadow roots; legacy `InsightsSetupSettings` VF iframe removed in 262+) |
| `enable_clm_context_service` | `EnableClmContextService` | `robot/rlm-base/tests/setup/enable_clm_context_service.robot` (runs when `clm` is on, as step 1 of `extend_context_definitions`) |
| `enable_document_builder_toggle` | `EnableDocumentBuilderToggle` | `scripts/setup_ui/enable_document_builder.py` (Playwright), or `robot/rlm-base/tests/setup/enable_document_builder.robot` when Playwright isn't installed; see [setup-ui-playwright.md](setup-ui-playwright.md) |
| `enable_revenue_insights` | `EnableRevenueInsights` | `scripts/setup_ui/enable_revenue_insights.py` (Playwright only; no Robot suite, a warning without Playwright); see [setup-ui-playwright.md](setup-ui-playwright.md) |
| `enable_constraints_settings` | `EnableConstraintsSettings` | `robot/rlm-base/tests/setup/enable_constraints_settings.robot` |
| `enable_timeline` | `EnableTimeline` | `robot/rlm-base/tests/setup/enable_timeline.robot` |
| `reorder_app_launcher` | `ReorderAppLauncher` | `robot/rlm-base/tests/setup/reorder_app_launcher.robot` |

`configure_revenue_settings` (in every build, when no `pricing_procedure` option is passed) and, on demand,
`check_default_pricing_procedure` (`CheckDefaultPricingProcedure`), the three promotions setup tasks and
`remove_promotion_execution_step` read the default pricing procedure with `robot/rlm-base/tests/setup/read_default_pricing_procedure.robot`.

### E2E tasks (run on demand)

| CCI Task | Suite | Mode |
|----------|-------|------|
| `robot_e2e` | `robot/rlm-base/tests/e2e/quote_to_order.robot` | Headless |
| `robot_e2e_debug` | `robot/rlm-base/tests/e2e/quote_to_order.robot` | Headed + CDP |
| `robot_setup_quote` | `robot/rlm-base/tests/e2e/setup_quote.robot` | Headed |
| `robot_order_from_quote` | `robot/rlm-base/tests/e2e/order_from_quote.robot` | Headed |
| `robot_reset_account` | `robot/rlm-base/tests/e2e/reset_account.robot` | Headed |

---

## Python Wrapper Pattern

All Robot task wrappers follow this structure:

1. Resolve org username from `self.org_config.username`
2. Call `check_urllib3_for_robot()` from `tasks.robot_utils`
3. Build: `[sys.executable, "-m", "robot", "--variable", "ORG_ALIAS:{username}"]`
4. Pass task options as `--variable` args, and `robot_results_dir(...)` from `tasks.robot_utils` as `--outputdir`, so each run keeps its own results (E2E: its own `e2e_<timestamp>` folder)
5. E2E wrappers also pass feature flags from `project__custom`
6. Run via `subprocess.run(cmd, cwd=str(repo_root))`. Setup wrappers, not E2E ones, also add `*scratch_org_arguments(self.org_config)` (`tasks.robot_utils`) to the command, for every org: a setup suite needs it when Salesforce asks for a new password, and it passes `SCRATCH_ORG` empty for an org that is not a scratch org
7. Raise `RuntimeError` on non-zero exit

---

## Authentication

All tests authenticate via `sf org open --url-only`, through the guarded keyword:

```robot
Navigate To Authenticated Page    /lightning/app/c__RLM_Revenue_Cloud
# or, in setup suites: Open Setup Page    /lightning/setup/RevenueSettings/home
```

**Security:** the frontdoor URL never enters Robot. `SessionUrlGuard.py` fetches it,
navigates with the log level at `NONE` and redacts failures, so no session token reaches
`output.xml`/`log.html`. Never run `sf org open --url-only` with `Run Process` and keep the
result in a variable. See `SKILL.md` → Session URLs.

---

## Shadow DOM Traversal

Salesforce Lightning uses LWC synthetic shadow DOM. Standard Selenium
locators and XPath cannot pierce shadow boundaries. The repo uses recursive
JavaScript traversal via two canonical helper functions shared as Robot
variables (prepend them to `Execute JavaScript` blocks that need them).

### Shared helpers (Robot variables)

Define in `*** Variables ***` and prepend to JS blocks that need them:

```robot
# Find single element — depth-limited to 6 shadow levels
${_JS_FIND_EL}    function findEl(root, sel, d) { if (d > 6) return null; var el = root.querySelector(sel); if (el) return el; var all = root.querySelectorAll('*'); for (var i=0;i<all.length;i++){if(all[i].shadowRoot){var f=findEl(all[i].shadowRoot,sel,d+1);if(f)return f;}} return null; }

# Find all elements matching selector (used for options, pills, etc.)
# Define inline in JS block as a named function expression — see examples below
```

### findEl usage in Execute JavaScript

```robot
${result}=    Execute JavaScript
...    ${_JS_FIND_EL}
...    return (function(targetValue) {
...        var el = findEl(document, 'lightning-combobox[data-id="myField"]', 0);
...        if (!el) return 'not_found';
...        ...
...    })(arguments[0])
...    ARGUMENTS    ${my_var}
```

### findAll (inline variant for collecting multiple elements)

```javascript
function findAll(root, sel, d, acc) {
    if (d > 6) return;
    root.querySelectorAll(sel).forEach(function(el){acc.push(el);});
    root.querySelectorAll('*').forEach(function(el){if(el.shadowRoot)findAll(el.shadowRoot,sel,d+1,acc);});
}
var items = []; findAll(document, '[role="option"]', 0, items);
```

### Lightning combobox interaction pattern

Salesforce comboboxes have a 3-level shadow structure:
`lightning-combobox` → shadowRoot → `lightning-base-combobox` → shadowRoot → `button[role="combobox"]`

Options are `lightning-base-combobox-item[role="option"]` with text in their own shadow roots.

Find the combobox by its `data-id`, as below, or by its class where it has none:
`lightning-combobox.procedure-combobox`. [Repo: robot/rlm-base/tests/setup/configure_core_pricing_setup.robot]

```robot
# Step 1: open the dropdown
${open_result}=    Execute JavaScript
...    ${_JS_FIND_EL}
...    return (function() {
...        var lc = findEl(document, 'lightning-combobox[data-id="myField"]', 0);
...        if (!lc) return 'combobox_not_found';
...        var lbc = lc.shadowRoot && lc.shadowRoot.querySelector('lightning-base-combobox');
...        if (!lbc) return 'page_not_ready';
...        var btn = lbc.shadowRoot && lbc.shadowRoot.querySelector('button[role="combobox"]');
...        if (!btn) return 'page_not_ready';
...        btn.click(); return 'opened';
...    })()

# Step 2: click the matching option
${select_result}=    Execute JavaScript
...    return (function(targetValue) {
...        function findAll(root, sel, d, acc) {
...            if (d > 6) return;
...            root.querySelectorAll(sel).forEach(function(el){acc.push(el);});
...            root.querySelectorAll('*').forEach(function(el){if(el.shadowRoot)findAll(el.shadowRoot,sel,d+1,acc);});
...        }
...        var opts = []; findAll(document, '[role="option"]', 0, opts);
...        for (var i=0; i<opts.length; i++) {
...            var text = opts[i].shadowRoot ? opts[i].shadowRoot.textContent.trim() : opts[i].textContent.trim();
...            if (text === targetValue) { opts[i].click(); return 'clicked'; }
...        }
...        return 'not_found';
...    })(arguments[0])
...    ARGUMENTS    ${target_value}
```

### Toggle interaction (SetupToggles.robot)

Lightning toggles nest two shadow levels:
`lightning-input` → shadowRoot → `lightning-primitive-input-toggle` → shadowRoot → `input[role="switch"]`

Plain checkboxes (`input[type="checkbox"]` in light DOM) also exist — check `lightning-input` first
at each DOM depth; only fall back to plain inputs when no `lightning-input` is found at that depth.
Always click the wrapping `<label>` (not the raw `<input>`) to trigger LWC save handlers:

```javascript
(pi.closest('label') || pi).click();
```

### Render timing — Wait Until Keyword Succeeds

Some setup pages (e.g. CorePricingSetup) render LWC components slowly. Return a
`'page_not_ready'` sentinel from JS when the expected element is absent, then use
`Wait Until Keyword Succeeds` to retry:

```robot
${result}=    Wait Until Keyword Succeeds    20s    3s    _My Helper Keyword    ${arg}
...

_My Helper Keyword
    [Arguments]    ${arg}
    ${result}=    Execute JavaScript    ...
    Should Not Be Equal    ${result}    page_not_ready
    ...    msg=Page LWC components not yet rendered; retrying...
    RETURN    ${result}
```

Start from these times, and raise them where a page is measured to be slower:

```robot
# A UI element
Wait Until Keyword Succeeds    15s    2s    _My Helper Keyword    ${arg}
# Asynchronous work, such as order activation or asset creation (180s and 10s by default)
Wait Until Keyword Succeeds    ${ASYNC_TIMEOUT}    ${ASYNC_POLL_INTERVAL}    _My Record Check    ${record_id}
```

Return `'page_not_ready'` from JS for: element absent, inner shadow not yet rendered (`lbc_not_found`,
`btn_not_found`), or no pills/content found at all.

### Platform transients — one logged retry of the whole step

Render retries (above) wait for the page. A different failure class is the platform itself failing
a step the test did nothing wrong in: a quote left `SaveFailedOrIncomplete`, a catalog with no
products, "Something went wrong while hydrating the context", "The contract could not be created".
Waiting longer never clears these, and a fresh attempt usually does. E2ECommon handles them with
**one** retry of the whole step. Most steps run a `_<Step> Once` keyword under `Run Keyword And
Ignore Error`, then once more unwrapped; `Wait For Quote Calculation` reprices inside the keyword,
`Create Contract From Quote` reruns only when the flow's error is on screen, `Create Order From
Quote` reruns only when no Order exists 45s later, and `Wait For Assets From Order` requests
assetization once. Each:

- logs a Robot `WARN` (with the first attempt's error where there is one), so the report still
  shows how often, and how, the platform failed;
- checks the API before repeating a step that creates or changes data, so a save that landed late
  isn't repeated (a save landing after that check still can be), and a configurator pass on an
  unchanged configuration doesn't meet a disabled "Save & Exit";
- treats success as **API state**, not UI state or `CalculationStatus` alone (right after a save,
  the status still reads the previous settled status);
- never nests recoveries: the reprice that clears a quote before a retry doesn't reprice again.

See `Wait For Quote Calculation`, `Add Products Via Browse Catalogs`, `Configure Bundle Line`,
`Create Order From Quote`, `Create Contract From Quote` and `Wait For Assets From Order`, and the table in `docs/features/e2e-test-framework.md` → Async Polling.

---

## LWC Reactivity — Native Setter

Standard `input_text` doesn't trigger LWC change detection. Use:

```javascript
var nativeSetter = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype, 'value'
).set;
nativeSetter.call(input, '${search_text}');
input.dispatchEvent(new Event('input', {bubbles: true, composed: true}));
input.dispatchEvent(new Event('change', {bubbles: true, composed: true}));
```

`composed: true` is essential for crossing shadow DOM boundaries.

---

## Multi-Tier Fallback Pattern

Most interaction keywords try strategies in order:
1. Standard Selenium XPath (fast, works outside shadow DOM)
2. Scoped XPath (within parent `<li>`, `<section>`, `@role='row'`)
3. Shadow DOM JavaScript (recursive traversal)
4. JS click (`arguments[0].click()`) when Selenium click is intercepted

---

## E2E Keyword Groups (E2ECommon.robot)

| Group | Key Keywords |
|-------|-------------|
| Browser | `Open Browser For E2E`, `Close Browser For E2E` |
| Navigation | `Navigate To App`, `Navigate To Record`, `Navigate To Authenticated Page` |
| Modals | `Wait For Modal`, `Fill Modal Field`, `Select Modal Picklist Value`, `Save Modal` |
| Flows | `Advance Through Flow Screens` |
| Browse Catalogs | `Click Browse Catalogs`, `Select Catalog By Name`, `Search Product In Catalog`, `Add Product By Name` |
| Composite | `Reset Test Account`, `Create Opportunity From Account`, `Create Quote From Opportunity`, `Create Order From Quote`, `Activate Order` |
| Bundle Configurator | `Configure Bundle Line` (+ internals `_Open Line Action Menu`, `_Click Line Action`, `_Select Configurator Tab`, `_Select Configurator Option`, `_Commit Configurator`) |
| Async | `Wait For Field Value Via API`, `Wait For Related Record Via API`, `Wait For Quote Calculation`, `Wait For Assets From Order`, `Verify Renewal Opportunity Includes Product` |
| Utilities | `Capture Step Screenshot`, `Dismiss Toast If Present`, `Pause For Recording If Enabled` |

---

## Quote line grid (ag-Grid) — vertical-position correlation (what `_Open Line Action Menu` does)

The Quote/Order line grid is **ag-Grid**, split into separate PINNED-LEFT / CENTER row
containers per visual row (pinned-left carries the product name; the row-action control lives
in a different `div[role="row"]` container at the row's far right). **Row-id joining across
those sections does not work here** — the pinned-left row's `row-id`/`row-index` is not shared
by (or reachable from the same shadow-DOM subtree as) the far-right container, despite being
standard ag-Grid behavior elsewhere. **Superseded on 264:** this is the same STLE component, and
all three containers share the `row-id` inside its shadow root [Measured: 2026-11-29, 264, scratch
org]; prefer the STLE section's `row-id`/`col-id` addressing for new keywords. The position search
below is what `_Open Line Action Menu` still does: find the product-name row, take its **vertical
center** (`getBoundingClientRect()`, not `top`), then search the entire document (all shadow
roots) for a clickable element whose own vertical center is within ~15px of it — this works
regardless of which section container the element actually renders in.

A search of the whole document by position must skip candidates whose computed `visibility` is
`hidden`: Lightning keeps hidden panels (`slds-hidden`, such as the line table's hidden split-screen
side panel) laid out with real bounding rects, so a nonzero width and height does not prove an
element is visible, and Selenium raises `ElementNotInteractableException` on it [Measured:
2026-11-29, 264, scratch org]. Apply that filter after the hover, not before: before it, the real
trigger can still be hidden.

⚠ **`ag-row-level-0` does NOT identify a bundle parent — the grid is FLAT.** Every row, children
included, is level 0. Match on the product name, never on hierarchy level.

Row action trigger: a plain `<button>` at the row's far right (`left > innerWidth * 0.6`): the
clickable is the `button` inside `lightning-button-menu`'s shadow root
(`runtime_rca-aggrid-row-action` > `lightning-button-menu` > `button`), not the
`lightning-button-menu` host. It was recorded as `visibility:hidden` until the row is hovered
(CSS `:hover`-gated); dispatch a genuine `Mouse Over` on the row *before* searching for it, not
after — searching first and hovering only on success is circular. On a 264 scratch org on
2026-11-29, with nothing under the pointer, the button read `visibility: visible` on every row,
and a WebDriver element click (`Click Element`, no Mouse Over) opened the menu; element click
itself moves the pointer onto the element, so that run does not show a click with no hover at
all [Measured: 2026-11-29, 264, scratch org]. Keep the Mouse Over: it costs nothing. `icon-name` is
not a reliable discriminator (the disclosure toggle can report the same empty value); position
is. Items are `lightning-menu-item` → `a[role="menuitem"]` (**View / Clone / Configure /
Delete**).

⚠ **Menu items render ASYNCHRONOUSLY** — querying in the same JS tick as the trigger click
returns zero items. Opening the menu and clicking an item must be **separate retried keywords**.

⚠ **A raw JS `.click()` is not equivalent to a real click** — it skips visibility checks and
dispatches an untrusted event some LWC/Aura components reject. Return the DOM element itself
(Robot/Selenium wraps it as a WebElement) and use native `Click Element` after `scrollIntoView`.

### Product configurator (a modal, not a navigation)

`lightning-overlay-container` → `lightning-modal` → `runtime_revenue_configurator-container`.

- Tabs: `a[role="tab"][data-label="<Group Name>"]`
- Options: `runtime_industries_cfg-option` (each has `data-option-id` and a checkbox)
- Commit: `button` with text **`Save & Exit`** — saves *and* closes; there is no separate close
- All tabs' options are in the DOM at once (the tab only controls visibility), but a
  newly-selected tab's options still render async — retry after the tab click
- A programmatic `checkbox.click()` **does** drive the LWC

⚠ **`textContent` does NOT cross shadow boundaries**, and an option renders its product name
inside a *nested* shadow root — so a plain `textContent` match finds nothing and the option looks
absent. A shadow-walking text extractor is **required**, not defensive coding.

---

## Sales Transaction Line Editor (STLE) grid — editing cells

All bullets: [Measured: 2026-11-29, 264, scratch org, headless Chrome for Testing 157], on the
repo quote page. A scratch Robot suite passed live for the number edit, Save and SOQL read-back,
the quantity-0 row error, Cancel then Continue, and the picklist cell on a test page. Show
Actions, the Adjustment Type popup and its 10% discount, Tab, Escape and Enter-reopen, and the
Billing Frequency error were measured in an exploration session only.

- **Where.** ag-Grid inside the shadow root of `runtime_rca-sales-txn-line-table` (LWC synthetic
  shadow): find the host with a shadow-root walk, then query its `shadowRoot`. The host sat two
  shadow roots down (`one-record-home-flexipage2`, then the generated flexipage); the live check
  used its own walk (limit 8), not `findEl` (limit 6). A cell is
  `[row-id="<QuoteLineItem Id>"] [col-id="<n>"]`. The pinned-left (product name, `col-id`
  `ag-Grid-AutoColumn`, read from the DOM), center and pinned-right (`0` Add Product Row, `1` Show
  Actions) containers each hold a row with that same `row-id`, so scope by container
  (`.ag-center-cols-container [row-id=...]`). The Show Actions button found this way read
  `visibility: visible` with nothing hovered, and `Click Element` on it opened the row menu (see
  the row action trigger note above).
- **`col-id` is a position, not a field name**: adding one column shifted the later ids. Resolve
  it from the header, `.ag-header-cell[col-id]` whose first `[title]` is the column label.
- **Number or text cell.** A native double-click (`Double Click Element` on the cell) gives the
  cell `ag-cell-inline-editing` and a focused `lightning-input` that still holds the old value:
  `select()` its `input`, type, then Enter. The cell gets `dirty-cell` and Instant Pricing reprices
  the row.
- **Picklist and Adjustment Type cells** open an ag-Grid popup editor (`.ag-popup-editor`). A
  picklist cell's popup opens with its `lightning-combobox` focused, and Enter opens the list.
  Adjustment Type's popup opens with its number input focused and the type combobox beside it,
  unfocused: type the value, Tab to the combobox, then Enter. Pick a `[role="option"]` searched
  inside the STLE shadow root: a document-wide search also matches the record page's Status path
  items. Picking does not close the popup; click outside the grid (the card title) to commit it.
  Enter reopens the list, Escape discards the edit, and Tab commits but opens the next editable
  cell's editor.
- **Save and Cancel** are buttons in `runtime_revenue_foundation-transaction-action-bar` inside the
  STLE root. The bar is absent until a cell is dirty and gone again after a successful Save.
  Cancel with unsaved edits opens a `lightning-modal` ("Continue without saving changes?") whose
  Continue button discards them.
- **Errors.** A failed Save keeps the cell dirty and adds two `button[title="Error"]`: one in the
  row's pinned-left cell, one beside Cancel. Clicking the row's button opens a
  `section[role="dialog"]` with the message ("The row has errors. Quantity must be nonzero:
  Quantity" for a quantity of 0); the record keeps its old value.
- **Read back by API**, not from the grid: Quantity and an Adjustment Type discount (10%,
  Discount (Percentage)) saved and read back by SOQL. A Billing Frequency change on an annual
  term line failed with a row error asking for a Billing Treatment (`billing-setup`). Use a
  product set up for discovery for quantity edits
  (`transaction-line-editor/references/page-configuration.md`, section 8).

### STLE and configurator scripting notes from live VOC rounds

[Measured: 2026-12-15, 264.15.x (USA1016), ent-r1 harness build, browser runs; items marked 2026-12-16 are from later rounds]

- **Resolve cells from the header, not coordinates.** STLE column widths change between loads. Find the column
  from the header cell, then open the cell with a click followed by Enter. A header's `innerText` starts with
  `Sort by:`, so match on the label after it.
- **State probe.** For line-editor checks read one snapshot of: the action bar (Save and Cancel present),
  dirty cells (`dirty-cell`), an open popup (`.ag-popup-editor`) and the deep active element (walk
  `shadowRoot.activeElement` down). It tells Save-bar timing and which cell holds focus.
- **Input.** For a configurator input, focus, `select()`, send the keys, then blur. A Leave-page dialog after
  a partial edit is dismissed with its OK button.
- **Scrolling modals.** The Browse Catalogs modal scrolls internally; a coordinate click missed the Configure
  button. Find the button with a shadow-walking walker (nested option cards need one, see the configurator
  note above), `scrollIntoView`, then click natively.
- **Checkbox toggles** in the Browse Catalogs segment dialog and a configurator option: a JS `click()` found
  the element but did not toggle it on these builds (2026-12-16); use a native click at the element after
  `scrollIntoView`, then read the state back.
- **Save & Exit** in the configurator can raise `StaleElementReferenceException` even when the save landed:
  do not retry the save; confirm the lines by SOQL (2026-12-16).
- **Clipboard.** Writes are denied headless; insert text with `document.execCommand('insertText')` instead.
- **Toast and request evidence.** Toasts vanish in about 5 s; poll for them inside the Selenium wait, or
  verify the outcome by SOQL rather than the toast.

## Ramp segment choice (Browse Catalogs from a ramp segment)

- *Select Segments to Add Products* is two
  `input[type="radio"][name="option-picker"]` in `runtime_revenue_products-prd-ramp-cont`: `false` (Current
  Segment Only, checked on open) and `true` (Current and Subsequent Segments) [Measured: 2026-11-29, 264, second fresh scratch]. Set it with a real pointer click: find
  the radio through the shadow roots, take its center as an offset
  from the page center, then `Click Element At Coordinates    css:html    ${dx}    ${dy}`. After a JavaScript
  `.click()` the product landed in the current segment only, with no ramp identity [Measured: 2026-11-29, 264, fresh
  scratch and second fresh scratch], though the `true` radio read checked; the real click on the same product put it
  in every segment, stamped [Measured: 2026-11-29, 264, second fresh scratch].
  The dialog steps are in `ramped-quotes/references/ui-group-ramp.md`, step 3.

---

## ⚠ `Execute JavaScript` continuation lines are joined WITHOUT newlines

SeleniumLibrary concatenates the `...` continuation arguments with **no separator**, so the whole
JS block becomes one line. Two consequences that silently corrupt a script:

1. **Use `/* */` block comments only.** A `//` comment swallows the entire rest of the script.
2. **Semicolon-terminate every statement.** `var a = 1` followed by `var b = 2` becomes
   `var a = 1var b = 2`.

Also **avoid regex literals containing backslashes** in `.robot` arguments — Robot's own escape
processing makes `/\s+/` ambiguous. Prefer a `charCodeAt`-based whitespace check (see
`_Select Configurator Option`) or drop the normalisation.

---

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `${TEST_CATALOG_NAME}` | `QuantumBit Software` | Catalog for Browse Catalogs |
| `${TEST_PRODUCT_NAME}` | `QuantumBit Complete Solution` | Product to add |
| `${TEST_BUNDLE_OPTION_NAME}` | `Software Maintenance` | Bundle option ticked by `Configure Bundle Line` |
| `${TEST_BUNDLE_OPTION_TAB}` | `Maintenance & Support` | Configurator tab holding that option |
| `${ASYNC_TIMEOUT}` | `180s` | Max wait for async ops |
| `${ASYNC_POLL_INTERVAL}` | `10s` | Poll interval |
| `${HEADED}` | `false` | Browser mode |
| `${PAUSE_FOR_RECORDING}` | `false` | Debug pauses |

---

## Naming Conventions

| Convention | Example |
|-----------|---------|
| Suite variables | `${UPPER_SNAKE_CASE}` |
| Local variables | `${lower_snake}` |
| Internal keywords | Prefix with `_` |
| Python libraries | `WITH NAME` alias |
| Screenshots | `e2e_{counter}_{step_name}.png` |
| Tags | `e2e`, `requires_qb`, `maintenance` |

---

## Writing New Tests

### New setup automation test

1. Create `robot/rlm-base/tests/setup/<name>.robot`
2. Import `../../resources/SetupToggles.robot`
3. Suite Setup: `Open Browser For Setup` / Teardown: `Close Browser After Setup`
4. Use `Enable Toggle By Label` for simple toggles
5. Create Python wrapper in `tasks/`, register in `cumulusci.yml`
6. Wire into the appropriate `prepare_*` flow with `when:` condition

### New E2E test

1. Create `robot/rlm-base/tests/e2e/<name>.robot`
2. Import `../../resources/E2ECommon.robot` and `../../variables/E2EVariables.robot`
3. Gate with `Skip If` on the relevant feature flag
4. Use composite keywords from E2ECommon
5. Add `Capture Step Screenshot` at each major step
6. Register using `RunE2ETests` in `cumulusci.yml`

---

## Salesforce Interaction Layers

| Layer | Used By | How |
|-------|---------|-----|
| Lightning Record Pages | E2E tests | SeleniumLibrary + shadow DOM JS |
| Lightning Setup Pages | Setup tests | SeleniumLibrary + XPath + shadow DOM JS |
| Lightning Setup, JS only | `enable_analytics` | In-page shadow-DOM JavaScript polled from Python; no WebDriver element lookups |
| Aura Framework API | `reorder_app_launcher` | Synchronous XHR to `/aura` |
| Salesforce REST API | E2E verification | `SalesforceAPI.py` via `sf org display` |
| SF CLI (`sf`) | Auth + navigation | `SessionUrlGuard.py` runs `sf org open --url-only`; `SalesforceAPI.py` runs `sf org display` (falling back to `sf org auth show-access-token`) |
