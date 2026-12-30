"""Create and independently verify a scratch org in the trusted host CLI."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import hub_compat, live_auth
from .sf_cli import NAME


class SignupRejected(live_auth.SalesforceError):
    """A create request ended with verified local or remote rejection evidence."""

    def __init__(self, *, remote_attempt=False):
        super().__init__("Scratch signup was rejected")
        self.remote_attempt = remote_attempt


def _timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _login_rows(value):
    """Walk the stable JSON payload without depending on org-list grouping names."""
    if isinstance(value, dict):
        if isinstance(value.get("username"), str):
            yield value
        for child in value.values():
            yield from _login_rows(child)
    elif isinstance(value, list):
        for child in value:
            yield from _login_rows(child)


def _check_alias_username_free(host, alias):
    payload = live_auth._run(host, ["org", "list", "auth", "--json"], label="Host login collision check")
    result = payload.get("result")
    if not isinstance(result, (dict, list)):
        raise live_auth.SalesforceError("Host login collision check returned invalid data")
    for row in _login_rows(result):
        if row["username"].casefold() == alias.casefold():
            raise live_auth.SalesforceError("Scratch alias collides with an existing host username")


def create_scratch(host: list[str], directory: Path, job: dict, hub_id: str, *, before_request=None,
                   on_request_id=None) -> dict:
    """Create one scratch org and return only identity fields checked on the host.

    The create request is deliberately issued once. A timeout or malformed response
    may mean Salesforce accepted the request, so callers must recover by inspection
    rather than retrying the destructive/ambiguous signup.

    ``on_request_id`` receives the signup request ID as soon as a reply carries one,
    before the reply is judged, so the caller can save it for recovery. Any error
    raised after that carries the ID too.
    """
    if not isinstance(job, dict):
        raise live_auth.SalesforceError("Scratch creation inputs are invalid")
    hub = live_auth._token(job.get("dev_hub"), "Dev Hub alias")
    alias = live_auth._token(job.get("sf_alias"), "host scratch alias")
    shape = job.get("org_shape")
    days = job.get("days")
    if not isinstance(shape, str) or not NAME.fullmatch(shape) or type(days) is not int or not 1 <= days <= 30:
        raise live_auth.SalesforceError("Scratch shape or duration is invalid")
    if not isinstance(hub_id, str) or not live_auth._ORG_ID.fullmatch(hub_id):
        raise live_auth.SalesforceError("Dev Hub identity is invalid")

    root = Path(directory)
    if root.is_symlink() or not root.is_dir():
        raise live_auth.SalesforceError("Job directory is invalid")
    try:
        config_file, definition = hub_compat.shape_definition(root, shape)
    except (OSError, ValueError, TypeError):
        raise live_auth.SalesforceError("Scratch definition is invalid") from None
    # Trialforce snapshots can take much longer to provision. Use the
    # definition, since custom shape names need not start with "tfid-".
    wait_minutes = 60 if definition.get("template") else 10
    sf = live_auth.Salesforce(host)
    sf.assert_hub(hub, hub_id)
    sf.ensure_free(alias)
    _check_alias_username_free(host, alias)
    if before_request is not None:
        before_request()
    started = datetime.now(timezone.utc)
    try:
        created_payload = live_auth._run(host, [
            "org", "create", "scratch", "--definition-file", str(config_file),
            "--no-namespace", "--target-dev-hub", hub, "--duration-days", str(days),
            "--alias", alias, "--wait", str(wait_minutes), "--json",
        ], label="Host scratch creation", timeout=(wait_minutes + 1) * 60)
    except live_auth.SalesforceError as exc:
        rejection = getattr(exc, "signup_rejection", None)
        if rejection in {"local", "remote"}:
            raise SignupRejected(remote_attempt=rejection == "remote") from None
        if exc.signup_id and on_request_id is not None:
            on_request_id(exc.signup_id)
        raise

    # A zero status with no identity proves nothing about which org the alias
    # names. Keep it ambiguous so reconciliation, which bars deletion, decides.
    result = created_payload.get("result") if isinstance(created_payload, dict) else None
    info = result.get("scratchOrgInfo") if isinstance(result, dict) else None
    request = info.get("Id") if isinstance(info, dict) else None
    signup_id = request if isinstance(request, str) and live_auth.SIGNUP_ID.fullmatch(request) else None
    # Save the request before judging the reply: a mismatch below must not lose
    # the only key that ties a later alias read to this signup.
    if signup_id is not None and on_request_id is not None:
        on_request_id(signup_id)
    try:
        if (not isinstance(result, dict) or not isinstance(result.get("orgId"), str)
                or not live_auth._ORG_ID.fullmatch(result["orgId"])
                or not isinstance(result.get("username"), str) or not result["username"]):
            raise live_auth.SalesforceError("Create response has no scratch identity")
        return confirm_signup(host, job, hub_id, started, created_payload, signup_id)
    except live_auth.SalesforceError as exc:
        if signup_id is not None:
            exc.signup_id = signup_id
        raise


def confirm_signup(host, job, hub_id, started, created_payload=None, signup_id=None):
    """Resolve an uncertain response by reading the original alias, never by replaying creation.

    ``signup_id`` is the saved ScratchOrgInfo request ID, when one is known.
    """
    alias, hub, days = job["sf_alias"], job["dev_hub"], job["days"]
    sf = live_auth.Salesforce(host)
    sf.assert_hub(hub, hub_id)
    org_id = live_auth._one_org(host, alias, label="Created scratch identity check")
    if org_id[:15] == hub_id[:15]:
        raise live_auth.SalesforceError("Created scratch identity is the Dev Hub")
    display = live_auth._display(host, alias)
    username = display.get("username")
    if (display.get("id") != org_id or not isinstance(username, str)
            or not live_auth._USERNAME.fullmatch(username)):
        raise live_auth.SalesforceError("Created scratch identity is invalid")
    if created_payload is not None:
        created_result = created_payload.get("result") if isinstance(created_payload, dict) else None
        if (not isinstance(created_result, dict) or created_result.get("orgId") != org_id
                or created_result.get("username") != username):
            raise live_auth.SalesforceError("Create response does not match the host scratch identity")

    record, expiration = sf.active_scratch_record(hub, username, org_id, days)
    if signup_id is not None:
        record_id = record.get("Id")
        if (not isinstance(signup_id, str) or not live_auth.SIGNUP_ID.fullmatch(signup_id)
                or not isinstance(record_id, str) or record_id[:15] != signup_id[:15]):
            raise live_auth.SalesforceError("Created scratch record does not match the signup request")
    created = _timestamp(record.get("CreatedDate"))
    if (created is None or created < started - timedelta(minutes=5)
            or created > min(started + timedelta(minutes=16), datetime.now(timezone.utc) + timedelta(minutes=5))):
        raise live_auth.SalesforceError("Created scratch record does not match the host org")
    if live_auth._date(display.get("expirationDate")) != expiration:
        raise live_auth.SalesforceError("Created scratch expiration does not match the hub record")
    edition = live_auth.scratch_edition(host, alias, org_id, record)
    return {"org_id": org_id, "username": username, "expiration": expiration, "edition": edition}
