# GENERATED COPY of scripts/session_url.py. Do not edit: change the source and run scripts/ai/sync_skill_copies.py.
"""Keep a Salesforce session URL out of logs, results and error text (stdlib only).

``sf org open --url-only`` prints a frontdoor URL (``secur/frontdoor.jsp?sid=...&otp=...``) that is
a live login. Every browser helper here fetches one, uses it for one navigation and must never
write it anywhere. This module holds the parts that need no browser library and no Robot
Framework, so all of them share one copy:

* ``robot/rlm-base/resources/SessionUrlGuard.py`` (Robot setup and E2E suites)
* ``scripts/setup_ui/`` (Playwright setup steps)
* ``skills/robot-testing/scripts/ui_check.py`` (one-off page checks)

Scripts import it as ``session_url`` (they put ``scripts/`` on the path).
"""
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit

try:
    from sf_errors import parse_sf_json, sf_error_detail
except ImportError:  # loaded by path, without scripts/ on sys.path
    import importlib.util

    _spec = importlib.util.spec_from_file_location("sf_errors", Path(__file__).with_name("sf_errors.py"))
    _module = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_module)
    parse_sf_json, sf_error_detail = _module.parse_sf_json, _module.sf_error_detail

# A frontdoor path, a sid=/otp=/cshc= parameter (query, cookie or bare, plain / URL-encoded / double
# encoded), or a raw session id. The session-id shape is `00D` + 12 or 15 more org-id characters,
# `!` (or its percent-encoded `%21` / `%2521`), then a 20+ character token of letters, digits, `.` and `_` (inferred from Salesforce session
# ids; the token alphabet and length are not measured here).
# Keep in step with SESSION_URL_PATTERN in scripts/ai/check_robot_session_urls.py, which has its own
# copy so that a mistake here cannot also blind the scan that checks the results.
SESSION_URL_PATTERN = re.compile(
    r"secur(?:/|%2F|%252F)frontdoor\.jsp"
    r"|(?:[?&;]|%3F|%26|%25(?:3F|26)|\\(?:u00|x)(?:3F|26))(?:sid|otp|cshc)(?:=|%3D|%253D)"
    r"|(?:(?<![0-9A-Za-z_])|(?<=\\[nrt]))(?:sid|otp|cshc)="
    r"|00D[0-9A-Za-z]{12,15}(?:!|%21|%2521)[0-9A-Za-z._]{20,}",
    re.IGNORECASE,
)
_SECRET_PARAMETERS = ("sid", "otp", "cshc")
_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
REDACTED = "<session-url-redacted>"
WITHHELD = "<message withheld: it may contain session material>"
_SF_TIMEOUT_SECONDS = 120


def _secret_values(url):
    """The sid/otp/cshc values (and encoded forms) carried by ``url``."""
    values = set()
    query = urlsplit(str(url)).query
    for name, value in parse_qsl(query, keep_blank_values=False):
        if name.lower() in _SECRET_PARAMETERS and value:
            values.add(value)
    # parse_qsl turns '+' into a space; keep the raw values too.
    for part in query.replace(";", "&").split("&"):
        name, _, value = part.partition("=")
        if name.lower() in _SECRET_PARAMETERS and value:
            values.add(value)
    for value in list(values):
        values.update({quote(value, safe=""), quote(value), unquote(value)})
    return {v for v in values if v}


def redact_session_urls(text, known_url=None):
    """Remove session material from ``text``; withhold the whole text if any remains."""
    text = str(text)
    secrets = set()
    if known_url:
        known_url = str(known_url)
        secrets |= _secret_values(known_url)
        text = text.replace(known_url, REDACTED).replace(quote(known_url, safe=""), REDACTED)
    text = _URL_RE.sub(
        lambda m: REDACTED if SESSION_URL_PATTERN.search(m.group(0)) else m.group(0), text
    )
    # A leaked URL may have lost its scheme or been cut; look for any value we know.
    for secret in secrets:
        text = text.replace(secret, REDACTED)
    if SESSION_URL_PATTERN.search(text) or any(s in text for s in secrets):
        return WITHHELD
    return text


def fetch_session_url(org, setup_path):
    """Return the one-time frontdoor URL that lands on ``setup_path``. Never log the result.

    Raises ``RuntimeError`` with a redacted message when the CLI is missing or fails.
    """
    sf = shutil.which("sf")
    if sf is None:
        raise RuntimeError("the Salesforce CLI ('sf') was not found on PATH; install it or fix PATH")
    try:
        result = subprocess.run(
            [sf, "org", "open", "-o", str(org), "--url-only", "-p", str(setup_path), "--json"],
            capture_output=True,
            text=True,
            timeout=_SF_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"sf org open timed out after {_SF_TIMEOUT_SECONDS}s") from None
    if result.returncode != 0:
        detail = redact_session_urls(sf_error_detail(result))
        raise RuntimeError(f"sf org open failed (exit {result.returncode}): {detail}")
    inner = (parse_sf_json(result.stdout) or {}).get("result")
    url = inner.get("url") if isinstance(inner, dict) else None
    if not url:
        raise RuntimeError("sf org open --json did not return result.url")
    return url
