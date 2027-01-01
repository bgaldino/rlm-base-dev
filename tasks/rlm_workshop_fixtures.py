"""CCI wrapper for the partner workshop lab fixtures.

``cci task run seed_workshop_lab_fixtures --org <cci-alias>`` runs

    python scripts/partner_workshop/seed_lab_fixtures.py --org <username>

from the repo root with CumulusCI's own interpreter. It creates the activated orders,
assets and Draft invoice that Labs 5 and 6 and the advanced exercise bank start from,
on Infinitech, and skips any fixture already in place. It writes records, so it is in
no flow: run it per org after Lab 4 (docs/guides/workshop/lab-fixtures.md).
"""

import subprocess
import sys

from tasks.soql_utils import option_flag

try:
    from cumulusci.core.exceptions import CommandException
    from cumulusci.core.tasks import BaseTask
except ImportError:  # importable for offline tests without CumulusCI
    BaseTask = object
    CommandException = Exception

SCRIPT = "scripts/partner_workshop/seed_lab_fixtures.py"


def fixtures_command(python: str, username: str, only=None, dry_run=False) -> list:
    """The command line the task runs."""
    cmd = [python, SCRIPT, "--org", username]
    # Passed on even when empty: the script refuses an --only that names nothing, where
    # dropping it here would turn a targeted run into a write of every fixture.
    if only is not None:
        cmd += ["--only", str(only)]
    # CumulusCI's own true/false words (on/off, yes/no, ...); anything else is refused here,
    # before the script runs, so a mistyped dry run never writes.
    if option_flag(dry_run, "dry_run"):
        cmd.append("--dry-run")
    return cmd


class SeedWorkshopLabFixtures(BaseTask):
    """Create the Lab 5 and Lab 6 fixtures on Infinitech; skip those already there."""

    # Shells out to a script that authenticates through `sf` with the org's username;
    # the flag makes CumulusCI accept --org.
    salesforce_task = True

    task_options = {
        "only": {
            "description": (
                "Comma-separated fixture keys to run (default, when the option is left out: all; "
                "a value naming no key is refused). Keys: lab5-license, "
                "lab5-bundle, lab6-renewal, lab6-cancel, lab6-ramp, lab6-evergreen, bank-mixed."
            ),
            "required": False,
        },
        "dry_run": {
            "description": "true to report each fixture's state and write nothing.",
            "required": False,
        },
    }

    def _run_task(self):
        cmd = fixtures_command(sys.executable, self.org_config.username,
                               self.options.get("only"), self.options.get("dry_run"))
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its arguments name the org.
        only = self.options.get("only")
        self.logger.info("Running %s for the target org (only: %s, dry run: %s)",
                         SCRIPT, "all fixtures" if only is None else only, "--dry-run" in cmd)
        returncode = subprocess.run(cmd, cwd=self.project_config.repo_root).returncode
        if returncode:
            raise CommandException(
                f"workshop fixtures failed (exit {returncode}); the FAILED and SKIPPED lines "
                "above say which fixture and why."
            )
