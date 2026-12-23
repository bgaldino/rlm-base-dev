"""check_flag_rules: stop a build whose feature flags contradict each other.

Reads project.custom and config/flag_rules.yml. No org call: cci task run check_flag_rules
"""
# Import before CumulusCI: its project_config empties the repo package's path (custom-task-authoring.md → Import Pattern).
from tasks.flag_rules import FlagRulesError, check, report

try:
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
    from cumulusci.core.tasks import BaseTask
except ImportError:  # pragma: no cover - exercised only in the offline test environment
    BaseTask = object
    CumulusCIException = Exception
    TaskOptionsError = Exception


class CheckFlagRules(BaseTask):
    salesforce_task = False
    task_options = {
        "allow": {
            "description": (
                "Comma-separated ids of error rules to build past. Replaces project.custom.flag_rules_allow, "
                "which is used when this is not given."
            ),
            "required": False,
        },
    }

    def _run_task(self):
        flags = dict(self.project_config.project__custom or {})
        try:
            result = check(flags, self.options.get("allow"))
        except FlagRulesError as exc:
            raise TaskOptionsError(str(exc)) from None
        text = report(result)
        if result.failed:
            raise CumulusCIException(text)
        for line in text.splitlines():
            self.logger.warning(line)
        if not text:
            self.logger.info("Flag check: no rule is broken.")
        self.return_values = {"warnings": [r["id"] for r in result.warnings], "allowed": [r["id"] for r in result.allowed]}
