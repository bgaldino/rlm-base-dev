"""Guarded Salesforce CLI operations for isolated scratch-org builds.

This module is deliberately the only live CLI boundary for the isolated
runner. It keeps CLI output private and returns only validated identity data.
"""

from __future__ import annotations

import json
import re
from datetime import date, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from .auth_pipe import HandoffError, transfer
from .sf_cli import NAME, run_cli

_ORG_ID = re.compile(r"00D[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?\Z")
SIGNUP_ID = re.compile(r"\b2SR[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?\b")
# Verified local validation errors do not reach the signup endpoint. The two
# remote codes are emitted only after ScratchOrgInfo reaches Status=Error.
_LOCAL_SIGNUP_REJECTIONS = {
    "orgSnapshot", "InvalidAncestorId", "DurationDaysValidationMinError",
    "DurationDaysValidationMaxError", "DurationDaysNotIntError",
}
_REMOTE_SIGNUP_REJECTIONS = {"RemoteOrgSignupFailed", "signupFailedUnknown"}
_USERNAME = re.compile(r"[^\s'\"\\]{1,255}\Z")
_TIMEOUT = 120


class SalesforceError(RuntimeError):
    """A sanitized live Salesforce operation failure."""

    signup_id: str | None = None


def _token(value: Any, label: str) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise SalesforceError(f"Invalid {label}")
    return value


def _run(prefix: list[str], args: list[str], *, label: str, timeout: int = _TIMEOUT) -> dict:
    if (not isinstance(prefix, list) or not prefix or
            any(not isinstance(part, str) or not part for part in prefix)):
        raise SalesforceError("Invalid Salesforce CLI command prefix")
    completed = run_cli([*prefix, *args], label=label, error=SalesforceError, timeout=timeout)
    try:
        payload = json.loads(completed.stdout or "")
    except (ValueError, TypeError):
        raise SalesforceError(f"{label} failed") from None
    if (completed.returncode or not isinstance(payload, dict)
            or type(payload.get("status")) is not int or payload["status"] != 0):
        error = SalesforceError(f"{label} failed")
        if (args[:3] == ["org", "create", "scratch"] and completed.returncode != 69
                and isinstance(payload, dict) and type(payload.get("status")) is int
                and payload["status"] != 0):
            code = payload.get("name")
            if code in _LOCAL_SIGNUP_REJECTIONS:
                error.signup_rejection = "local"
            elif code in _REMOTE_SIGNUP_REJECTIONS:
                error.signup_rejection = "remote"
        # sf reports a timed-out signup in the JSON error message. Retain
        # only its unique request ID, never the message or raw output.
        if (args[:3] == ["org", "create", "scratch"] and completed.returncode == 69
                and isinstance(payload, dict) and isinstance(payload.get("message"), str)):
            ids = set(SIGNUP_ID.findall(payload["message"]))
            if len(ids) == 1:
                error.signup_id = ids.pop()
        raise error
    return payload


def _quota_rest(prefix: list[str], hub: str, path: str) -> dict:
    payload = _run(prefix, ["api", "request", "rest", path, "--target-org", hub,
                            "--method", "GET", "--json"], label="Dev Hub limits check")
    result = payload.get("result")
    if not isinstance(result, dict) or type(result.get("statusCode")) is not int or result["statusCode"] != 200:
        raise SalesforceError("Dev Hub limits are unavailable")
    return result


def _query(prefix: list[str], alias: str, soql: str, *, label: str) -> list[dict]:
    payload = _run(prefix, ["data", "query", "--query", soql, "--target-org", alias, "--json"], label=label)
    result = payload.get("result")
    records = result.get("records") if isinstance(result, dict) else None
    if not isinstance(records, list) or any(not isinstance(row, dict) for row in records):
        raise SalesforceError(f"{label} returned invalid data")
    return records


def _one_org(prefix: list[str], alias: str, *, label: str = "Organization identity check") -> str:
    records = _query(prefix, alias, "SELECT Id FROM Organization", label=label)
    if len(records) != 1 or not isinstance(records[0].get("Id"), str) or not _ORG_ID.fullmatch(records[0]["Id"]):
        raise SalesforceError(f"{label} returned invalid identity")
    return records[0]["Id"]


def _display(prefix: list[str], alias: str) -> dict:
    payload = _run(prefix, ["org", "display", "--target-org", alias, "--json"], label="Org display")
    result = payload.get("result")
    if not isinstance(result, dict):
        raise SalesforceError("Org display returned invalid data")
    return result


def _scratch_record(prefix: list[str], hub: str, username: str) -> dict:
    # Usernames are constrained and escaped before being placed in SOQL.
    if not isinstance(username, str) or not _USERNAME.fullmatch(username):
        raise SalesforceError("Invalid scratch username")
    literal = username.replace("\\", "\\\\").replace("'", "\\'")
    records = _query(
        prefix, hub,
        "SELECT Id, ScratchOrg, SignupUsername, Status, DurationDays, ExpirationDate, Edition, CreatedDate "
        f"FROM ScratchOrgInfo WHERE SignupUsername = '{literal}'",
        label="Scratch record check",
    )
    if len(records) != 1:
        raise SalesforceError("Scratch record is missing or ambiguous")
    return records[0]


def scratch_edition(prefix, alias, org_id, record):
    """Trialforce signups can leave ScratchOrgInfo.Edition null."""
    edition = record.get("Edition")
    if edition is None or edition == "":
        rows = _query(prefix, alias, "SELECT Id, OrganizationType FROM Organization",
                      label="Scratch edition check")
        if len(rows) != 1 or rows[0].get("Id") != org_id:
            raise SalesforceError("Scratch edition identity mismatch")
        edition = rows[0].get("OrganizationType")
    if not isinstance(edition, str) or not edition.strip():
        raise SalesforceError("Scratch edition is unavailable")
    return edition


def _date(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


class Salesforce:
    def __init__(self, host: list[str], worker: list[str] | None = None):
        self.host = host
        self.worker = worker

    def assert_hub(self, hub: str, hub_id: str) -> None:
        if _one_org(self.host, hub, label="Dev Hub identity check") != hub_id:
            raise SalesforceError("Dev Hub identity changed")

    def active_scratch_record(self, hub: str, username: str, org_id: str, days: int) -> tuple[dict, str]:
        """Match the live org to one active signup in the original Dev Hub."""
        record = _scratch_record(self.host, hub, username)
        expiration = _date(record.get("ExpirationDate"))
        duration = record.get("DurationDays")
        record_id = record.get("ScratchOrg")
        if (record.get("SignupUsername") != username or str(record.get("Status", "")).casefold() != "active"
                or expiration is None or type(duration) is not int or duration != days
                or not isinstance(record_id, str) or not _ORG_ID.fullmatch(record_id)
                or record_id[:15] != org_id[:15]):
            raise SalesforceError("Scratch record does not match the live org")
        return record, expiration

    def preflight(self, hub: str) -> dict:
        """Read capacity and its observation time from the same host-authenticated response."""
        hub = _token(hub, "Dev Hub alias")
        hub_id = _one_org(self.host, hub, label="Dev Hub identity check")
        versions = _quota_rest(self.host, hub, "/services/data/").get("body")
        if not isinstance(versions, list) or not versions:
            raise SalesforceError("Dev Hub REST versions are unavailable")
        advertised = {}
        for row in versions:
            version = row.get("version") if isinstance(row, dict) else None
            if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,2}", version):
                raise SalesforceError("Dev Hub REST versions are unavailable")
            # Real Hubs can advertise a second latest-version row at this alias.
            # Use an explicit numeric resource so the read stays pinned.
            if row.get("url") == "/services/data/latest":
                continue
            if row.get("url") != f"/services/data/v{version}":
                raise SalesforceError("Dev Hub REST versions are unavailable")
            advertised[tuple(map(int, version.split(".")))] = row["url"]
        if not advertised:
            raise SalesforceError("Dev Hub REST versions are unavailable")
        response = _quota_rest(self.host, hub, advertised[max(advertised)] + "/limits")
        headers, limits = response.get("headers"), response.get("body")
        try:
            dates = [value for key, value in headers.items() if key.casefold() == "date"] if isinstance(headers, dict) else []
            now = parsedate_to_datetime(dates[0]) if len(dates) == 1 and isinstance(dates[0], str) else None
        except (ValueError, TypeError, OverflowError):
            now = None
        if now is None or now.tzinfo is None:
            raise SalesforceError("Dev Hub server time is unavailable")
        if not isinstance(limits, dict):
            raise SalesforceError("Dev Hub limits are unavailable")
        result = dict(hub_id=hub_id, observed_at=now.astimezone(timezone.utc).isoformat())
        for key, name in (("active", "ActiveScratchOrgs"), ("daily", "DailyScratchOrgs")):
            row = limits.get(name)
            if (not isinstance(row, dict) or type(row.get("Max")) is not int
                    or type(row.get("Remaining")) is not int or not 0 <= row["Remaining"] <= row["Max"]):
                raise SalesforceError("Dev Hub limits are unavailable")
            result[key] = row["Remaining"]
        self.assert_hub(hub, hub_id)
        return result

    def ensure_free(self, alias: str) -> None:
        alias = _token(alias, "Salesforce alias")
        payload = _run(self.host, ["alias", "list", "--json"], label="Alias availability check")
        result = payload.get("result")
        if not isinstance(result, list):
            raise SalesforceError("Alias availability check returned invalid data")
        if any(isinstance(row, dict) and any(
            isinstance(row.get(field), str) and row[field].casefold() == alias.casefold()
            for field in ("alias", "value")
        ) for row in result):
            raise SalesforceError("Salesforce alias is already in use")

    def verify_worker_login(self, job: dict, identity: dict, *, allow_personas=False) -> None:
        """Host creation permits exactly one scratch login in the worker."""
        if self.worker is None:
            raise SalesforceError("Worker is unavailable")
        rows = _run(self.worker, ["org", "list", "auth", "--json"], label="Worker logins").get("result")
        # Persona creation is scratch-only and registers additional users of
        # this same org. Foreign orgs remain forbidden throughout the build.
        if (not isinstance(rows, list) or (not allow_personas and len(rows) != 1)
                or any(not isinstance(row, dict) or row.get("orgId") != identity["org_id"] for row in rows)
                or sum(row.get("username") == identity["username"] for row in rows) != 1
                or _one_org(self.worker, job.get("worker_sf_alias", job["sf_alias"])) != identity["org_id"]):
            raise SalesforceError("Expected only the host-created scratch login in this worker")

    def provision_worker(self, job: dict, identity: dict, hub_id: str) -> None:
        """Send only the verified scratch user's login, never the selected Hub."""
        if self.worker is None or identity["org_id"][:15] == hub_id[:15]:
            raise SalesforceError("Unsafe scratch identity")
        self.verify(job["sf_alias"], identity)
        if _one_org(self.host, identity["username"]) != identity["org_id"]:
            raise SalesforceError("Host scratch username changed")
        try:
            transfer(self.host, self.worker, identity["username"],
                     job.get("worker_sf_alias", job["sf_alias"]), timeout=_TIMEOUT)
        except HandoffError:
            raise SalesforceError("Scratch authorization transfer failed") from None
        self.verify_worker_login(job, identity)

    def identify(self, job: dict, hub_id: str) -> dict:
        if not isinstance(job, dict) or self.worker is None:
            raise SalesforceError("Scratch identity inputs are invalid")
        alias = _token(job.get("worker_sf_alias", job.get("sf_alias")), "worker scratch alias")
        hub = _token(job.get("dev_hub"), "Dev Hub alias")
        self.assert_hub(hub, hub_id)
        worker_id = _one_org(self.worker, alias)
        if worker_id[:15] == hub_id[:15]:
            raise SalesforceError("Worker org is the Dev Hub")
        display = _display(self.worker, alias)
        username = display.get("username")
        if (not isinstance(username, str) or not _USERNAME.fullmatch(username)
                or display.get("id") != worker_id):
            raise SalesforceError("Worker scratch username or org ID is invalid")
        record, expiration = self.active_scratch_record(hub, username, worker_id, job.get("days"))
        edition = scratch_edition(self.worker, alias, worker_id, record)
        return {"org_id": worker_id, "username": username, "expiration": expiration, "edition": edition}

    def verify(self, alias: str, identity: dict) -> None:
        alias = _token(alias, "host scratch alias")
        if not isinstance(identity, dict):
            raise SalesforceError("Scratch identity is invalid")
        expected = identity.get("org_id")
        username = identity.get("username")
        expiration = identity.get("expiration")
        if not isinstance(expected, str) or not _ORG_ID.fullmatch(expected) or not isinstance(username, str):
            raise SalesforceError("Scratch identity is invalid")
        actual = _one_org(self.host, alias, label="Host scratch identity check")
        display = _display(self.host, alias)
        if actual != expected or display.get("username") != username or display.get("id") != expected:
            raise SalesforceError("Host scratch identity mismatch")
        if not expiration or _date(display.get("expirationDate")) != expiration:
            raise SalesforceError("Host scratch record mismatch")


# URL login transports credentials, but the worker CLI otherwise regards even
# an independently verified scratch org as a regular org. Use the installed
# CLI's state API and never move a host auth file or a Hub login into Docker.
_SCRATCH_METADATA = """
const {createRequire} = require("node:module");
const {realpathSync} = require("node:fs");
const sf = createRequire(realpathSync(process.argv[1]));
const {AuthInfo, Org} = sf("@salesforce/core");
(async () => {
    const [username, orgId, expirationDate] = process.argv.slice(2);
    const auth = await AuthInfo.create({username});
    const fields = auth.getFields();
    if (fields.username !== username || fields.orgId !== orgId ||
        fields.isDevHub || fields.isSandbox) throw Error();
    await auth.save({isScratch: true, expirationDate});
    const org = await Org.create({aliasOrUsername: username});
    if (!org.isScratch() || org.getOrgId() !== orgId) throw Error();
})().catch(() => { process.exitCode = 1; });
"""


def register_worker_scratch(docker, job, owner, identity):
    """Call only after verifying the active Hub record and the worker login."""
    docker.exec(job, owner, [
        "sh", "-c", 'exec node -e "$1" "$(command -v sf)" "$2" "$3" "$4"',
        "register-scratch", _SCRATCH_METADATA, identity["username"], identity["org_id"], identity["expiration"],
    ])
