"""Guarded Salesforce CLI operations for isolated scratch-org builds.

This module is deliberately the only live CLI boundary for the isolated
runner. It keeps CLI output private and returns only validated identity data.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import date
from typing import Any

from .auth_pipe import HandoffError, transfer

_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@+-]*\Z")
_ORG_ID = re.compile(r"00D[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?\Z")
_USERNAME = re.compile(r"[^\s'\"\\]{1,255}\Z")
_TIMEOUT = 120


class SalesforceError(RuntimeError):
    """A sanitized live Salesforce operation failure."""


def _token(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _TOKEN.fullmatch(value):
        raise SalesforceError(f"Invalid {label}")
    return value


def _run(prefix: list[str], args: list[str], *, label: str) -> dict:
    if (not isinstance(prefix, list) or not prefix or
            any(not isinstance(part, str) or not part for part in prefix)):
        raise SalesforceError("Invalid Salesforce CLI command prefix")
    try:
        completed = subprocess.run(
            [*prefix, *args], cwd="/", env={}, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            timeout=_TIMEOUT, check=False,
        )
        payload = json.loads(completed.stdout or "")
    except subprocess.TimeoutExpired:
        raise SalesforceError(f"{label} timed out") from None
    except (OSError, ValueError, TypeError):
        raise SalesforceError(f"{label} failed") from None
    if completed.returncode or not isinstance(payload, dict) or payload.get("status") != 0:
        raise SalesforceError(f"{label} failed")
    return payload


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
        "SELECT ScratchOrg, SignupUsername, Status, DurationDays, ExpirationDate, Edition "
        f"FROM ScratchOrgInfo WHERE SignupUsername = '{literal}'",
        label="Scratch record check",
    )
    if len(records) != 1:
        raise SalesforceError("Scratch record is missing or ambiguous")
    return records[0]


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

    def preflight(self, hub: str) -> dict:
        hub = _token(hub, "Dev Hub alias")
        hub_id = _one_org(self.host, hub, label="Dev Hub identity check")
        limits = _run(self.host, ["org", "list", "limits", "--target-org", hub, "--json"], label="Dev Hub limits check")
        rows = limits.get("result")
        by_name = {row.get("name"): row for row in rows if isinstance(row, dict)} if isinstance(rows, list) else {}
        try:
            remaining = int(by_name["ActiveScratchOrgs"]["remaining"])
            daily = int(by_name["DailyScratchOrgs"]["remaining"])
        except (KeyError, TypeError, ValueError):
            raise SalesforceError("Dev Hub limits are unavailable") from None
        if daily < 0 or remaining < 0:
            raise SalesforceError("Dev Hub limits are unavailable")
        return {"hub_id": hub_id, "active": remaining, "daily": daily}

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

    def authorize(self, hub: str, hub_id: str) -> None:
        hub = _token(hub, "Dev Hub alias")
        if self.worker is None or not _ORG_ID.fullmatch(hub_id or ""):
            raise SalesforceError("Worker authorization inputs are invalid")
        if _one_org(self.host, hub, label="Dev Hub identity check") != hub_id:
            raise SalesforceError("Dev Hub identity changed")
        try:
            transfer(self.host, self.worker, hub, "build-hub", timeout=_TIMEOUT)
        except HandoffError:
            raise SalesforceError("Dev Hub authorization transfer failed") from None
        _run(self.worker, ["config", "set", "--global", "target-dev-hub=build-hub", "--json"], label="Worker Dev Hub selection")
        selected = _run(self.worker, ["config", "get", "target-dev-hub", "--json"], label="Worker Dev Hub selection check")
        setting = selected.get("result")
        if not isinstance(setting, list) or not any(
            isinstance(row, dict) and (row.get("key") or row.get("name")) == "target-dev-hub"
            and row.get("value") == "build-hub"
            for row in setting
        ):
            raise SalesforceError("Worker Dev Hub selection mismatch")
        if _one_org(self.worker, "build-hub", label="Worker Dev Hub identity check") != hub_id:
            raise SalesforceError("Worker Dev Hub identity mismatch")

    def identify(self, job: dict, hub_id: str) -> dict:
        if not isinstance(job, dict) or self.worker is None:
            raise SalesforceError("Scratch identity inputs are invalid")
        alias = _token(job.get("worker_sf_alias", job.get("sf_alias")), "worker scratch alias")
        hub = _token(job.get("dev_hub"), "Dev Hub alias")
        if _one_org(self.host, hub, label="Dev Hub identity check") != hub_id:
            raise SalesforceError("Dev Hub identity changed")
        worker_id = _one_org(self.worker, alias)
        if worker_id[:15] == hub_id[:15]:
            raise SalesforceError("Worker org is the Dev Hub")
        display = _display(self.worker, alias)
        username = display.get("username")
        if (not isinstance(username, str) or not _USERNAME.fullmatch(username)
                or display.get("id") != worker_id):
            raise SalesforceError("Worker scratch username or org ID is invalid")
        record = _scratch_record(self.host, hub, username)
        expiration = _date(record.get("ExpirationDate"))
        edition = record.get("Edition")
        duration = record.get("DurationDays")
        record_id = record.get("ScratchOrg")
        if (record.get("SignupUsername") != username or str(record.get("Status", "")).casefold() != "active"
                or expiration is None or not isinstance(edition, str) or type(duration) is not int
                or duration != job.get("days") or not isinstance(record_id, str) or not _ORG_ID.fullmatch(record_id)):
            raise SalesforceError("Scratch record does not match the live worker org")
        if record["ScratchOrg"][:15] != worker_id[:15]:
            raise SalesforceError("Scratch org identity mismatch")
        return {"org_id": worker_id, "username": username, "expiration": expiration, "edition": edition}

    def handoff(self, job: dict, identity: dict, alias: str, *, recover: bool = False) -> None:
        if self.worker is None or not isinstance(identity, dict) or not isinstance(job, dict):
            raise SalesforceError("Scratch handoff inputs are invalid")
        alias = _token(alias, "host scratch alias")
        source = _token(job.get("worker_sf_alias", job.get("sf_alias")), "worker scratch alias")
        expected_id = identity.get("org_id")
        username = identity.get("username")
        if (not isinstance(expected_id, str) or not _ORG_ID.fullmatch(expected_id)
                or not isinstance(username, str) or not _USERNAME.fullmatch(username)):
            raise SalesforceError("Scratch handoff identity is invalid")
        if _one_org(self.worker, source) != expected_id:
            raise SalesforceError("Worker scratch identity changed")
        hub = _token(job.get("dev_hub"), "Dev Hub alias")
        hub_id = _one_org(self.host, hub, label="Dev Hub identity check")
        if hub_id[:15] == expected_id[:15]:
            raise SalesforceError("Scratch org identity collides with the Dev Hub")
        if recover:
            try:
                if _one_org(self.host, alias) == expected_id and _display(self.host, alias).get("username") == username:
                    self.verify(alias, identity)
                    return
            except SalesforceError:
                pass
        self.ensure_free(alias)
        self.ensure_free(username)
        try:
            transfer(self.worker, self.host, source, alias, timeout=_TIMEOUT)
        except HandoffError:
            raise SalesforceError("Scratch login transfer failed") from None
        self.verify(alias, identity)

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
