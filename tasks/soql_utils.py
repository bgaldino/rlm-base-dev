"""Small helpers shared by the management tasks that build SOQL strings."""
import re
from typing import List, Optional
from urllib.parse import urlsplit


def soql_quote(value) -> str:
    """Return `value` as a single-quoted SOQL string literal, escaped."""
    text = str(value).replace("\\", "\\\\").replace("'", "\\'")
    text = text.replace("\n", "\\n").replace("\r", "\\r")
    return f"'{text}'"


MALFORMED_ADDRESS = "<malformed address>"


def _host_and_path(url):
    """(host, path) of a full address; (None, None) when it has no host to read (malformed, no scheme, not text)."""
    if not isinstance(url, str):
        return None, None
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:  # an unmatched bracket in the address
        return None, None
    return (host, parts.path) if host else (None, None)


def url_path(url) -> str:
    """An address for the log: its path, without the host (the host names the org, and the log is kept)."""
    path = _host_and_path(url)[1]
    return MALFORMED_ADDRESS if path is None else path


def check_address(method, url, exc) -> None:
    """Raise `exc` for an address with no host to read. Call it before building a request: `requests` may raise
    a plain ValueError for such an address, which a handler cannot tell from a programming error."""
    if _host_and_path(url)[0] is None:
        raise exc(f"{method.upper()} {MALFORMED_ADDRESS} failed: the address cannot be read")


def _org_value(org_config, name) -> str:
    """One value of the org as text; "" when there is none or it cannot be read."""
    try:
        return str(getattr(org_config, name, None) or "")
    except Exception:  # a property that fails must not take the place of the failure being reported
        return ""


def without_org(text, org_config, url=None) -> str:
    """What the org answered, for a log line or a raised message: the values that name this org replaced
    (the log is kept). Clean before cutting a text short, or a part of a value survives the cut.

    The values are the username, the org id (18 and 15 characters) and the host of the org's instance
    address and of `url`, the address the task used. Each is replaced wherever it occurs, in any case and
    next to any character. Nothing is guessed, so these stay: another host, or a spelling of this one that
    neither the org config nor `url` holds; an encoded spelling, such as a percent-encoded username in a query
    string; and, when the org config holds only the 15-character id, the last three characters of the
    18-character one. A host without a dot is left alone, because it can be a part of an ordinary word.
    """
    org_id = _org_value(org_config, "org_id")
    known = {_org_value(org_config, "username"): "<username>", org_id: "<org_id>", org_id[:15]: "<org_id>"}
    for address in (url, _org_value(org_config, "instance_url")):
        host = _host_and_path(address)[0] or ""
        if "." in host:
            known[host] = "<instance>"
    text = str(text)
    for value in sorted(filter(None, known), key=len, reverse=True):  # the longest first: one may hold another
        text = re.sub(re.escape(value), known[value], text, flags=re.IGNORECASE)
    return text


def network_reason(error, url, org_config) -> str:
    """A failed connection for the log: the error's class and its text through `without_org`.

    When the address has no host to read, none of the text is kept: the error may quote a part of that
    address, and there is nothing to find the host by. Error handlers call this, so it never raises.
    """
    reason = without_org(error, org_config, url) if _host_and_path(url)[0] else MALFORMED_ADDRESS
    return f"{type(error).__name__}: {reason}"


def option_text(value, option: str = "option", exc=ValueError) -> Optional[str]:
    """An option as stripped text; None, blank or whitespace means not set (0 and False are values).

    A list, tuple, set or dict is refused: stringifying it would build a filter that matches nothing.
    """
    if isinstance(value, (list, tuple, set, dict)):
        raise exc(f"{option} must be a single value, got {value!r}")
    text = "" if value is None else str(value).strip()
    return text or None


def soql_like_prefix(prefix) -> str:
    """A LIKE literal matching values that start with `prefix`: its `\\`, `_` and `%` match themselves.

    Measured live: SOQL reads `\\_` and `\\%` in a string literal as the LIKE escapes (`\\\\_` does not match
    an underscore), and a backslash takes the ordinary literal escape `\\\\` (LIKE does not unescape it again).
    """
    out = []
    for char in str(prefix):
        out.append("\\" + char if char in "_%" else soql_quote(char)[1:-1])
    return "'" + "".join(out) + "%'"


# CumulusCI's process_bool_arg vocabulary (cumulusci/core/utils.py), compared case-insensitively.
# tests/cci_tasks/test_soql_option_hardening.py checks it against the installed CumulusCI.
TRUE_WORDS = ("yes", "y", "true", "on", "1")
FALSE_WORDS = ("no", "n", "false", "off", "0")


def option_flag(value, option: str, exc=ValueError, default: bool = False) -> bool:
    """A boolean option, read the way CumulusCI's process_bool_arg reads it, plus blank handling.

    None, blank or whitespace is `default`. A bool or any int is its truth value (0 False, 2 and -1
    True), as process_bool_arg does. Text is stripped, then matched against its vocabulary
    (true/false, yes/no, y/n, on/off, 1/0, any case). Anything else ("maybe", "2") is refused naming
    the option, and so is a list, tuple, set or dict (`option_text`).
    """
    if isinstance(value, int):  # bool is an int
        return bool(value)
    text = option_text(value, option, exc)
    if text is None:
        return default
    if text.lower() in TRUE_WORDS:
        return True
    if text.lower() in FALSE_WORDS:
        return False
    raise exc(f"{option} must be true or false, got {text!r}")


def requested_names(value, option: str, exc=ValueError) -> List[str]:
    """`split_names`, except None, blank, whitespace-only or an empty list means no names were asked for."""
    if value is None or value == [] or value == () or (isinstance(value, str) and not value.strip()):
        return []
    return split_names(value, option, exc)


def split_names(value, option: str, exc=ValueError) -> List[str]:
    """Normalize a comma-separated string or a list into a de-duplicated list.

    Raises `exc` when the option is neither, when a list item is not a string (a YAML `- ~` or
    `- [A, B]` would otherwise become the name "None" or "['A', 'B']"), or when it yields no names.
    """
    if isinstance(value, str):
        raw = value.split(",")
    elif isinstance(value, (list, tuple)):
        raw = []
        for item in value:
            if not isinstance(item, str):
                raise exc(f"{option} items must be names (strings), got {item!r}")
            raw.extend(item.split(","))
    else:
        raise exc(f"{option} must be a comma-separated string, or a list or tuple of strings")
    names = list(dict.fromkeys(n.strip() for n in raw if n and n.strip()))
    if not names:
        raise exc(f"{option} contains no names")
    return names


def require_identifier(value, option: str, exc=ValueError) -> str:
    """Accept only a plain SOQL field path (letters, digits, underscore, dot)."""
    text = str(value).strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)*", text):
        raise exc(f"{option} must be a field name, got {value!r}")
    return text


def positive_int(value, option: str, exc=ValueError) -> int:
    """Parse a LIMIT value; reject anything but a positive integer."""
    try:
        number = int(str(value).strip())
    except ValueError:
        number = 0
    if number <= 0:
        raise exc(f"{option} must be a positive integer, got {value!r}")
    return number


def project_api_version(
    project_config, error_cls=ValueError, default: Optional[str] = None, option=None
) -> str:
    """The API version as bare text, e.g. `68.0`: the task's `api_version` option when set, else the
    project's (`project.package.api_version`). A leading `v` is dropped from either.

    Not `org_config.api_version`: OrgConfig has no such attribute (BaseConfig.__getattr__ warns on every
    read and raises AssertionError under CumulusCI STRICT_GETATTR, which `getattr(..., None)` does not catch).
    When neither is set, return `default` if given, else raise `error_cls`.
    """
    for version in (option, getattr(project_config, "project__package__api_version", None)):
        text = str(version).strip().lstrip("v") if version else ""
        if text:
            return text
    if default is not None:
        return default
    raise error_cls("No API version: set project.package.api_version in cumulusci.yml")
