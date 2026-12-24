---
name: robot-testing
description: >-
  Write, modify, and debug Robot Framework org-setup automation and end-to-end tests for
  Salesforce. Use for browser locators, LWC or shadow-DOM interactions, JavaScript
  keywords, Python task wrappers, and required live-org behavioral verification.
metadata:
  area: builds
  title: "Robot Testing"
  router: "Write Robot Framework tests"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Robot Framework Testing

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when writing, modifying, or debugging Robot Framework tests.

## Quick Rules

1. `tests/setup/` = **org configuration automation** (not tests). `tests/e2e/` = **functional tests**.
2. Setup tests run mid-flow to toggle settings with no API equivalent. E2E tests run after provisioning.
3. No `//` comments in JavaScript blocks — Robot joins continuation lines, breaking everything after `//`.
4. Use `composed: true` on dispatched events to cross shadow DOM boundaries.
5. Use `self.org_config.username` in Python wrappers for `sf org open -o`.
6. Gate E2E tests with `Skip If "${QB}" == "false"` on the relevant feature flag.
7. For Setup UI + shadow DOM vs iframe: read `references/setup-ui-shadow-dom.md` before adding new keywords (LWS, `composed`, VF frames).
8. **Live-org verification is mandatory** for any behavioral change to a `.robot` suite or its Python wrapper — `robot --dryrun` is syntax-only and does **not** prove UI/shadow-DOM logic works. See **DO NOT** and **Verification — dryrun is not enough** below.

## DO NOT

- **DO NOT** use `//` comments in Robot JavaScript — use `/* */` instead
- **DO NOT** use standard `input_text` for LWC inputs — use native setter pattern
- **DO NOT** put an authenticated (`sf org open --url-only`) URL in a Robot variable, keyword argument, return value or `Go To` — it carries a live session that lands in `output.xml`/`log.html`. Navigate with `Go To Authenticated Page` (`SessionUrlGuard.py`); see **Session URLs** below
- **DO NOT** commit a behavioral robot change (keywords, locators, `Execute JavaScript`/DOM logic, click targets, wait/assert flow) **or** its Python task wrapper as verified — or merge it — on `robot --dryrun` alone. Run the affected suite against a live scratch org first. Dryrun never launches a browser. Exempt: comment/`[Documentation]`-only edits, and resource files with no behavioral change.

## Session URLs — never in Robot results

`sf org open --url-only` prints a frontdoor URL (`secur/frontdoor.jsp?sid=...&otp=...`) that is a live login. Robot writes keyword arguments, return values, library log lines and **failure messages** into `output.xml`/`log.html`, and those files persist under `robot/rlm-base/results/`, `.harness/runs/<run>/scenarios/<scenario>/robot_results/` (CLI harness) and `.harness/tui-runs/<workspace>/robot_results/` (TUI) (and may be uploaded as artifacts).

- The URL stays inside Python: `Go To Authenticated Page    ${ORG_ALIAS}    <setup path>` (`robot/rlm-base/resources/SessionUrlGuard.py`) fetches it, reads it from `sf org open --url-only --json` (`result.url`, 120 s timeout), calls `driver.get` once with the log level at `NONE` (restored in `finally`), and re-raises failures with the known URL, its `sid`/`otp` values and any other session URL redacted (the whole message is withheld if the pattern still matches; the pattern covers URL-encoded forms). `Open Setup Page`, `Open Revenue Settings Page`, `Navigate To App` and `Navigate To Record` all use it. The log shows the org alias and setup path only.
- Re-navigate by path (`_Open Target Page`), never by passing the URL around. Never add a keyword that reads the page URL: `Get Location(s)`, `Location Should ...`, `Wait Until Location ...`, `Log Location`, `Get Source`/`Log Source`, `Get/Add/Delete Cookie(s)`, `Switch/Close Window`, `Get Window Titles/Names/Identifiers/Handles`, and every keyword that finds an element by an `a`/`img`/`input` tag: `Click Link`/`Click Image`/`Click Button`, `Mouse Down On Link/Image`, `Page Should (Not) Contain Link/Image/Button/Checkbox/Radio Button/Textfield`, `Select/Unselect Checkbox`, `Checkbox Should (Not) Be Selected`, `Textfield Should Contain`, `Textfield Value Should Be` (with an unprefixed locator SeleniumLibrary's element finder reads `driver.current_url` for those tags, and selenium logs it at DEBUG; use `Click Element` or similar with an `id:`/`css:`/`xpath:` locator instead), or JS `location.href/search/hash`, `document.URL`: the page URL can still be a frontdoor URL mid-login. Read it through `Get Record Id From Current Url` / `Current Url Should Be Record Page`, which read with logging off and report the path only. `tests/test_robot_session_url_logging.py` fails on any of those (its `FORBIDDEN` regex, over `robot/` and `tasks/`; `window.location.pathname` is allowed), on a log level other than `TRACE`/`NONE` (case-insensitive: `WARN`, `ERROR`, `INFO`, `DEBUG`, `${VAR}`) for any SeleniumLibrary keyword with a `loglevel` parameter (the `*Should Contain*`/`*Should Not Contain*` family, `Get Table Cell`, `Log Source` and the rest; the `loglevel` slot of each is read from the installed SeleniumLibrary's signatures; the gate check declares `robotframework-seleniumlibrary`, and `test_loglevel_slots_match_the_installed_signatures` compares a built-in fallback table to those signatures and fails, rather than skips, when the library is missing under `CI`), given as a named `loglevel=X` argument (Robot after two or more spaces, a Python keyword argument, or a `"loglevel": X` dict entry) or in the keyword's positional `loglevel` slot (Robot, including `...` continuation lines, library-qualified names and `Run Keyword If`/`Run Keywords`/inline `IF` wrappers, and Python calls including `run_keyword*` with a string name), on `Go To` with a variable other than the explicit `${url}`, on `sf org open` with `--url-only` or `-r` outside the guard, and on a committed org host. The log-level rule exists because a failed check calls `log_source(loglevel)`, so any level the run records (including WARN/ERROR) writes the page source; also do not run suites with `--loglevel TRACE` against a real org. The sweep does not see an unpacked `&{opts}`/`**kwargs`, a conditional expression that picks the level, a `getattr(...)(...)` call, or arguments built at run time, and it reads a Robot argument written `name=value` as named only when `name` is a parameter of that keyword. The list covers the installed SeleniumLibrary's keywords that read the URL; it is name based, so the scanner on live results remains the backstop.
- Why not just `Set Log Level NONE` in the suite: a failed `Go To` puts the URL in the failure text at any level, the level stays `NONE` if the keyword fails before restoring it, and a URL passed to a helper keyword is logged as that keyword's argument. (Measured with Robot 7.5.)
- `REVENUE_SETTINGS_URL` has no default (no committed org host): pass it only for a run without `ORG_ALIAS`. An explicit `url=` argument or `REVENUE_SETTINGS_URL` is logged as given: it must be a plain page URL, never a frontdoor/`sid=`/`otp=` one.
- Check: `python tests/test_robot_session_url_logging.py` (runs the real navigation keywords against a fake `sf`, no org; gated by `pr_gate.py`) and `python scripts/ai/check_robot_session_urls.py [results dir ...]`, which decodes `log.html`'s embedded string tables (each `.concat` chunk with `raw_decode`; an undecodable chunk is a finding) and split-log `.js` files. The test also runs mutation cases (protection switched off in a copy of the tree) that the scanner must flag, so a green run cannot be a silent one. Run the scanner on the results of every live run you cite as verification. Failure screenshots are viewport captures and show no URL bar.

## Verification — dryrun is not enough

`robot --dryrun` resolves keyword names, argument counts, and syntax. It does
**not** launch a browser, load a Salesforce page, or execute `Execute JavaScript`
blocks. A wrong DOM/shadow-root assumption passes dryrun and then fails mid-build
during `prepare_rlm_org` — after a full scratch-org spin-up, the most expensive
place to discover it.

**Before committing a behavioral robot change** (new/changed keyword, locator,
JS, click target, wait/assert flow) or a change to the Python task that runs a
suite, run it against a live scratch org:

```bash
# via the CCI task wrapper (preferred — mirrors how prepare_rlm_org runs it).
# Check `cci task run <task> --help` for task-specific options:
cci task run <robot_task> --org <cci_alias>            # CCI alias, e.g. beta
# or directly against a suite — ORG_ALIAS is passed to `sf org open -o`, so it
# takes the SF CLI alias (or username), NOT the CCI alias
robot -v ORG_ALIAS:<sf_alias> robot/rlm-base/tests/setup/<suite>.robot   # e.g. rlm-base__beta
```

The two commands take **different** alias forms (see AGENTS.md → *Org Identity:
CCI vs SF CLI*): `--org` takes the CCI alias (`beta`); the direct
`robot` run's `ORG_ALIAS` feeds `sf org open`, so it needs the SF CLI alias
(`rlm-base__beta`) or the org username.

Confirm the suite actually passes (toggle flips, pill/value reads back, element
is found) — not just that it parses. **Exempt:** comment/`[Documentation]`-only
edits and resource files with no behavioral change. When you cannot run a live
org, state that explicitly and mark the change **unverified** (PR label
`blocked: needs-live-verification`) — never present a dryrun as verification.

---

## Two Purposes: Setup vs E2E

| Aspect | Setup Tests | E2E Tests |
|--------|------------|-----------|
| Location | `tests/setup/` | `tests/e2e/` |
| Purpose | Configure org settings (no API equivalent) | Validate business workflows |
| When they run | Mid-flow in `prepare_rlm_org` | On demand after provisioning |
| Idempotent? | Yes — detects state before toggling | Yes — resets account first |
| Headed? | Headless by default | Headless default, headed for debug |
| Asserts logic? | No — only asserts control was set | Yes — verifies records/assets |

### Setup tests — what they configure

| Robot File | What | Why Robot? |
|-----------|------|-----------|
| `configure_revenue_settings` | Pricing Procedure, Usage Rating, Instant Pricing, flows | Shadow DOM controls, no API |
| `configure_core_pricing_setup` | Default Pricing Procedure on CorePricingSetup page | Shadow DOM combobox, no API |
| `configure_product_discovery_settings` | Default Catalog on Product Discovery Settings page | Shadow DOM combobox, no API |
| `enable_analytics` | CRM Analytics + Data Sync toggle | "Enable CRM Analytics" button on `InsightsSetupGettingStarted/home`, found and clicked by in-page shadow-DOM JavaScript only (VF iframe removed in 262+), no API |
| `enable_clm_context_service` | Context Service for Salesforce Contracts (CLM General Settings) | lightning-input switch, no Metadata API field |
| `enable_document_builder` | Document Builder toggle | Shadow DOM, no API |
| `enable_constraints_settings` | Transaction Type, Asset Context, Constraints Engine | Shadow DOM, no API |
| `enable_timeline` | Timeline feature toggle (Feature Settings → Timeline); needed before the billing_ui flexipages that use the timeline component deploy, and can't be turned off again | Aura toggle; skipped on TSO builds, whose template is expected to set `Industries.settings` `enableTimelinePref` |
| `reorder_app_launcher` | App Launcher ordering | SortOrder is platform read-only |

### E2E tests — what they validate

| Robot File | Flow | Prerequisite |
|-----------|------|-------------|
| `quote_to_order` | Full Reset→Opp→Quote→Products→**Configure bundle**→Order→Assets→**Renewal Opp**, then **Generate Renewal Quote** on that renewal Opportunity | `prepare_rlm_org` with `qb=true` |
| `setup_quote` | Part 1: Reset→Opp→Quote | Same |
| `order_from_quote` | Part 2: Products→Order→Assets | A Quote must exist |
| `reset_account` | Reset Account via QuickAction | An account must exist |
| `line_editor_helpers` | Line editor quick add and Create Ramp Schedule, each on its own API-made quote | Same as `quote_to_order` |

---

## CCI Task Wiring

For detailed CCI task tables, Python wrapper patterns, shadow DOM
traversal code, LWC reactivity patterns, keyword references, and
test authoring guides, read `skills/robot-testing/references/patterns.md`.

For **agent-oriented** setup-UI pitfalls (shadow vs iframe, logging, when
not to copy generic Selenium), read
`skills/robot-testing/references/setup-ui-shadow-dom.md`.

### Running tests

⚠ The `robot_e2e` tasks' **feature flags come from `cumulusci.yml` defaults, not from the org** — a TSO org
still gets `TSO:false`. Only `QB` is consumed by the suites today.

```bash
cci task run robot_e2e --org beta                                    # headless
cci task run robot_e2e_debug --org beta                              # headed + CDP port 9222
cci task run robot_e2e_debug --org beta -o pause_for_recording true  # with pauses
```

**Browser/driver overrides.** Headless and headed runs both honour `CHROME_BINARY` (falls back
to `CHROME_BIN`) for the browser and `CHROMEDRIVER_PATH` for the driver. Both are unset by
default. Set them as a matching pair, e.g. Chrome for Testing on managed workstations where
stock Chrome's renderer crashes on Setup pages; see
`docs/guides/local-installation.md` → Chrome for Testing. `validate_setup` reports both and
flags a major-version mismatch (FAIL when the browser is overridden, WARN otherwise), plus a
browser override with no driver set (WARN: webdriver-manager sizes its driver for stock Chrome),
and an override that exists but does not run cleanly, e.g. a wrong-architecture build or a
nonzero `--version` exit (FAIL).

**ChromeDriver 158+ and LWC synthetic shadow (2026-11).** ChromeDriver 158 (verified through 159) checks element reachability against its own saved copy of `window.ShadowRoot`; Lightning replaces that global with LWC's synthetic shadow, so every element inside a synthetic shadow tree reads as detached and any WebDriver XPath lookup (or script return) that includes one raises `StaleElementReferenceException`. The browser version does not matter, and no 158 or 159 driver fixes it. Every browser the resources open calls `Allow Synthetic Shadow Element References` (`ChromeOptionsHelper.py`) right after `Create Webdriver`; it registers a script for each new document that points ChromeDriver back at the page's `window.ShadowRoot`. A new browser-open keyword must call it too (`tests/test_validate_setup_chrome.py` sweeps `E2ECommon.robot` and `SetupToggles.robot` for it). No Chrome pin is needed.

---

## Live UI checks outside a suite

To look at a page once, check it as a test user, or test a FlexiPage in a shared org, read
`skills/robot-testing/references/live-ui-checks.md` (the `scripts/ui_check/ui_check.py` helper:
frontdoor login, screenshot, shadow-DOM text, REST test-user password, test-app page
assignment). A sandboxed agent also needs `toolchain/references/sandboxed-agents.md`.

---

## Validation Checks

- `robot --dryrun robot/rlm-base/tests/setup/<suite>.robot` resolves keywords and syntax only;
  it is never verification of a behavioral change (see **Verification**).
- `python scripts/ai/check_robot_session_urls.py` exits 0 on the Robot results of a live run
  (no session URL in `output.xml` or `log.html`).
- `python -m pytest -q tests/test_validate_setup_chrome.py` passes, and `cci task run validate_setup`
  (no org) reports the Chrome and driver pair.
- Review: no `//` in Robot JavaScript, no authenticated URL in a variable or argument, and a
  new browser-open keyword calls `Allow Synthetic Shadow Element References`.
- A behavioral change names the live suite run that passed, or carries the
  `blocked: needs-live-verification` label.

### Org read-back

A suite that returns PASS has only asserted its own control. Read the stored result
independently of the browser session.

- **Setup suites** (`configure_revenue_settings`, `configure_core_pricing_setup`,
  `configure_product_discovery_settings`, `enable_*`, `reorder_app_launcher`). Some set
  Setup-page controls with no API (for example the CLM toggle): label those "unverified: human must read
  back": reopen the Setup page in a new
  session and compare each control with the suite's variables (procedure name, catalog,
  toggles), or probe the behavior it enables (a quote prices through the chosen procedure).
  `enable_timeline` is one of these: it clicks the Setup toggle, and `enableTimelinePref` in
  `Industries.settings` is the TSO alternative that `unpackaged/pre/2_settings` deploys on every
  build, so retrieving that setting reads true even when the suite failed. The App Launcher order (`reorder_app_launcher`) is readable with the task's own query,
  `SELECT ApplicationId, Label, SortOrder FROM AppMenuItem WHERE IsVisible = true ORDER BY SortOrder`
  (`tasks/rlm_reorder_app_launcher.py`); compare the order. A rerun must not change a value.
- **E2E suites** (`quote_to_order`, `setup_quote`, `order_from_quote`, `reset_account`). Wait for: the
  suite's own `Wait For ... Via API` steps, and the asset creation after order activation (give it about 5
  minutes; a missing asset then is a failure, and an order `CalculationStatus` containing `Failed`, or reading `OrderRequestPartiallySaved` or
  `PartialSaveSuccess`, is a stop). Then query `SELECT Id, Status FROM Quote WHERE AccountId = '<acct>'`,
  the `Order` (`QuoteId`, `Status`) and `Asset` (`AccountId`, `Status`) rows the suite is meant to leave:
  one row per step it ran. `setup_quote`, `reset_account` and `quote_to_order` reset the account first,
  and so does `order_from_quote` when no `QUOTE_ID` is passed, so no row from an earlier run remains and
  the counts are absolute. Only `order_from_quote` with a passed `QUOTE_ID` keeps earlier rows: record
  the counts before and compare the delta. `reset_account` must leave none. Read line values by SOQL,
  not from the grid.
- **`line_editor_helpers`** does not reset the account and makes no Order or Asset. Each test adds one
  Opportunity and Quote. Record `SELECT COUNT() FROM Quote WHERE AccountId = '<acct>'` before; it must rise
  by exactly one per test run. For Quick Add (the id is in the test log) read
  `SELECT Id, LineNumber, QuoteLineGroupId, Quantity FROM QuoteLineItem WHERE QuoteId = '<new quote>'`: two lines.
  Group Ramp adds no products, so that query returns 0 rows; read
  `SELECT Id, Name, Type, IsRamped, SegmentType, ParentQuoteLineGroupId FROM QuoteLineGroup WHERE QuoteId = '<new quote>'`
  (`ramped-quotes` `verify-and-discover.md`): exactly one row with `Type = 'RampScheduleGroup'`, and three
  with `IsRamped = true` and `SegmentType = 'Yearly'` whose `ParentQuoteLineGroupId` is that row's Id
  (`E2ECommon.robot` checks the segments the same way). Another null-parent group can appear: lines
  already on the quote move to a separate non-ramp group.
- **Live UI checks** (`references/live-ui-checks.md`): test user, password, test app deploy, assignment.
  Wait for: none (synchronous). Query `SELECT Id, Username, ProfileId, IsActive FROM User WHERE Username = '<u>'`,
  `SELECT PermissionSetId, AssigneeId FROM PermissionSetAssignment WHERE AssigneeId = '<id>'`,
  and with `--use-tooling-api` the deployed `CustomApplication` and `FlexiPage` by `DeveloperName`.
  Also query the `PermissionSet` by `Name`. The write that makes the test app visible is separate:
  `SELECT ParentId, SetupEntityId FROM SetupEntityAccess WHERE ParentId = '<psId>' AND SetupEntityId = '<appId>'`
  must return one row (for the profile variant, retrieve the profile and read its
  `applicationVisibilities` for the app). Each must exist exactly once and match the values you set.
  A password cannot be read back: a successful `user-shot` login is the check. After cleanup the app,
  page, permission set, assignment and `SetupEntityAccess` queries return no rows; the `User` cannot be
  deleted, only deactivated, so expect `IsActive = false`.

## Related Skills

- **CCI Orchestration** — `skills/cci-orchestration/SKILL.md`
- **Troubleshooting** — `skills/troubleshooting/SKILL.md`
- **Repo Integration** — `skills/repo-integration/SKILL.md`
