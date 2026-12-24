"""Check a build's feature flags against config/flag_rules.yml.

No CumulusCI import: the build harness and its terminal UI read this module as well as the
check_flag_rules task (tasks/rlm_check_flag_rules.py).
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

import yaml

RULES_FILE = Path(__file__).resolve().parent.parent / "config" / "flag_rules.yml"
ALLOW_KEY = "flag_rules_allow"
RULE_KEYS = {"id", "severity", "when", "needs", "fails_at", "basis", "message"}
SEVERITIES = ("error", "warning")
BASES = ("measured", "derived", "decided")


class FlagRulesError(ValueError):
    """The rules file, or the value of the list of allowed rules, cannot be read."""


@dataclass
class Result:
    errors: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[Dict[str, Any]] = field(default_factory=list)
    allowed: List[Dict[str, Any]] = field(default_factory=list)
    #: What is wrong with the list of allowed rules, one message each.
    allow_errors: List[str] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return bool(self.errors or self.allow_errors)


def load_rules(path: Path = RULES_FILE) -> List[Dict[str, Any]]:
    """The rules, or FlagRulesError naming what is wrong with the file."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise FlagRulesError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("rules"), list):
        raise FlagRulesError(f"{path}: expected `version: 1` and a list of `rules`")
    seen = set()
    for number, rule in enumerate(data["rules"], 1):
        if not isinstance(rule, dict) or set(rule) != RULE_KEYS:
            raise FlagRulesError(f"{path}: rule {number} must have exactly the keys {', '.join(sorted(RULE_KEYS))}")
        name = rule["id"]
        for key in ("id", "fails_at", "message"):
            if not isinstance(rule[key], str) or not rule[key].strip():
                raise FlagRulesError(f"{path}: rule {number}: `{key}` must be text")
        if name in seen:
            raise FlagRulesError(f"{path}: two rules have the id {name}")
        seen.add(name)
        if rule["severity"] not in SEVERITIES or rule["basis"] not in BASES:
            raise FlagRulesError(f"{path}: {name}: `severity` is one of {SEVERITIES} and `basis` one of {BASES}")
        for key in ("when", "needs"):
            flags = rule[key]
            if not isinstance(flags, dict) or not flags or not all(isinstance(v, bool) for v in flags.values()):
                raise FlagRulesError(f"{path}: {name}: `{key}` must give one or more flags as true or false")
    return data["rules"]


def parse_allow(value: Any) -> List[str]:
    """Rule ids from a comma-separated text, or from a list of them."""
    if value is None:
        return []
    items = value.split(",") if isinstance(value, str) else value
    if not isinstance(items, (list, tuple)) or not all(isinstance(item, str) for item in items):
        raise FlagRulesError(f"{ALLOW_KEY} must be a comma-separated list of rule ids, got {value!r}")
    return [item.strip() for item in items if item.strip()]


def _holds(flags: Mapping[str, Any], wanted: Mapping[str, bool]) -> bool:
    # By truth value, as a step's `when:` reads a flag. A flag that is not set is off.
    return all(bool(flags.get(name)) is value for name, value in wanted.items())


def check(flags: Mapping[str, Any], allow: Any = None, rules: Optional[List[Dict[str, Any]]] = None) -> Result:
    """Sort the rules these flags break. `allow` defaults to the flags' own flag_rules_allow."""
    rules = load_rules() if rules is None else rules
    result = Result()
    try:
        names = parse_allow(flags.get(ALLOW_KEY) if allow is None else allow)
    except FlagRulesError as exc:  # reported as a broken rule is, so a run of several scenarios goes on
        names = []
        result.allow_errors.append(f"{exc}.")
    # Only an error can be allowed: naming a warning would do nothing, so it counts as a mistake.
    known = {rule["id"] for rule in rules if rule["severity"] == "error"}
    result.allow_errors += [
        f"{ALLOW_KEY} names {name}, which is not the id of an error rule in config/flag_rules.yml."
        for name in dict.fromkeys(names) if name not in known
    ]
    for rule in rules:
        if not _holds(flags, rule["when"]) or _holds(flags, rule["needs"]):
            continue
        if rule["severity"] == "warning":
            result.warnings.append(rule)
        elif rule["id"] in names:
            result.allowed.append(rule)
        else:
            result.errors.append(rule)
    return result


def report(result: Result) -> str:
    """What a person sees. Empty when there is nothing to say."""
    lines = [f"ERROR   {message}" for message in result.allow_errors]
    for label, rules in (("ERROR  ", result.errors), ("ALLOWED", result.allowed), ("WARNING", result.warnings)):
        lines += [f"{label} {rule['id']}: {' '.join(rule['message'].split())} ({rule['fails_at']})" for rule in rules]
    if not lines:
        return ""
    counts = [(len(result.errors) + len(result.allow_errors), "error"), (len(result.allowed), "allowed"),
              (len(result.warnings), "warning")]
    summary = ", ".join(f"{n} {word}{'s' if n > 1 and word != 'allowed' else ''}" for n, word in counts if n)
    if result.errors:
        ids = ",".join(rule["id"] for rule in result.allowed + result.errors)
        lines.append(f'To build this anyway, set in project.custom: {ALLOW_KEY}: "{ids}"')
    return "\n".join([f"Flag check: {summary}"] + lines)
