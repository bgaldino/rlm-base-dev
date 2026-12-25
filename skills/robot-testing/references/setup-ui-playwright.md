# Setup pages with Playwright: `scripts/setup_ui/`

Sub-file of [`SKILL.md`](../SKILL.md). Read this before you change or debug `enable_document_builder_toggle`, add another
script to `scripts/setup_ui/`, or change `.venv-ui`.

One setup task, `enable_document_builder_toggle`, runs a Playwright script instead of a Robot suite. Every other setup task still
runs Robot. Don't move another one without the owner's decision.

## How a run works

| Piece | Where |
|---|---|
| The page helper: sign-in, wait, read, click, reload, results, evidence | `scripts/setup_ui/setup_page.py` |
| The controls and their order | `scripts/setup_ui/enable_document_builder.py` |
| The CCI side: find the environment, check it, run the script | `tasks/setup_ui_utils.py` |
| The session URL: fetch and redact, shared with `SessionUrlGuard.py` and `ui_check.py` | `scripts/session_url.py` |

Playwright has an environment of its own, `.venv-ui` at the repository root, never CumulusCI's. One command creates or repairs it,
once per clone:

```bash
cci task run validate_setup -o auto_fix_ui true
```

| State of the environment | What the task does |
|---|---|
| Installed, and its browser starts | Runs the Playwright script |
| Absent, or the package or browser is not installed | Warns with the command above and runs `enable_document_builder.robot` |
| Installed, but its browser does not start | Fails the step |
| The Playwright script fails | Fails the step. It never runs Robot after that, so a real fault can't be hidden |

`-o suite robot/rlm-base/tests/setup/enable_document_builder.robot` runs the Robot suite on purpose. `CHROME_BINARY` names another
browser for either one. `RLM_SETUP_UI_PYTHON` names another interpreter; the Docker image sets it.

## Rules for a script

1. **Never record the session.** No trace, video, HAR or saved storage state: each holds the session cookie
   ([`session-urls.md`](session-urls.md)). Write output only through `Results`, which redacts every line and every value.
2. **A control needs a locator that matches one element**, found on a live page. Playwright reaches into Lightning's shadow roots
   with plain CSS, so no in-page JavaScript is needed to find or click one.
3. **Don't trust the first read.** The Document Builder switch reads off for about 0.4 seconds after it appears, then on
   [Measured: 2026-12-24, release 264]. `SetupPage.read` waits for the page to settle and needs two equal reads.
4. **Don't force a click.** `force=True` clicks through whatever covers the control. The normal click waits, and says what is in the way.
5. **Success is the value after a reload**, not the click.
6. **Word a failure so that the build harness doesn't repeat it.** An error that reads like a network problem ("timed out", "503")
   is classed as transient. `run_setup_ui` replaces such a message with a pointer to `result.json`.

## When a run fails

Each run writes `robot/rlm-base/results/enable_document_builder_<timestamp>/`:

- `result.json`: which engine ran, each control before and after, and on failure the `reason`.
- `result.json` → `evidence`: one entry for each time the page did not do what was expected. It has what was on the page, the
  component's elements with their attributes and state, page messages, console errors, failed requests by path, and the name of a
  screenshot (`evidence_<n>.png` in the same folder). A sign-in that doesn't reach Setup leaves none: read `timeline.jsonl`.
- `timeline.jsonl`: each step with its time.

If the element list shows the control under another name or attribute, Salesforce changed the page: fix the locator from that list.
A Robot run in the same folder pattern has `engine: robot` with the reason Playwright was not used.

## Checks

- `python tests/test_setup_ui.py`: no browser, no org; part of the gate.
- `.venv-ui/bin/python tests/test_setup_ui_browser.py`: a real browser against a faked org (about 3 minutes). It isn't in the gate,
  so run it by hand after any change in `scripts/setup_ui/`.
- A live run, as for a Robot suite ([`SKILL.md`](../SKILL.md) → Verification), then the session scan on its results folder.

**Org read-back.** The setup audit trail records each control that changed. Note the time before the run, then query:

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT CreatedDate, Action FROM SetupAuditTrail WHERE CreatedDate >= <time before the run> ORDER BY CreatedDate"
```

Expect `documentBuilderStdOffOn`, `designDocumentTemplateOffOn` and `docGenMetadataSettingOffOn`, one row for each control that was
off, and no such row on a rerun [Measured: 2026-12-24, release 264].
