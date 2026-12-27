"""Custom CumulusCI task to rebuild the Product Catalog (PCM) search index.

Starts a catalog index build via the Connect REST API
(``connect/pcm/index/deploy``) -- the same operation the ``rlmRebuildSearchIndex``
LWC (``RLM_RebuildSearchIndex`` Apex) performs from the UI, but driven from the
build so the product catalog is searchable after ``prepare_rlm_org``.

The Apex path needs a Visualforce-page session id because a Lightning session
cannot call Connect APIs; a CCI task already holds a full API session
(``org_config.access_token``), so this task talks to the REST endpoint directly
and has no dependency on the Apex/VF page being deployed.

The index build is asynchronous: this task initiates it and logs the snapshot
id, but does not wait for the build to finish (matching the LWC behavior).

``CheckSearchIndexReadiness`` answers the question the rebuild leaves open: has the
index been built in this org, and did it complete? See its docstring for why the
answer comes from the build logs and not the index status.
"""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, option_text, project_api_version

try:
    from cumulusci.tasks.salesforce import BaseSalesforceApiTask
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
except ImportError:  # allow import without cumulusci (e.g. offline doc tooling)
    BaseSalesforceApiTask = object
    CumulusCIException = Exception
    TaskOptionsError = ValueError


PCM_INDEX_DEPLOY_PATH = "connect/pcm/index/deploy"
PCM_INDEX_SNAPSHOTS_PATH = "connect/pcm/index/snapshots"
# The CCI org config key RebuildSearchIndex saves its request time under, for wait_for_org_readiness.
REQUESTED_AT_KEY = "rlm_search_index_requested_at"

READY = "Ready"
NOT_BUILT_HERE = "Not built in this org"
BUILDING = "Building"
FAILED = "Failed"
NO_INDEX = "No index"


def _parse_time(value):
    """An API timestamp (``2026-10-27T22:18:30.000Z`` or ``…+0000``) as an aware datetime."""
    if not value or not isinstance(value, str):
        return None
    text = value.replace("Z", "+00:00")
    if len(text) > 5 and text[-5] in "+-" and text[-3] != ":":
        text = text[:-2] + ":" + text[-2:]  # +0000 -> +00:00, for fromisoformat
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None  # treated as undated, like a build still running


def request_time(date_header):
    """An HTTP ``Date`` header (``Sun, 29 Nov 2026 11:45:20 GMT``) as an API timestamp, or None."""
    try:
        parsed = parsedate_to_datetime(date_header)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed is None or parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def index_readiness(snapshots_response, org_created):
    """
    The search index verdict for one org, from ``GET connect/pcm/index/snapshots``.

    Judged by the build LOGS of the active snapshot, not ``lastBuildStatus``: measured on a
    264 org, that field read IN_PROGRESS before, during and after a full rebuild that the
    logs show completing. A build's log reads IN_PROGRESS with no completion time, then
    COMPLETED. It can run on a snapshot that is not active yet: on a fresh 264 org,
    ``rebuild_search_index`` started its build on a snapshot at activationStatus NONE.

    The newest build finished since the org was created is taken from every snapshot that is
    not expired, because a rebuild can end before its snapshot is active. If it did not
    complete, it is named in the detail of a Ready verdict, and is the verdict when no active
    build was completed here. If it completed on a snapshot not active yet while no active
    build was completed here, the verdict is Building until it activates.

    A completed build counts only if it finished after the org was created. The entities
    behind this endpoint are org data, so a spun org may show the template's build for an
    index never built in it (unverified on a real spin; an org that copies none reads
    "No index", which is not Ready either).

    Returns (verdict, detail). ``org_created`` is the ``Organization.CreatedDate`` string.
    """
    created = _parse_time(org_created)
    if created is None:
        # Without it an inherited build would count as built here: the one false pass
        # this check exists to prevent.
        raise ValueError(f"Organization.CreatedDate is unreadable: {org_created!r}")
    snapshots = (snapshots_response or {}).get("snapshots") or []

    def logs_of(selected):
        return [log for snapshot in selected
                for index in snapshot.get("snapshotIndexes") or []
                for log in index.get("indexLogs") or []]

    def finished(log):
        return _parse_time(log.get("completionTime"))

    logs = logs_of([s for s in snapshots if s.get("activationStatus") == "ACTIVE"])
    # A build may run, and end, on a snapshot that isn't active yet (a first build, or a
    # rebuild that fails before activation), so in-flight and newest-finished builds are taken
    # from any snapshot except an expired one, whose builds are over.
    live = logs_of([s for s in snapshots if s.get("activationStatus") != "EXPIRED"])
    terminal = {"COMPLETED", "FAILED"}
    running = [l for l in live if l.get("indexBuildStatus") not in terminal and not finished(l)]
    # Builds finished before the org was created were inherited: they say nothing about this org.
    dated_live = [l for l in live if finished(l) and finished(l) > created]
    newest = max(dated_live, key=finished) if dated_live else None
    # Built here but its snapshot not active yet: activation follows, so not a reason to rebuild.
    awaiting = (newest is not None and newest.get("indexBuildStatus") == "COMPLETED"
                and not any(newest is l for l in logs))
    awaiting_detail = (f"A build completed at {newest.get('completionTime')} on a snapshot that is not active yet. "
                       "Check again in a few minutes.") if awaiting else ""
    if not logs:
        if running:
            return BUILDING, "A build is in progress on a snapshot that is not active yet. Check again in a few minutes."
        if newest is not None and newest.get("indexBuildStatus") != "COMPLETED":
            return FAILED, (f"The latest build ended {newest.get('indexBuildStatus')} at {newest.get('completionTime')} "
                            f"on a snapshot that is not active: {newest.get('message') or 'no message'}. "
                            "Run rebuild_search_index.")
        if awaiting:
            return BUILDING, awaiting_detail
        return NO_INDEX, "No active snapshot has an index build on record. Run rebuild_search_index."

    completed = [l for l in logs if finished(l) and l.get("indexBuildStatus") == "COMPLETED"]
    here = [l for l in completed if finished(l) > created]
    if here:
        latest = max(here, key=finished)
        detail = (f"{latest.get('indexBuildType', '?')} build completed "
                  f"{latest.get('completionTime')}, after the org was created ({org_created}).")
        if newest is not latest and newest.get("indexBuildStatus") != "COMPLETED":
            detail += (f" A later build ended {newest.get('indexBuildStatus')} at {newest.get('completionTime')} "
                       f"({newest.get('message') or 'no message'}); the completed one still serves.")
        return READY, detail
    if running:
        statuses = sorted({str(l.get("indexBuildStatus")) for l in running})
        return BUILDING, (f"A build is in progress ({', '.join(statuses)}) and none has completed in this org yet. "
                          "Check again in a few minutes.")
    if newest is not None and newest.get("indexBuildStatus") != "COMPLETED":
        # FAILED, or a terminal status this check doesn't know, named as reported.
        return FAILED, (f"The latest build ended {newest.get('indexBuildStatus')} at {newest.get('completionTime')}: "
                        f"{newest.get('message') or 'no message'}. Run rebuild_search_index.")
    if awaiting:
        return BUILDING, awaiting_detail
    if completed:
        latest = max(completed, key=finished)
        return NOT_BUILT_HERE, (f"The newest completed build ({latest.get('completionTime')}) predates the org "
                                f"({org_created}): it was inherited, not built here. Run rebuild_search_index.")
    return FAILED, "No build has completed. Run rebuild_search_index."


class RebuildSearchIndex(BaseSalesforceApiTask):
    """Initiate a Product Catalog (PCM) search index build.

    POSTs to ``connect/pcm/index/deploy`` to start a catalog index build. The
    build runs asynchronously on the platform (allow several minutes); this task
    only initiates it and reports the snapshot id, mirroring the
    ``rlmRebuildSearchIndex`` LWC. Run it after the catalog data and the index
    configuration are in place (in ``prepare_rlm_org`` it is the last step of
    ``prepare_pricing_discovery``, step 27.5). With ``index_and_search`` on, a build also runs it
    earlier, as ``start_first_search_index``: Index and Search needs an active index first.

    A request that fails (no response or a non-2xx one) fails the task by default:
    ``prepare_rlm_org``'s last step, ``wait_for_org_readiness``, waits for the build this task
    starts, so a build that could not start one should stop here, where rerunning the step
    retries it. Set ``raise_on_failure`` false to warn and continue.

    A request that starts a build saves its server time in the CCI org config, and returns
    it as ``requested_at``: the wait counts only builds that finished after it.
    """

    task_options = {
        "build_type": {
            "description": "PCM index build type. Default (also when blank): FULL. A list is refused.",
            "required": False,
        },
        "activation_type": {
            "description": "Snapshot activation type. Default (also when blank): IMMEDIATE. A list is refused.",
            "required": False,
        },
        "raise_on_failure": {
            "description": (
                "If True (the default), fail when the request fails (no response or a "
                "non-2xx one). False warns and continues; the catalog index can then be "
                "rebuilt later via the Build Catalog Index component. Blank is the default; "
                "a list or an unparseable value is refused."
            ),
            "required": False,
        },
    }

    def _run_task(self):
        import requests

        # Read before the request: None, blank or whitespace is the default; a list, or a
        # boolean that isn't one, is a TaskOptionsError naming the option.
        build_type = option_text(self.options.get("build_type"), "build_type", TaskOptionsError) or "FULL"
        activation_type = (
            option_text(self.options.get("activation_type"), "activation_type", TaskOptionsError) or "IMMEDIATE"
        )
        raise_on_failure = option_flag(
            self.options.get("raise_on_failure"), "raise_on_failure", TaskOptionsError, default=True
        )

        try:
            api_version = project_api_version(self.project_config, CumulusCIException)
        except CumulusCIException as e:
            return self._handle_failure(str(e), raise_on_failure)
        url = (
            f"{self.org_config.instance_url}/services/data/v{api_version}"
            f"/{PCM_INDEX_DEPLOY_PATH}"
        )
        headers = {
            "Authorization": f"Bearer {self.org_config.access_token}",
            "Content-Type": "application/json",
        }
        body = {
            "snapshot": {"activationType": activation_type},
            "buildType": build_type,
        }

        self.logger.info(
            f"Starting PCM catalog search index build "
            f"(buildType={build_type}, activationType={activation_type})..."
        )
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=60)
        except requests.RequestException as e:
            return self._handle_failure(str(e), raise_on_failure)

        if 200 <= resp.status_code < 300:
            try:
                data = resp.json()
            except ValueError:
                data = {}
            snapshot = (data or {}).get("snapshot") or {}
            snapshot_id = snapshot.get("id")
            activation_status = snapshot.get("activationStatus")
            self.logger.info(
                f"PCM catalog search index build initiated (snapshot "
                f"{snapshot_id}, activationStatus={activation_status}). "
                "Completion is asynchronous; allow several minutes."
            )
            requested_at = self._record_request_time(resp.headers.get("Date"))
            self.return_values = {
                "snapshot_id": snapshot_id,
                "activation_status": activation_status,
                "requested_at": requested_at,
            }
            return self.return_values

        return self._handle_failure(
            f"HTTP {resp.status_code} - {resp.text}", raise_on_failure
        )

    def _record_request_time(self, date_header):
        """Save the server time of the request in the CCI org config, and return it.

        ``wait_for_org_readiness`` counts only index builds that finished after it, so on a
        rerun an earlier build cannot pass (or fail) the wait. It is kept in the org config
        because the build harness runs each step as its own ``cci`` command, so a flow
        return value would not reach the wait there. Taken from the response's ``Date``
        header: the server's clock, the one the build logs use.
        """
        requested_at = request_time(date_header)
        if requested_at is None:
            self.logger.warning(
                f"The response had no readable Date header ({date_header!r}), so the request time "
                "was not recorded: wait_for_org_readiness will use the last request time recorded for this "
                "org, or, if there is none, accept any build finished since the org was created.")
            return None
        self.org_config.config[REQUESTED_AT_KEY] = requested_at
        try:
            self.org_config.save()
        except Exception as e:  # the in-memory value still reaches a wait in the same flow run
            self.logger.warning(f"Could not save the request time to the org config: {e}")
        else:
            self.logger.info(f"Saved the request time ({requested_at}) for wait_for_org_readiness.")
        return requested_at

    def _handle_failure(self, detail, raise_on_failure):
        message = f"PCM catalog search index build could not be started: {detail}"
        if raise_on_failure:
            raise CumulusCIException(message)
        self.logger.warning(
            message
            + " -- continuing the build; rebuild manually via the "
            "'Build Catalog Index' component if needed."
        )
        self.return_values = {"snapshot_id": None, "activation_status": None, "requested_at": None}
        return self.return_values


class CheckSearchIndexReadiness(BaseSalesforceApiTask):
    """Report whether the Product Catalog search index was built in this org and completed.

    Reads ``connect/pcm/index/snapshots`` and ``Organization.CreatedDate``; the verdict
    rules are in ``index_readiness``. Changes nothing. Pass ``strict`` to fail on any verdict
    other than Ready.
    """

    task_options = {
        "strict": {
            "description": (
                "If True, fail unless the index is Ready. Default: False (report only), also when "
                "blank; a list or an unparseable value is refused."
            ),
            "required": False,
        },
    }

    def _run_task(self):
        import requests

        strict = option_flag(self.options.get("strict"), "strict", TaskOptionsError)
        api_version = project_api_version(self.project_config, CumulusCIException)
        base = f"{self.org_config.instance_url}/services/data/v{api_version}"
        headers = {"Authorization": f"Bearer {self.org_config.access_token}"}

        resp = requests.get(f"{base}/{PCM_INDEX_SNAPSHOTS_PATH}", headers=headers,
                            params={"numberOfIndexLogs": 25}, timeout=60)
        if not 200 <= resp.status_code < 300:
            raise CumulusCIException(
                f"Could not read the search index snapshots: HTTP {resp.status_code} - {resp.text}")
        try:
            snapshots = resp.json()
        except ValueError:
            raise CumulusCIException(f"The search index snapshots response was not JSON: {resp.text[:500]}")
        org = requests.get(f"{base}/query", headers=headers,
                           params={"q": "SELECT CreatedDate FROM Organization"}, timeout=60)
        if not 200 <= org.status_code < 300:
            raise CumulusCIException(
                f"Could not read Organization.CreatedDate: HTTP {org.status_code} - {org.text}")
        try:
            created = org.json()["records"][0]["CreatedDate"]
        except (ValueError, KeyError, IndexError):
            raise CumulusCIException(f"Could not read Organization.CreatedDate from: {org.text[:500]}")

        try:
            verdict, detail = index_readiness(snapshots, created)
        except ValueError as e:
            raise CumulusCIException(str(e))
        except (AttributeError, TypeError) as e:
            raise CumulusCIException(f"Unexpected search index snapshots response ({e}): {resp.text[:500]}")
        log = self.logger.info if verdict == READY else self.logger.warning
        log(f"Search index: {verdict}. {detail}")
        self.return_values = {"verdict": verdict, "detail": detail}
        if strict and verdict != READY:
            raise CumulusCIException(f"Search index is not ready: {verdict}. {detail}")
        return self.return_values
