"""What the ODT scripts in this folder share: the org option, the parser, and the check before the first org call.

A script makes its parser with `OdtArgumentParser(description=__doc__)`, adds `--target-org` with `action=OneOrg`,
checks its local input, and calls `check_org(args.target_org)` before any other org call.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from sf_errors import parse_sf_json, sf_error_message  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


class OneOrg(argparse.Action):
    """Refuse an org option given twice, of which argparse would keep the last without a word, and a blank one."""

    def __call__(self, parser, namespace, value, option_string=None):
        name, mark = max(self.option_strings, key=len), f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error(f"{name} is given more than once; give it once")
        if not (value or "").strip():
            parser.error(f"{name} is blank, as an unset shell variable gives; name an org")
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
    print(f"ERROR: {' '.join(str(message).split())}", file=sys.stderr)
    sys.exit(2)


def check_org(target_org):
    """Exit 2 unless `sf` is on PATH and the org answers a query; then print `Org: <target>` on stderr.

    One row of Organization shows that the sign-in works, and the answer holds no token. None of it is printed.
    """
    if shutil.which("sf") is None:
        stop("the Salesforce CLI, sf, is not on PATH; install it first")
    try:
        result = subprocess.run(
            ["sf", "data", "query", "-q", "SELECT Id FROM Organization LIMIT 1", "--target-org", target_org, "--json"],
            capture_output=True, text=True,
        )
    except OSError as exc:
        stop(f"the Salesforce CLI, sf, did not start: {exc}")
    payload = parse_sf_json(result.stdout) or {}
    body = payload.get("result")
    if result.returncode != 0 or payload.get("status") != 0:
        stop(f"cannot read the org {target_org}: {sf_error_message(result)}")
    if not (isinstance(body, dict) and body.get("records")):
        stop(f"cannot read the org {target_org}: its answer holds no Organization row")
    print(f"Org: {target_org}", file=sys.stderr)
