# Setup pages with Playwright: `scripts/setup_ui/`

Sub-file of [`SKILL.md`](../SKILL.md). Read this before you change or debug `enable_document_builder_toggle` or
`enable_revenue_insights`, add another script to `scripts/setup_ui/` or use its page helper, or change `.venv-ui`.

Two setup tasks run a Playwright script. `enable_document_builder_toggle` replaced a Robot suite, which it keeps as a fallback.
`enable_revenue_insights` was written for Playwright and has no Robot suite. Every other setup task still runs Robot. Don't move
another one, or add another Playwright task, without the owner's decision.

## How a run works

| Piece | Where |
|---|---|
| The page helper: sign-in, wait, read, click, reload, results, evidence; `turn_on_pages` turns on a list of controls | `scripts/setup_ui/setup_page.py` |
| The controls and their order | `scripts/setup_ui/enable_document_builder.py`, `scripts/setup_ui/enable_revenue_insights.py` |
| The CCI side: find the environment, check it, run the script | `tasks/setup_ui_utils.py` |
| "Change Your Password" at sign-in: run `set_scratch_org_password` once, then a new session; shared with Robot | `scripts/scratch_password.py` |
| The session URL: fetch and redact, shared with `SessionUrlGuard.py` and `ui_check.py` | `scripts/session_url.py` |

Playwright has an environment of its own, `.venv-ui` at the root of a checkout, never CumulusCI's. A checkout uses the interpreter
that `RLM_SETUP_UI_PYTHON` names (the Docker image sets it), then its own `.venv-ui`, then, in a linked worktree, the main
checkout's. `scripts/bash/update-toolchain.sh` creates the main checkout's. It is a required part of setup: `validate_setup` fails without it, and a build
only warns (it passes `require_ui: false`, until the Robot fallback goes). One command creates or repairs a checkout's own: run it
in a fresh clone, and again when the pin in `scripts/setup_ui/requirements.txt` changes. It leaves a borrowed one alone.
The browser is inside `.venv-ui` too, not in Playwright's per-user cache: the installer and the scripts themselves
set `PLAYWRIGHT_BROWSERS_PATH=0`, unless your shell sets that variable already (the Docker image does). Only a
`playwright install` that you type yourself needs it set. The command that creates or repairs:

```bash
cci task run validate_setup -o auto_fix_ui true
```

When the environment is there but doesn't work, the command builds it again, and puts the old one back if that fails, for example
without a network.

| State of the environment | What the task does |
|---|---|
| Installed, and its browser starts | Runs the Playwright script |
| Not set up: no `.venv-ui`, or a `.venv-ui` without the package, the pinned version or its default browser | `enable_document_builder_toggle`: warns with the command above and runs `enable_document_builder.robot`. `enable_revenue_insights`: warns with the command that sets it up and where to run it (usually the command above, in this checkout), and the command that runs the step again, and changes nothing |
| Set up, but it does not work: for example a browser that `CHROME_BINARY` names is missing, the browser crashes on start, or the check does not finish in 2 minutes | Fails the step |
| The Playwright script fails | Fails the step. It never runs Robot after that, so a real fault can't be hidden |

`-o suite robot/rlm-base/tests/setup/enable_document_builder.robot` runs the Robot suite on purpose. `CHROME_BINARY` names another
browser for either one.

A build harness run uses the `.venv-ui` of the checkout it was started from, which its project copy links in, or, without one
there, the main checkout's, since the copy shares the main checkout's Git data [Repo: scripts/build_harness/harness/config.py]. When that environment lacks its package, pin or default
browser, both tasks take the warning path. After a warning, run `enable_revenue_insights` again once the environment is set up.

`enable_revenue_insights` switches on Setup > Revenue Settings > Revenue Insights, and only that switch. The Data Cloud
switch beside it (`revInsightsDataCloudEnabled`) is never clicked or changed; on a failure, the diagnostics may
record the state of the inputs on the page, that switch included. Revenue Insights switches on without Data
Cloud, there is no dialog, and it can be switched off again [Measured: 2026-12-30, 264, scratch, one org]. The step is
step 4 of `prepare_revenue_settings` and is skipped with the `tso` flag on. What it turns on for promotions:
[`post-spin-runbook.md`](../../promotions/references/post-spin-runbook.md#org-prerequisites).

## Rules for a script

1. **Never record the session.** No trace, video, HAR or saved storage state: each holds the session cookie
   ([`session-urls.md`](session-urls.md)). Write output only through `Results`, which redacts every line and every value.
2. **A control needs a locator that matches one element**, found on a live page. Playwright reaches into Lightning's shadow roots
   with plain CSS, so no in-page JavaScript is needed to find or click one. `target` is the label, and the checkbox has to be in
   that label itself, not in a component inside it: the check in rule 3 looks for it there, and doesn't click without it.
3. **Don't trust the first read.** The Document Builder switch shows off, and can already be clicked, for 0.05 to 0.4 seconds
   before its saved value loads. No switch was disabled during that time [Measured: 2026-12-24 and 2026-12-27, release 264].
   `SetupPage.read` waits for the page to settle and needs two equal reads. On a slow page "off" can still mean "not loaded yet",
   and a click would then turn the control off. A locator that asks for a switch that is off doesn't prevent
   that: Playwright finds the label once, then keeps that element while it waits for a mask or for the page to stop moving.
   `SetupPage.turn_on` therefore checks the value in the page at the moment the click arrives, and drops the click if it is on.
4. **Don't force a click.** `force=True` clicks through whatever covers the control. The normal click waits, and says what is in the way.
5. **Success is the value after a reload**, not the click.
6. **Word a failure so that the build harness doesn't repeat it.** An error that reads like a network problem ("timed out", "503")
   is classed as transient. `run_setup_ui` replaces such a message with a pointer to the results.

## Before you build something else on the page helper

`SetupPage` was written for switches on ordinary Setup pages. Before you use it for anything else, a wizard for example:

- **It turns switches on, nothing more.** `read`, `turn_on`, `wait_on` and the wait they share (`_until`) take a `Control` that is one
  checkbox. For a text field or a button `_until` never succeeds, also when the element is on the page. So a wizard needs methods and a
  wait of its own. A prompt that covers the page is dismissed only during `turn_on`.
- **It assumes one tab on the Setup domain.** `sign_in` waits for that domain; an org without one is accepted only on a
  `/lightning/setup/` path, after 60 seconds, and a failure there leaves no screenshot. Its locators don't look inside an iframe, and it
  doesn't follow a new window.
- **It reloads the page.** `read` does so once when the control doesn't appear within 60 seconds, and `turn_on_pages` (the Document Builder and
  Revenue Insights scripts) does after each control, to prove the value was saved. A reload can lose what was entered in a wizard. Prove its result by reading the
  record from the org.
- **It may click twice, and a step may run twice.** For a switch neither does harm: one that is on is not clicked. A wizard that creates
  a record can create a second one. Look for the record in the org first, and never repeat a click that submits.
- **`read` waits 5 seconds, then needs two equal reads a second apart.** That is for a saved value that loads late. It doesn't prove
  that the value has loaded, so check again in the page at the moment of a click that could undo something, as `turn_on` does.
- **It redacts the session, not other secrets.** `collect` keeps the page's text, messages, a screenshot and every console error since the
  start. `read`, `turn_on` and `wait_on` call it on a failure, and `read` also before its reload. Use none of them while the page shows a
  client secret, a token or a password, nor `collect` after that. If a secret has to be typed, never print or keep the text of a
  Playwright error: a `fill` that fails quotes the value, and what a script prints reaches the build log.

## When a run fails

Each run writes `robot/rlm-base/results/enable_document_builder_<timestamp>/` (or `enable_revenue_insights_<timestamp>/`):

- `result.json`: which engine ran, each control before and after, whether it was clicked (`null`: that can't be told), and on
  failure the `reason`. It is written at the end, so a step stopped at the 30-minute limit has none: read `timeline.jsonl` and
  the step's log. `before` is what the page showed: a control that was on, but whose saved value loaded only after the click,
  reads `off` and clicked, and the audit trail has no row for it [Measured: 2026-12-27, release 264]. When the reason is that a
  click did not go through, `clicked` stays `false`, also if the page got a click that the check didn't see.
- `result.json` → `evidence`: one entry for each time the page did not do what was expected. It has what was on the page, the
  component's elements with their attributes and state, page messages, console errors, failed requests by path, and the name of a
  screenshot (`evidence_<n>.png` in the same folder). A sign-in that doesn't reach Setup leaves none: read `timeline.jsonl`.
- `timeline.jsonl`: each step with its time.

If the element list shows the control under another name or attribute, Salesforce changed the page: fix the locator from that list.
A Robot run in the same folder pattern has `engine: robot` with the reason Playwright was not used.

## Checks

- `python tests/setup_ui/test_setup_ui.py`: no browser, no org; part of the gate. `python tests/cci_tasks/test_enable_revenue_insights.py`
  checks where `enable_revenue_insights` runs in the build, the `tso` skip included; also in the gate.
- `.venv-ui/bin/python tests/setup_ui/test_setup_ui_browser.py`: a real browser against a faked org (about 7 minutes; the first run on a GitHub runner
  took 422 seconds [Measured: 2026-12-28]). It isn't in the gate.
  The workflow `setup-ui-browser.yml` runs it on a pull request that changes `scripts/setup_ui/`, the Playwright pin or what the suite
  imports. It is not a required check, so read its result before you merge.
- A live run, as for a Robot suite ([`SKILL.md`](../SKILL.md) → Verification), then the session scan on its results folder.

**Org read-back.** The setup audit trail records each control that changed. Note the time before the run, then query:

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT CreatedDate, Action FROM SetupAuditTrail WHERE CreatedDate >= <time before the run> ORDER BY CreatedDate"
```

Expect `documentBuilderStdOffOn`, `designDocumentTemplateOffOn` and `docGenMetadataSettingOffOn`, one row for each control that was
off, and no such row on a rerun [Measured: 2026-12-24, release 264].

For `enable_revenue_insights`, read back what the switch turns on. Once it is on, the object describes, and the standard
actions list `refreshQuoteRecommendations` [Measured: 2026-12-30, 264, scratch, one org]:

```bash
sf sobject describe --target-org <sf_alias_or_username> -s QuoteLineItemRecommendation
sf api request rest --target-org <sf_alias_or_username> /services/data/v68.0/actions/standard   # look for refreshQuoteRecommendations
```
