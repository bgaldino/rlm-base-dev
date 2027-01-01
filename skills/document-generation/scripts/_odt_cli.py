"""What the ODT scripts in this folder share: the org option, the parser, the check before the first org call, the
query, and what a failure line shows of a refusal.

A script makes its parser with `OdtArgumentParser(description=__doc__)`, adds `--target-org` with `action=OneOrg`,
checks its local input, and calls `check_org(args.target_org)` before any other org call. `run_query` runs its SOQL.
`filter_text` gives a `FilterValue` as text, and `refusal_detail` the codes and fields of a request that the org
refused.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import unicodedata

# Of an error's texts, only one that has one of these forms in full is printed.
REFUSAL_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,59}")
PLAIN_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}")
LIKE_AN_ID = re.compile(r"(?=.*[0-9])(?:[A-Za-z0-9]{15}|[A-Za-z0-9]{18})")


class OneOrg(argparse.Action):
    """Refuse an org option given twice, of which argparse would keep the last without a word, a blank one, and one
    with a control character in it, such as a line break. That value is not printed. Each error is one line."""

    def __call__(self, parser, namespace, value, option_string=None):
        name, mark = max(self.option_strings, key=len), f"_{self.dest}_given"

        def refuse(why):  # argparse's own form, without the usage text that parser.error() prints first
            parser.exit(2, f"{parser.prog}: error: {name} {why}\n")

        if hasattr(namespace, mark):
            refuse("is given more than once; give it once")
        if not (value or "").strip():
            refuse("is blank, as an unset shell variable gives; name an org")
        if any(unicodedata.category(char) in ("Cc", "Zl", "Zp") for char in value):
            refuse("holds a control character, such as a line break or a tab; give the org's alias or username")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


class OdtArgumentParser(argparse.ArgumentParser):
    """`--help` prints the whole description, an option counts only when it is spelled out, and the error for the
    old `--org` is one line that names the new option."""

    def __init__(self, **options):
        super().__init__(formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False, **options)
        self._given = []

    def parse_known_args(self, args=None, namespace=None):
        self._given = list(sys.argv[1:] if args is None else args)
        return super().parse_known_args(args, namespace)

    def error(self, message):
        if any(word == "--org" or word.startswith("--org=") for word in self._given):
            stop("--org is now --target-org; give the org with --target-org")
        super().error(message)


def stop(message):
    """Exit 2 with one line on stderr: bad input, a missing tool, or an org that cannot be read."""
    print(f"ERROR: {' '.join(str(message).splitlines())}", file=sys.stderr)
    sys.exit(2)


def check_org(target_org):
    """Exit 2 unless `sf` is on PATH and the org answers a query; then print `Org: <target>` on stderr.

    One row of Organization shows that the sign-in works. The answer is discarded: only the exit code counts.
    """
    if shutil.which("sf") is None:
        stop("the Salesforce CLI, sf, is not on PATH; install it first")
    try:
        readable = subprocess.run(
            ["sf", "data", "query", "-q", "SELECT Id FROM Organization LIMIT 1", "--target-org", target_org, "--json"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        readable = False
    if not readable:
        stop(f"the org cannot be read with the Salesforce CLI; check the name and the sign-in: {target_org}")
    print(f"Org: {target_org}", file=sys.stderr)


def is_plain_name(text):
    """Whether an error's or a field's name may be printed: a short identifier that could not be a record's id."""
    return isinstance(text, str) and bool(PLAIN_NAME.fullmatch(text)) and not LIKE_AN_ID.fullmatch(text)


def run_query(soql, target_org, keys=()):
    """The records that `sf data query` gives, or None after one fixed line on stderr.

    An answer counts only when the CLI exited with 0 and the answer says that these are all the rows. Its `status` and
    `totalSize` must be integers: to Python, JSON's `false` equals 0 and its `true` equals 1.
    Each row must be an object that holds `keys`, which are the fields that the caller needs.
    The CLI's own message can name the org, so it is never printed. The error's `name` is, when it is a plain name.
    """
    try:
        done = subprocess.run(["sf", "data", "query", "-q", soql, "--target-org", target_org, "--json"],
                              capture_output=True, text=True)
        answer, exit_code = json.loads(done.stdout), done.returncode
    except (OSError, ValueError):
        answer, exit_code = None, None
    answer = answer if isinstance(answer, dict) else {}
    result = answer.get("result")
    result = result if isinstance(result, dict) else {}
    records, status, total = result.get("records"), answer.get("status"), result.get("totalSize")
    if (exit_code == 0 and type(status) is int and status == 0
            and isinstance(records, list)
            and all(isinstance(row, dict) and all(key in row for key in keys) for row in records)
            and result.get("done") is True and type(total) is int and total == len(records)):
        return records
    name = answer.get("name")
    code = f" ({name})" if is_plain_name(name) else ""
    print(f"ERROR: a query to the org failed, or its answer could not be read{code}", file=sys.stderr)
    return None


def filter_text(value):
    """A `FilterValue` as text. The org can answer with a number, a list or an object there, none of which takes a
    string's methods, and of which a list or an object cannot be part of a lookup key."""
    return str(value)


def refusal_detail(answer):
    """What a failure line may add about a refused request, such as ` (INVALID_FIELD, fields: Foo__c)`, or "".

    `answer` is the parsed answer. A refusal is a list of objects with an `errorCode` and `fields`. Only those two are
    shown, and only a code in capitals and a plain field name that is not like a record's id: the `message` can quote
    the record or name the org. At most the first three refusals and the first five fields of each.
    """
    shown = []
    for refusal in answer[:3] if isinstance(answer, list) else []:
        if not isinstance(refusal, dict):
            continue
        code, fields = refusal.get("errorCode"), refusal.get("fields")
        fields = fields[:5] if isinstance(fields, list) else []
        names = [field for field in fields if is_plain_name(field)]
        parts = [code] if isinstance(code, str) and REFUSAL_CODE.fullmatch(code) else []
        if names:
            parts.append(f"fields: {', '.join(names)}")
        if parts:
            shown.append(", ".join(parts))
    return f" ({'; '.join(shown)})" if shown else ""
