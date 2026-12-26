"""CumulusCI wrapper for skills/cci-orchestration/scripts/empty_recycle_bin.py.

Previews what the org's Recycle Bin holds; with execute=true, permanently purges it.
All logic lives in the script, which also runs ad hoc and previews by default too; this
class only hands it the org's session.

    cci task run empty_recycle_bin --org beta                    # preview
    cci task run empty_recycle_bin --org beta -o execute true    # purge
"""
import sys
from pathlib import Path

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag

try:
    from cumulusci.core.tasks import BaseTask
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:
    BaseTask = object
    CommandException = Exception
    TaskOptionsError = ValueError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "cci-orchestration" / "scripts"))
import empty_recycle_bin as erb  # noqa: E402


class EmptyRecycleBin(BaseTask):
    """Preview the Recycle Bin; purge its deleted records only when execute=true."""

    salesforce_task = True

    task_options = {
        "objects": {"description": "sObjects to preview or purge, a list or comma-separated. Left out, or null (`objects:` with nothing after it in YAML): every object with a Recycle Bin. A blank text, an empty list or an empty name is refused. With a name that the org does not list, nothing is purged: a warning, or a failure with fatal", "required": False},
        "exclude": {"description": "sObjects whose own deleted records to keep, a list or comma-separated. Left out, or null (`exclude:` with nothing after it in YAML): none. A blank text, an empty list or an empty name is refused. With a name that the org does not list, nothing is purged: a warning, or a failure with fatal. A record deleted together with a purged parent is lost", "required": False},
        "execute": {"description": "true permanently purges. Default false (also when blank): a dry run that only counts the deleted records per object. A list or an unparseable value is refused", "required": False},
        "fatal": {"description": "Fail the task if the preview or purge fails, or if some records could not be purged or counted. Default false (also when blank): log a warning so a finished flow is never broken", "required": False},
    }

    def _run_task(self):
        # Read outside the try: a refused option must fail the task, not become a non-fatal warning,
        # and must stop it before any request. For the names only an absent option or None is the default:
        # a blank one would purge more than was asked for, so the script's own reader refuses it here too.
        # A blank boolean is false, which purges nothing.
        # Only the org can tell that it has no such object: erb.run refuses that name inside the try, before
        # anything is counted, and it follows `fatal` like every other failure that needs the org.
        objects = erb.object_names(self.options.get("objects"), "objects", TaskOptionsError)
        exclude = erb.object_names(self.options.get("exclude"), "exclude", TaskOptionsError)
        execute = option_flag(self.options.get("execute"), "execute", TaskOptionsError)
        fatal = option_flag(self.options.get("fatal"), "fatal", TaskOptionsError)
        if not execute:
            self.logger.info("Preview only: nothing will be purged.")
        action = "purge" if execute else "preview"
        try:
            org = erb.Org(self.org_config.instance_url, self.org_config.access_token)
            rc = erb.run(org, objects, exclude, execute, self.logger.info)
        except Exception as exc:  # non-fatal unless fatal=true
            if fatal:
                raise CommandException(f"Recycle Bin {action} failed: {exc}") from exc
            self.logger.warning(f"Recycle Bin {action} failed (non-fatal): {exc}")
            return
        if not execute:
            # The script's last line names its own flag (--execute); say what the task takes. An incomplete
            # list (rc) is no ground for a purge.
            self.logger.info("Preview only: nothing was purged."
                             + ("" if rc else " To purge with this task, pass -o execute true."))
        if rc and fatal:
            raise CommandException("Some Recycle Bin records could not be purged or counted.")
        if rc:
            self.logger.warning("Some Recycle Bin records could not be purged or counted (non-fatal).")
