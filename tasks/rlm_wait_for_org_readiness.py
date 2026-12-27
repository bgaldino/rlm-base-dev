"""Custom CumulusCI task that holds the build until the catalog can be transacted against.

``prepare_rlm_org`` starts a Product Catalog search index build (step 27.5, the last step of
``prepare_pricing_discovery``) and queues decision table refreshes (step 33,
``refresh_all_decision_tables``). Both run asynchronously and take
a few minutes, and until both finish the catalog cannot be browsed: a Place Sales
Transaction made right after a build is refused with INVALID_API_INPUT "Could not find
product with ID" (todo 312). This task polls until both have finished, so a build that
reports success is usable. It is step 38, on every build: the
decision table check reads ``RLM_DecisionTableManagerController``, which
``deploy_post_build_support`` deploys whatever the flags.

- Decision tables: the task waits on the tables named in step 33's refresh steps (the
  ``RefreshDecisionTable`` tasks). It reads them from ``refresh_all_decision_tables`` in the
  project config, evaluating each step's ``when:`` the way CumulusCI does, so the set follows
  the same feature flags and cannot drift from those steps. The flow's first step,
  ``sync_pricing_data``, also refreshes tables (the active ones mapped to an active pricing
  recipe, plus a few more) but names none, so a table only that step refreshes is not waited
  on. Every table this repo maps to a recipe is therefore also named in one of the refresh
  steps (the test suite checks this); name any table you map yourself there too.
  They are done when every one is built in this org (a full sync after
  the org was created), no refresh is running, and none reads Stale or Failed. A refresh
  counts as running unless its ``RefreshStatus`` is a finished one (Completed,
  CompletedWithWarnings, Failed) or blank, so Initiated, InProgress or any unrecognised
  value keeps the wait going. A table missing from the org or not Active is logged
  and skipped, as the refresh task skips it; if none is left, the task fails, since nothing
  can be confirmed. Tables outside the set are not read. If tables
  are still pending, no refresh is running and the pending set has not changed for a grace
  period, the task fails naming them: nothing in the build will refresh them again. Tables
  finished with warnings are logged. The verdict comes from
  ``RLM_DecisionTableManagerController.getDecisionTables`` (the same one
  ``check_decision_table_freshness`` and the Decision Table Manager use), run as anonymous
  Apex, so there is no second definition of stale to drift.
- The search index is done when no build is in flight and the newest build finished since
  the org was created, on any snapshot that is not expired, completed and is on the active
  snapshot. A rebuild runs on a snapshot that is not active yet: one that ended any other way
  fails the task, and one that completed is waited on until its snapshot is active. Step 27
  fails the build if it cannot start the index build (``rebuild_search_index`` defaults ``raise_on_failure`` to true).
  When it starts one, ``rebuild_search_index`` saves the server time of its request in the
  CCI org config, and only builds finished after it count: on a rerun against the same org an
  earlier build neither passes nor fails the wait. The org config reaches this task in the
  same flow run and in a separate ``cci`` command, as the build harness runs each step.
  With no request time saved (the index rebuilt another way), any build finished since the
  org was created counts. If no build is in flight or finished, the task fails after a short
  grace rather than waiting out the timeout.

With ``search_index_only`` it waits on the search index alone, by the same rules, and reads no
decision table. ``wait_for_search_index`` runs it that way before ``prepare_pricing_discovery``
turns on Index and Search, which the org refuses while it has no active index.

A connection error or an HTTP 5xx is retried at the next poll. Anything still pending at
``timeout_seconds`` fails the task, naming what is pending; ``check_org_readiness`` reports
the same state on demand.
"""
import json
import time

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, option_text, project_api_version, requested_names
from tasks.rlm_rebuild_search_index import PCM_INDEX_SNAPSHOTS_PATH, REQUESTED_AT_KEY, _parse_time

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
except ImportError:  # allow import without cumulusci (e.g. offline tests)
    BaseSalesforceTask = object
    CumulusCIException = Exception
    TaskOptionsError = ValueError


DONE = "done"
WAITING = "waiting"
FAILED = "failed"
# A search index with no build running and none finished since the org was created (or since
# rebuild_search_index's request) after
# this long: rebuild_search_index never started one, so waiting longer will not help.
NO_INDEX_BUILD_GRACE_SECONDS = 120
# Decision tables still pending with no refresh running and no change in what is pending
# after this long: their queued refreshes have finished (or never started), so waiting will not help.
STALE_IDLE_GRACE_SECONDS = 300
POLL_SECONDS = 10
# A probe that compiled but threw (a limit or row-lock error) is retried this many polls in a row before it fails the task:
# a minute at the default POLL_SECONDS.
PROBE_FAILURES_TOLERATED = 6

# The flow prepare_rlm_org step 33 runs, and the task class whose developerNames it refreshes.
REFRESH_FLOW = "refresh_all_decision_tables"
REFRESH_TASK_CLASS = "tasks.rlm_refresh_decision_table.RefreshDecisionTable"

TABLES_PREFIX = "TABLES:"
# RefreshStatus values that mean the refresh has finished (compared without spaces or case).
# Anything else, including a status this task does not know, counts as running.
FINISHED_REFRESH = ("completed", "completedwithwarnings", "failed")
IDLE_PREFIX = "No refresh running"


def _status(value):
    return "".join(str(value or "").split()).lower()


def refresh_running(status):
    """Whether a ``RefreshStatus`` value means a refresh is still running (fail-closed)."""
    text = _status(status)
    return bool(text) and text not in FINISHED_REFRESH


def refreshed_tables(project_config, org_config, flow=REFRESH_FLOW):
    """DeveloperNames the flow's refresh steps name for this project's flags and this org, in order.

    Walks the flow's steps (and any nested flows), skips a task step whose ``when:`` is
    false, evaluated as CumulusCI's flow runner does (it does not evaluate ``when`` on a
    flow step), and collects ``developerNames`` from every step whose task is a
    ``RefreshDecisionTable``, with step options over task options, read by the refresh
    task's own parser. Duplicates are dropped case-insensitively, as it drops them.
    ``sync_pricing_data`` names no tables, so those only it refreshes are not returned.
    Options a parent flow or ``cci flow run -o`` passes to these steps are not seen;
    prepare_rlm_org passes none.
    """
    from jinja2.sandbox import ImmutableSandboxedEnvironment

    env = ImmutableSandboxedEnvironment()
    names = {}

    def walk(flow_name):
        steps = project_config.get_flow(flow_name).config.get("steps") or {}
        for key in sorted(steps, key=lambda k: [int(part) for part in str(k).split(".")]):
            step = steps[key] or {}
            if step.get("flow") and step["flow"] != "None":
                walk(step["flow"])
            elif step.get("task") and step["task"] != "None":
                when = step.get("when")
                if when and not env.compile_expression(when)(project_config=project_config, org_config=org_config):
                    continue
                task = project_config.get_task(step["task"])
                if task.class_path == REFRESH_TASK_CLASS:
                    options = {**(task.options or {}), **(step.get("options") or {})}
                    for name in requested_names(options.get("developerNames"), "developerNames"):
                        names.setdefault(name.lower(), name)

    walk(flow)
    return list(names.values())


def _apex_string(text):
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def decision_table_probe(names):
    """Anonymous Apex that reports the named tables only, keeping the output small.

    executeAnonymous takes the body as a query parameter. "built" follows the controller's
    never-built-in-this-org rule: a full sync after the org was created. A reason is sent
    only for a refresh that did not simply complete.
    """
    wanted = ", ".join(_apex_string(n.lower()) for n in names)
    return f"""
Set<String> wanted = new Set<String>{{{wanted}}};
Datetime created = [SELECT CreatedDate FROM Organization LIMIT 1].CreatedDate;
List<Map<String, Object>> rows = new List<Map<String, Object>>();
for (RLM_DecisionTableManagerController.DecisionTableInfo t :
        RLM_DecisionTableManagerController.getDecisionTables()) {{
    if (t.apiName == null || !wanted.contains(t.apiName.toLowerCase())) continue;
    Boolean plain = t.refreshStatus == null || t.refreshStatus == 'Completed';
    rows.add(new Map<String, Object>{{
        'name' => t.apiName, 'active' => t.status == 'Active', 'staleness' => t.staleness,
        'refresh' => t.refreshStatus,
        'reason' => plain || t.refreshFailureReason == null ? null : t.refreshFailureReason.abbreviate(200),
        'built' => t.lastSyncDate != null && t.lastSyncDate > created}});
}}
System.assert(false, '{TABLES_PREFIX}' + JSON.serialize(rows));
"""


def decision_table_state(result, expected, flow=REFRESH_FLOW):
    """(state, detail, notes) from a Tooling ``executeAnonymous`` result for the probe.

    ``expected`` is the list of DeveloperNames from ``refreshed_tables``. ``notes`` has ``skipped``
    (expected tables missing from the org or not Active, not waited on) and ``warned``
    (tables whose refresh finished with warnings, with the reason). With no refresh running
    and something still pending (not built in this org, Stale, or Failed), the WAITING detail
    starts with IDLE_PREFIX; the caller fails it once it stays unchanged for its grace.
    """
    notes = {"skipped": [], "warned": []}
    if not result.get("compiled"):
        return FAILED, ("The decision table check did not compile, so RLM_DecisionTableManagerController "
                        f"is not deployed (run deploy_post_build_support): {result.get('compileProblem')}"), notes
    message = result.get("exceptionMessage") or ""
    if TABLES_PREFIX not in message:
        return FAILED, f"The decision table check failed: {message or result}", notes
    try:
        rows = json.loads(message.split(TABLES_PREFIX, 1)[1])
    except ValueError:
        return FAILED, f"The decision table check returned unreadable output: {message[:500]}", notes
    if not rows:
        # Not a pass: nothing deployed, or the running user sees none of the tables.
        return FAILED, (f"None of the {len(expected)} decision tables {flow} names was readable, "
                        "so their refreshes cannot be confirmed."), notes
    found = {str(r.get("name") or "").lower(): r for r in rows}
    notes["skipped"] = [f"{n} (not in this org)" for n in expected if n.lower() not in found]
    notes["skipped"] += [f"{r.get('name')} (not Active)" for r in rows if not r.get("active")]
    tables = [r for r in rows if r.get("active")]
    if not tables:
        return FAILED, (f"None of the {len(expected)} decision tables {flow} names is Active, "
                        "so their refreshes cannot be confirmed."), notes

    def reason(t):
        return f"{t.get('name')} ({t.get('reason') or 'no reason given'})"

    running = [t.get("name") for t in tables if refresh_running(t.get("refresh"))]
    idle = [t for t in tables if not refresh_running(t.get("refresh"))]
    failed = [reason(t) for t in idle if _status(t.get("refresh")) == "failed"]
    rest = [t for t in idle if _status(t.get("refresh")) != "failed"]
    unbuilt = [t.get("name") for t in rest if not t.get("built")]
    stale = [t.get("name") for t in rest if t.get("built") and t.get("staleness") == "Stale"]
    notes["warned"] = [reason(t) for t in tables if _status(t.get("refresh")) == "completedwithwarnings"]
    parts = (([f"not built in this org yet: {', '.join(unbuilt)}"] if unbuilt else [])
             + ([f"stale: {', '.join(stale)}"] if stale else [])
             + ([f"failed: {'; '.join(failed)}"] if failed else []))
    if running:
        return WAITING, "Not finished (" + "; ".join([f"refreshing: {', '.join(running)}"] + parts) + ").", notes
    if parts:
        # WAITING, not FAILED: a refresh queued moments ago may not show as running yet.
        return WAITING, f"{IDLE_PREFIX} ({'; '.join(parts)}).", notes
    return DONE, (f"All {len(tables)} active tables {flow} names are built in this org, with no refresh "
                  "running and none Stale or Failed."), notes


def search_index_state(snapshots_response, org_created, requested_at=None):
    """(state, detail) for the search index from ``GET connect/pcm/index/snapshots``.

    Reads the build logs as ``index_readiness`` does: the status field can say IN_PROGRESS
    after a build completed. Done needs no build in flight on any snapshot that is not
    expired, and the newest build finished there since the org was created (an earlier one
    was inherited from a template, not built here) to have COMPLETED on the active snapshot.
    With ``requested_at`` (when ``rebuild_search_index`` last asked for a build), only builds
    finished after it count, so an earlier build neither passes nor fails the wait.
    A rebuild runs on a snapshot that is not active yet: if it ended any other way the wait
    fails, and if it completed the wait holds until that snapshot is active. WAITING details
    start with "No index build" when nothing is running and nothing has finished since the
    cutoff, which the caller times out early.
    """
    created = _parse_time(org_created)
    if created is None:
        raise ValueError(f"Organization.CreatedDate is unreadable: {org_created!r}")
    cutoff, cutoff_text = created, f"the org was created ({org_created})"
    requested = _parse_time(requested_at)
    if requested is not None and requested > created:
        cutoff, cutoff_text = requested, f"rebuild_search_index requested a build ({requested_at})"
    snapshots = (snapshots_response or {}).get("snapshots") or []

    def logs_of(selected):
        return [log for snapshot in selected
                for index in snapshot.get("snapshotIndexes") or []
                for log in index.get("indexLogs") or []]

    def finished(log):
        return _parse_time(log.get("completionTime"))

    live = logs_of([s for s in snapshots if s.get("activationStatus") != "EXPIRED"])
    running = [log for log in live
               if log.get("indexBuildStatus") not in ("COMPLETED", "FAILED") and not finished(log)]
    if running:
        statuses = sorted({str(log.get("indexBuildStatus")) for log in running})
        return WAITING, f"An index build is in progress ({', '.join(statuses)})."
    # Judged by the newest build finished since the cutoff, on any snapshot that is
    # not expired: a rebuild starts on a snapshot that is not active yet (the deployment response
    # reads activationStatus NONE), and can fail, or complete, before that snapshot is active.
    since = [log for log in live if finished(log) and finished(log) > cutoff]
    if not since:
        return WAITING, f"No index build is running or has finished since {cutoff_text}."
    latest = max(since, key=finished)
    if latest.get("indexBuildStatus") != "COMPLETED":
        return FAILED, (f"The index build ended {latest.get('indexBuildStatus')} at {latest.get('completionTime')}: "
                        f"{latest.get('message') or 'no message'}. Run rebuild_search_index.")
    active = logs_of([s for s in snapshots if s.get("activationStatus") == "ACTIVE"])
    if not any(latest is log for log in active):
        return WAITING, (f"An index build completed at {latest.get('completionTime')}; "
                         "waiting for its snapshot to become active.")
    return DONE, f"{latest.get('indexBuildType', '?')} index build completed {latest.get('completionTime')}."


def _option_seconds(value, option, default):
    text = option_text(value, option, TaskOptionsError)
    if text is None:
        return default
    try:
        seconds = int(text)
    except ValueError:
        raise TaskOptionsError(f"{option} must be a whole number of seconds, not {text!r}")
    if seconds < 1:
        raise TaskOptionsError(f"{option} must be at least 1, not {seconds}")
    return seconds


class _Transient(Exception):
    """A connection error or HTTP 5xx: retried at the next poll."""


class WaitForOrgReadiness(BaseSalesforceTask):
    """Wait until decision table refreshes and the search index build have finished.

    Polls every ``poll_seconds`` until both are done in the same check (see the module
    docstring; both are rechecked every poll), or, with ``search_index_only``, until the index
    build has. Fails at ``timeout_seconds``, at once on a
    failed index build, or after a grace on decision tables still pending with no refresh
    running. Changes nothing.
    """

    task_options = {
        "timeout_seconds": {
            "description": "Fail if either is still pending after this many seconds. Default: 1200.",
            "required": False,
        },
        "poll_seconds": {
            "description": f"Seconds between checks. Default: {POLL_SECONDS}.",
            "required": False,
        },
        "refresh_flow": {
            "description": "The flow whose RefreshDecisionTable steps, nested flows included, name the tables to wait on. Default: refresh_all_decision_tables.",
            "required": False,
        },
        "search_index_only": {
            "description": "If True, wait on the search index alone and read no decision table (refresh_flow is then not used). Default: False.",
            "required": False,
        },
    }

    def _run_task(self):
        import requests

        timeout = _option_seconds(self.options.get("timeout_seconds"), "timeout_seconds", 1200)
        poll = _option_seconds(self.options.get("poll_seconds"), "poll_seconds", POLL_SECONDS)
        flow = option_text(self.options.get("refresh_flow"), "refresh_flow", TaskOptionsError) or REFRESH_FLOW
        index_only = option_flag(self.options.get("search_index_only"), "search_index_only", TaskOptionsError)
        api_version = project_api_version(self.project_config, CumulusCIException)
        base = f"{self.org_config.instance_url}/services/data/v{api_version}"
        headers = {"Authorization": f"Bearer {self.org_config.access_token}"}
        if not index_only:
            try:
                expected = refreshed_tables(self.project_config, self.org_config, flow)
            except Exception as e:
                raise CumulusCIException(f"Could not read the decision tables {flow} names: {e}")
            if not expected:
                raise CumulusCIException(f"{flow} names no decision table for these flags, so there is "
                                         "nothing to wait on; check the flow in cumulusci.yml.")
            self.logger.info(f"Waiting on the {len(expected)} decision tables {flow} names for these "
                             f"flags: {', '.join(expected)}")
            probe = decision_table_probe(expected)
        # Saved by rebuild_search_index (step 27.5) or start_first_search_index in the org config, so
        # it reaches this task in the same flow run and in a separate `cci` command, as the build
        # harness runs each step.
        requested_at = (getattr(self.org_config, "config", None) or {}).get(REQUESTED_AT_KEY)
        if requested_at:
            self.logger.info(f"Counting only index builds finished after rebuild_search_index's request at {requested_at}.")

        def get(path, **params):
            try:
                resp = requests.get(f"{base}/{path}", headers=headers, params=params, timeout=120)
            except requests.RequestException as e:
                raise _Transient(f"GET {path}: {e}")
            if resp.status_code >= 500:
                raise _Transient(f"GET {path}: HTTP {resp.status_code}")
            if not 200 <= resp.status_code < 300:
                raise CumulusCIException(f"GET {path} failed: HTTP {resp.status_code} - {resp.text[:500]}")
            try:
                return resp.json()
            except ValueError:
                raise CumulusCIException(f"GET {path} did not return JSON: {resp.text[:500]}")

        started = time.monotonic()
        created = None
        index = (WAITING, "not checked yet")
        tables = (DONE, "not read") if index_only else index
        logged = set()
        idle_since = idle_detail = None
        probe_failures = 0
        elapsed = 0
        while True:
            transient = None
            try:
                if created is None:
                    try:
                        created = get("query", q="SELECT CreatedDate FROM Organization")["records"][0]["CreatedDate"]
                    except (KeyError, IndexError, TypeError):
                        raise CumulusCIException("Could not read Organization.CreatedDate.")
                # Both are rechecked every poll, so done means both done in the same check: an index
                # read done early (an earlier build) still sees a rebuild that shows up later.
                result = {} if index_only else get("tooling/executeAnonymous", anonymousBody=probe)
                state, detail, notes = ((DONE, "not read", {"skipped": [], "warned": []}) if index_only
                                        else decision_table_state(result, expected, flow))
                message = result.get("exceptionMessage") or ""
                thrown = bool(result.get("compiled") and message and TABLES_PREFIX not in message)
                if state == FAILED and thrown and probe_failures < PROBE_FAILURES_TOLERATED:
                    # A limit or lock error inside the probe may pass at the next poll; a compile
                    # error, or a verdict read from the probe's own output, will not.
                    probe_failures += 1
                    raise _Transient(f"decision table check: {detail}")
                probe_failures = 0
                tables = (state, detail)
                for label, names in (("Skipped by the refresh task too, not waited on", notes["skipped"]),
                                     ("Refresh finished with warnings", notes["warned"])):
                    new = [n for n in names if (label, n) not in logged]
                    if new:
                        self.logger.info(f"{label}: {'; '.join(new)}")
                        logged.update((label, n) for n in new)
                try:
                    index = search_index_state(get(PCM_INDEX_SNAPSHOTS_PATH, numberOfIndexLogs=25), created, requested_at)
                except (ValueError, AttributeError, TypeError) as e:
                    raise CumulusCIException(f"Unexpected search index snapshots response: {e}")
            except _Transient as e:
                transient = str(e)
                self.logger.warning(f"{e}; retrying at the next check.")
            elapsed = int(time.monotonic() - started)
            self.logger.info(f"[{elapsed}s] " + ("" if index_only else f"Decision tables: {tables[1]} ")
                             + f"Search index: {index[1]}")
            for name, (state, detail) in (("Decision tables", tables), ("Search index", index)):
                if state == FAILED:
                    raise CumulusCIException(f"{name}: {detail}")
            if tables[0] == DONE and index[0] == DONE and not transient:
                self.return_values = {"elapsed_seconds": elapsed}
                return self.return_values
            if tables[1].startswith(IDLE_PREFIX) and not transient:
                # Any change in what is pending is progress (a refresh can run between checks).
                if tables[1] != idle_detail:
                    idle_since, idle_detail = elapsed, tables[1]
            else:
                # A failed check cannot show whether a refresh ran meanwhile, so it restarts the grace.
                idle_since = idle_detail = None
            if idle_since is not None and elapsed - idle_since >= STALE_IDLE_GRACE_SECONDS:
                raise CumulusCIException(
                    f"Decision tables: {tables[1]} No refresh has run and nothing has changed for "
                    f"{elapsed - idle_since}s, so waiting will not clear them. Fix any failure reason, refresh "
                    f"them (manage_decision_tables -o operation refresh -o developer_names <table>), then rerun this task. On a Trialforce-spun "
                    f"org a table can stay not built after an incremental refresh: see check_org_readiness.")
            # Only a check that succeeded this poll can say no build exists: after a failed one, `index`
            # is the last poll's reading and the queued build may have started since.
            if index[1].startswith("No index build") and not transient and elapsed >= NO_INDEX_BUILD_GRACE_SECONDS:
                raise CumulusCIException(f"Search index: {index[1]} Run rebuild_search_index, then rerun this task.")
            if elapsed + poll > timeout:
                pending = [f"{name}: {detail}" for name, (state, detail) in
                           (("Decision tables", tables), ("Search index", index)) if state != DONE]
                if transient:
                    # The readings above are from earlier checks, possibly different ones.
                    pending.append(f"The last check failed ({transient}), so these readings are from earlier checks.")
                if index_only:
                    raise CumulusCIException(
                        f"Still pending after {elapsed}s. {' '.join(pending)} Run wait_for_search_index again, and "
                        "resume the build once it passes. Only if the index build is stuck, run rebuild_search_index "
                        "first: it cancels a build in progress. If the org refuses the build's own rebuild as too "
                        "soon after another (HTTP 412), resume again a few minutes later.")
                raise CumulusCIException(
                    f"Still pending after {elapsed}s; the catalog cannot be transacted against until these "
                    f"finish. {' '.join(pending)} If an index build has shown in progress, or a completed "
                    f"one has waited for activation, for the whole wait, it may be stuck: run rebuild_search_index. Rerun this task, or check with "
                    f"check_org_readiness.")
            time.sleep(poll)
