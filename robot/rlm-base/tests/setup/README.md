# Setup Automation (Robot Framework)

Robot Framework tests that configure Salesforce Setup page options in the browser. Most have no Metadata API field; at least two can be set by a metadata deploy: Design Document Templates [Measured: 2026-12-24, 264, default Enterprise scratch], which this build still sets here, and Timeline (`enableTimelinePref` in `unpackaged/pre/2_settings/Industries.settings-meta.xml`) [Repo]. `enable_timeline` still runs on `billing_ui` builds other than TSO and skips when Timeline is already on; a TSO build leaves it to metadata [Repo: `cumulusci.yml`]. These include toggles, picklist selections, and text inputs across multiple Lightning Setup pages (Revenue Settings, General Settings, Pricing Setup, and more).

## Test Suites

| Suite | CCI Task | Description |
|-------|----------|-------------|
| `enable_document_builder.robot` | `enable_document_builder_toggle` | Enable Document Builder on Revenue Settings, then Design Document Templates in Salesforce and Document Templates Export on General Settings (Design must run before Export — it is a prerequisite). The task runs the Playwright script `scripts/setup_ui/enable_document_builder.py` when Playwright is installed, and this suite otherwise; see [below](#document-builder-runs-with-playwright) |
| `enable_clm_context_service.robot` | `enable_clm_context_service` | Turn on Context Service for Salesforce Contracts on Contract Lifecycle Management > General Settings (`input[name="CLMContextServiceOrgPref"]`), then reload the page and wait for it to read on |
| `enable_constraints_settings.robot` | `enable_constraints_settings` | Set Default Transaction Type, Asset Context picklist, and enable Constraints Engine toggle |
| `configure_revenue_settings.robot` | `configure_revenue_settings` | Set Pricing Procedure, Usage Rating Procedure, enable Instant Pricing toggle, and configure Revenue Settings flow API names |
| `configure_core_pricing_setup.robot` | `configure_core_pricing_setup` | Set default Pricing Procedure on Salesforce Pricing Setup page (CorePricingSetup) |
| `configure_product_discovery_settings.robot` | `configure_product_discovery_settings` | Turn on optional toggles on Product Discovery Settings (`/lightning/setup/ProductDiscoverySettings/home`) via JS shadow-DOM traversal. The task sets the Default Catalog itself, by a settings deploy, and runs this suite only when a toggle is asked for: in a build, with `index_and_search` on and `project__custom__qb` or `project__custom__mfg` |
| `read_default_pricing_procedure.robot` | `configure_revenue_settings` (without `pricing_procedure`, so in every build), `check_default_pricing_procedure`, `create_promotions_transaction_library`, `add_promotion_execution_step`, `set_default_promotions_library`, `remove_promotion_execution_step` | Read the default Pricing Procedure from Revenue Settings, for the promotions setup and for `configure_revenue_settings`, which keeps another procedure selected there. Selects and saves nothing on the page; a "Change Your Password" page is handled as below |

## Prerequisites

Install and verify prerequisites in the **local installation guide**: [Setup for headless robot runs](../../../../docs/guides/local-installation.md#setup-for-headless-robot-runs). That guide is the single source of truth for:

- **Python packages:** Robot Framework, SeleniumLibrary, webdriver-manager, urllib3 ≥ 2.6.3
- **Chrome or Chromium:** Required for headless runs (macOS, Linux, CI install steps in the local installation guide)
- **ChromeDriver:** Provided by webdriver-manager at runtime, or install on PATH
- **Optional overrides:** `CHROME_BINARY` (falls back to `CHROME_BIN`) and `CHROMEDRIVER_PATH` point the helpers at a specific browser/driver pair, e.g. [Chrome for Testing](../../../../docs/guides/local-installation.md#chrome-for-testing-managed-workstations) on workstations where stock Chrome crashes on Setup pages
- **Salesforce CLI:** For `sf org open --url-only` authenticated sessions

Run `cci task run validate_setup` to verify all dependencies. Tests run headless by default. If you see **"Timeout value connect was &lt;object object at ...&gt;"** during suite setup, ensure urllib3 ≥ 2.6.3 is installed; see [Troubleshooting](../../../../docs/guides/org-operations.md#troubleshooting).

## Running Tests

Run from the repo root. CCI uses its own org aliases; direct Robot commands use an SF CLI alias or username. The wrappers pass the selected org's username to the browser suite, which uses `sf org open --url-only` for an authenticated session.

### Via CCI (recommended)

```bash
# Each wrapper takes the CCI org alias in --org (the default org when omitted)
cci task run enable_document_builder_toggle --org my-scratch
cci task run enable_clm_context_service --org my-scratch
cci task run enable_constraints_settings --org my-scratch
cci task run configure_revenue_settings --org my-scratch
cci task run configure_core_pricing_setup --org my-scratch
cci task run configure_product_discovery_settings --org my-scratch
```

The full org build runs them too. The [build harness](../../../../docs/guides/build-harness.md#before-the-first-build)
creates a scratch org, builds it, and can `resume` a build that fails at one of these steps:

```bash
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
```

The org lasts one day unless you raise `days`. With plain CumulusCI, which can't resume, it is `cci flow run prepare_rlm_org --org my-scratch`.

### Via Robot Framework directly

In the examples below, replace `my-scratch` with the **SF CLI** alias or username,
which may differ from the CCI alias above (for example, `rlm-base__my-scratch`).

```bash
# Document Builder
robot -v ORG_ALIAS:my-scratch robot/rlm-base/tests/setup/enable_document_builder.robot

# Constraints prerequisites
robot -v ORG_ALIAS:my-scratch robot/rlm-base/tests/setup/enable_constraints_settings.robot

# Revenue Settings (Pricing, Usage Rating, Instant Pricing, Create Orders Flow, Create Contracts Flow, Manage Assets Flow)
robot -v ORG_ALIAS:my-scratch robot/rlm-base/tests/setup/configure_revenue_settings.robot

# Salesforce Pricing Setup (CorePricingSetup default Pricing Procedure)
robot -v ORG_ALIAS:my-scratch robot/rlm-base/tests/setup/configure_core_pricing_setup.robot

# Product Discovery Settings (a toggle; without one the suite does nothing)
robot -v ORG_ALIAS:my-scratch -v PRICE_BOOK_FILTERING:true robot/rlm-base/tests/setup/configure_product_discovery_settings.robot
```

If you don't set `ORG_ALIAS` and the browser opens on a Salesforce login page, log in within the configured wait (default 90s); the test will then reload the target Setup page. With `ORG_ALIAS`, a login page gets one fresh session instead. Either way, a page that is still a login page fails the suite.

If Salesforce shows "Change Your Password" instead of the Setup page, a suite started by its CCI task runs `set_scratch_org_password` once and opens a new session, on scratch orgs only. A suite you start with `robot` does not know whether the org is a scratch org, so it stops: run `cci task run set_scratch_org_password --org <cci_alias>`, then start it again. No suite fills in that form.

## Document Builder runs with Playwright

`enable_document_builder_toggle` is the first setup task that runs a Playwright script (`scripts/setup_ui/`) instead of its Robot suite. Playwright is a required part of setup (a build still completes without it, for now) and has its own environment, `.venv-ui`, so it can't affect CumulusCI. `scripts/bash/update-toolchain.sh` creates it in the main checkout. A linked worktree uses that one, unless it has its own or `RLM_SETUP_UI_PYTHON` names another ([which one a checkout uses](../../../../docs/guides/local-installation.md#playwright-for-the-browser-setup-steps)). Playwright's browser is inside `.venv-ui` too. In a fresh clone, and again when the pin in `scripts/setup_ui/requirements.txt` changes, run:

```bash
cci task run validate_setup -o auto_fix_ui true
```

Without it, the task warns and runs the Robot suite, which sets the same three controls. If the Playwright script itself fails, the task fails and does not try Robot. The reason and what was on the page are in `result.json` in the run's results folder, next to a screenshot. [How it works, and how to read a failure](../../../../skills/robot-testing/references/setup-ui-playwright.md).

`enable_revenue_insights` (step 4 of `prepare_revenue_settings`, skipped with `tso`) runs only a Playwright script and has no suite here. When Playwright is not set up (no `.venv-ui`, or one without its package, pinned version or default browser) it warns and changes nothing; an environment that is set up and does not work fails the step. See [setup-ui-playwright.md](../../../../skills/robot-testing/references/setup-ui-playwright.md).

## Session URLs are never logged

With `ORG_ALIAS`, the suites log in through `sf org open --url-only`, whose frontdoor URL carries a live session. `resources/SessionUrlGuard.py` keeps that URL out of Robot entirely (no variable, argument, return value or failure text), so `output.xml`/`log.html` hold only the org alias and the setup path. After a live run, confirm with `python scripts/ai/check_robot_session_urls.py <results dir>` (default: `robot/rlm-base/results` and the build-harness `robot_results/` folders). `REVENUE_SETTINGS_URL` and other explicit URL variables are logged as given, so they must be plain page URLs.

## Variables

### Common Variables (all suites)

| Variable | Description |
|----------|-------------|
| `ORG_ALIAS` | **Recommended.** Org username or alias for authenticated browser session via `sf org open --url-only` (the URL is never logged). |
| `REVENUE_SETTINGS_URL` | Full plain URL to Revenue Settings when not using ORG_ALIAS (empty by default; no committed org host). |
| `MANUAL_LOGIN_WAIT` | Wait time for manual login if no org alias (default: `90s`). |

### enable_document_builder.robot

| Variable | Description |
|----------|-------------|
| `DOCUMENT_BUILDER_PREREQUISITE_LABEL` | Toggle to enable first (prerequisite). Default: empty (skip). |
| `DOCUMENT_BUILDER_TOGGLE_LABEL` | Label of the Document Builder toggle (default: "Document Builder"). |
| `DOC_TEMPLATES_EXPORT_LABEL` | Label of the Document Templates Export toggle on General Settings (default: "Document Templates Export"). |
| `DESIGN_DOC_TEMPLATES_LABEL` | Label of the Design Document Templates toggle on General Settings (default: "Design Document Templates in Salesforce"). |

### enable_constraints_settings.robot

| Variable | Description |
|----------|-------------|
| `DEFAULT_TRANSACTION_TYPE_VALUE` | Value for Default Transaction Type dropdown (default: "Advanced Configurator"). |
| `ASSET_CONTEXT` | Value for Asset Context picklist (default: "RLM_AssetContext"). |

### configure_revenue_settings.robot

| Variable | Description |
|----------|-------------|
| `PRICING_PROCEDURE` | Default pricing procedure name (default: "RLM Revenue Management Default Pricing Procedure"). Must be a SalesTransactionContext-based procedure: the platform refuses any other, so the `configure_revenue_settings` task checks its context definition first and fails before the pill is cleared; it skips that check for a procedure other than the shipped one that the page already selects, which it keeps. The task always passes it: its `pricing_procedure` option; without that, the procedure the page already selects when that is a different one, so the suite keeps it, else the shipped one. |
| `USAGE_RATING_PROCEDURE` | Default usage rating procedure name (default: "RLM Default Rating Discovery Procedure"). |
| `CREATE_ORDERS_FLOW` | API name of the Create Orders from Quotes flow (default: "RLM_CreateOrdersFromQuote"). |
| `CREATE_CONTRACTS_FLOW` | API name of the Create Contracts from Quotes flow. Empty by default; `prepare_revenue_settings` sets it to `RLM_CreateContractFromQuote` when `utils` is on. |
| `MANAGE_ASSETS_FLOW` | API name of the Manage Assets flow. Empty by default; `prepare_revenue_settings` sets it to `RLM_ARC_Assets` when `utils` is on. |

### configure_core_pricing_setup.robot

| Variable | Description |
|----------|-------------|
| `PRICING_PROCEDURE` | Default pricing procedure name for CorePricingSetup (default: "RLM Revenue Management Default Pricing Procedure"). |

### configure_product_discovery_settings.robot

| Variable | Description |
|----------|-------------|
| `INDEX_AND_SEARCH` | `true` turns on Index and Search (Product Discovery Settings), and Partial Search with it. The task option is `index_and_search`; `prepare_rlm_org` passes the `index_and_search` flag (off by default). |
| `PARTIAL_SEARCH`, `PRICE_BOOK_FILTERING`, `PCM_CACHE`, `LIST_PRICE_FROM_CACHE` | `true` turns on Partial Search (PCM Index and Search Configuration > Index Settings), Price Book Filtering, the Product Catalog Management Cache or List Price from Cache (Product Discovery Settings). The task options are `partial_search`, `price_book_filtering`, `pcm_cache` and `list_price_from_cache`. |

The four optional toggles are available but off by default: no Settings metadata type exposes them, and builds leave them off. Partial Search applies only after a full index rebuild and only to Product Code and Product SKU when they are searchable, which the default index configuration doesn't set. Price Book Filtering hides catalog products with no entry in the transaction's price book. The cache needs Data Translation off. List Price from Cache needs the cache on and reads list prices from the cache instead of the pricing procedure. The suite never turns a toggle off.

The CumulusCI task sets the Default Catalog before the suite, on every run: it finds the catalog by name (`default_catalog`), deploys a settings file with only that field, reads the settings back, and fails if the catalog is not stored or another field changed. It reads them before and after the suite too, and fails if one changed. A direct `robot` run does not touch the Default Catalog.

Index and Search is off by default too. With the `index_and_search` flag on, `prepare_pricing_discovery` also makes Product Code and SKU searchable (`datasets/search_index/productsearch.json`) before the build's index rebuild (its step 5). Product Discovery then reads the index, so until the index is rebuilt again, products loaded later don't appear and edited ones are found only by their old values. See `datasets/search_index/README.md`.

## Implementation Notes

### Shadow DOM Toggles

Many LWC toggles on Setup pages (Constraints Engine, Instant Pricing, Document Templates Export, Design Document Templates, etc.) are inside Lightning Web Component Shadow DOM boundaries, making them inaccessible to standard Selenium XPath locators. Constraints Engine and Instant Pricing use a suite-local `findInShadows` search on the input `name` (`enable_constraints_settings.robot`, `configure_revenue_settings.robot`); Document Templates Export uses `findEl` on `data-name="MetadataPreference"` (`enable_document_builder.robot`). `Enable Toggle By Label` in `SetupToggles.robot` is used for Document Builder (dedicated keyword, below) and Design Document Templates in Salesforce; labels other than Document Builder work like this:

1. **`_LabelToggleJS`** — Pure JavaScript finds the label heading with a text-node tree walker, walks up to the nearest ancestor containing a toggle (at each level a `lightning-input` toggle first; plain checkboxes or switches only at levels with no `lightning-input`), pierces its shadow root and reads `checked`. In `on`/`off` mode it clicks once, only if needed. If a `lightning-input` at that level has not rendered before a toggle is found it reports `toggle_not_ready` rather than widening the search to a neighbouring card.
2. **`_EnsureToggleByLabel` / `_VerifyToggleViaShadowDOM`** — Both use `_LabelToggleJS`, so the element that is clicked is the element that is verified. An unresolved label or toggle fails the attempt and retries; there is no XPath fallback. The earlier `contains()` XPath fallbacks resolved "Design Document Templates in Salesforce" to the Word add-in card's checkbox on 264 General Settings, read it as on and skipped the click.

For Document Builder specifically (verification only warns when it is expected ON), a dedicated `_EnsureDocumentBuilderToggle` keyword uses `findEl` to locate the `input[name=documentBuilderEnabled]` element, waits for it, lets the saved value load, then reads it and clicks only if needed.

### Combobox-Recipe Fields (Pricing, Usage Rating, Asset Context)

The Pricing Procedure, Usage Rating Procedure, and Asset Context fields all use an identical custom LWC pattern: a `div.container-combobox-recipe` inside the `runtime_revenue_admin_console-rev-lifecycle-mgmt-settings` component. The page uses Salesforce's **synthetic shadow DOM**, meaning these elements are accessible from XPath but share a flat DOM namespace. Each field lives in its own `<li class="slds-setup-assistant__item">` setup-assistant step.

**Field behavior:**
- **When not set:** The step content area is initially empty (lazy-rendered). Clicking the step title expands it and renders a combobox dropdown with available options.
- **When set:** The dropdown is replaced by a pill (`span.slds-pill`) showing the selected value, with an X button to clear it. Removing the pill **saves the empty value at once**; the dropdown that replaces it lists every procedure in the org.

**Changing a set value (`configure_revenue_settings`):** the suite sets the window to 1920x1080 before opening the page, because `Maximize Browser Window` in headless Chrome shrinks it to the 800x600 default screen, where the pill's X button straddles the viewport's right edge and a Selenium click on it fails with `ElementClickInterceptedException`. The X is clicked with JavaScript, the suite waits for the pill to go, and after selecting from the combobox it reads the pill back. Pill and option names are compared **exactly**: a substring match would take `<name> Clone` for `<name>` and skip the change. After the pill is removed, which triggers a spinner, every click and selection waits for Lightning spinners to clear, and the combobox, option and fallback step-title clicks make up to 5 attempts; a spinner over the combobox once left the org with no default procedure. If the suite cannot set a value, it fails, because the org is left with no procedure for that step.

**No silent skips (`configure_revenue_settings`, `enable_constraints_settings`):** a section, input, option or Save button the suite cannot find is an error, not a warning. In `configure_revenue_settings`, a section that hasn't rendered within 30s gets one reopen of the page first, since the Setup content frame can stay blank after a reload. A run that reached a Salesforce login page instead of Revenue Settings once skipped every step and passed. That org had no default pricing procedure, so quotes could not be priced and Browse Catalogs saved no line.

**`<li>`-scoped XPath approach:** All element searches (pills, select dropdowns, comboboxes, clear buttons) are scoped to the parent `<li>` element using XPath like `//li[.//span[contains(text(), 'Set Up Salesforce Pricing')]]//select`. This prevents cross-section interference — the `following::` XPath axis previously caused the Pricing/Usage Rating automation to accidentally find and clear the Asset Context field further down the page.

**Page reload between procedure fields:** After setting the Pricing Procedure, the page is reloaded before setting Usage Rating. This clears a transitional page state where the Usage Rating combobox opens but shows zero options. The reload ensures a clean DOM for the second combobox interaction.

### Default Transaction Type (Lightning Combobox)

The Default Transaction Type field is a `<lightning-combobox>` component (distinct from the combobox-recipe pattern above). It is handled by the `_Set Via Lightning Combobox` keyword which uses standard `role='combobox'` and `role='option'` XPath selectors.

### Idempotency

All tests detect current state before making changes:
- **Toggles:** Read `checked` property via JavaScript; skip click if already enabled
- **Combobox-recipe fields (Pricing, Usage Rating, Asset Context):** Check if correct value is shown in pill within the scoped `<li>`; skip if matched. If wrong value, clear pill, wait for dropdown, select correct value. Pricing and Usage Rating compare the pill exactly; Asset Context (`enable_constraints_settings`) still matches by substring.
- **Lightning combobox (Transaction Type):** Check `Get Selected List Label`; skip if already correct
- **Text inputs (Create Orders, Create Contracts, Manage Assets flows):** Compare current value; skip if already correct

## CumulusCI Flow Integration

| Task | Flow | Step |
|------|------|------|
| `enable_document_builder_toggle` (Playwright, or Robot when it isn't installed) | `prepare_docgen` | Step 2 |
| `enable_clm_context_service` | `extend_context_definitions` (`prepare_core` step 13) | Step 1 (when `clm` is true), before the context creates |
| `enable_constraints_settings` | `prepare_constraints` | Step 5 (when `constraints_data` is true) |
| `configure_revenue_settings` | `prepare_rlm_org` | Step 26 (via `prepare_revenue_settings`) |
| `configure_core_pricing_setup` | `prepare_rlm_org` | Step 26 (via `prepare_revenue_settings`, step 3) |
| `enable_revenue_insights` (Playwright only) | `prepare_rlm_org` | Step 26 (via `prepare_revenue_settings`, step 4; not with `tso`) |
| `configure_product_discovery_settings` | `prepare_rlm_org` | Via `prepare_pricing_discovery`, step 2, or step 3 with `default_catalog: Badger Equipment` when `project__custom__mfg` is on and `project__custom__badger` is on or `project__custom__qb` is off (`index_and_search` from `project__custom__index_and_search`) |

## Generated Output

Each setup task above writes a run's log and report files to a new `robot/rlm-base/results/<suite>_<timestamp>/` folder, stamped in local time (its `outputdir` option sets the parent). A direct `robot` run, and the generic `robot` CCI task, write straight into their output folder and replace what the last run left there. On failure, screenshots are saved automatically. A Playwright run writes `result.json` and `timeline.jsonl` there instead. This directory is in `.gitignore`; do not commit its contents. To remove local run artifacts: `rm -rf robot/rlm-base/results/*`.
