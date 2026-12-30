"""Give the running user of a scratch org a new random password, and check that it took effect.

The value is made inside ``scripts/apex/setScratchOrgPassword.apex``, so this module never holds it.
Nothing logs, returns or keeps it: sign in with ``sf org open``. The build runs this before any step
that opens a browser, and ``scripts/scratch_password.py`` runs it once more when a browser step still
meets "Change Your Password".
"""

try:
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
    from cumulusci.tasks.apex.anon import AnonymousApexTask
except ImportError:
    CumulusCIException = Exception
    TaskOptionsError = Exception
    AnonymousApexTask = object

SCRIPT = "scripts/apex/setScratchOrgPassword.apex"


class SetScratchOrgPassword(AnonymousApexTask):
    """Run the script, then read the user's LastPasswordChangeDate, which has to have moved."""

    task_docs = """
    Sets a random password that nothing logs, returns or keeps. Refuses an org that is not a scratch org.
    """
    # None: an option could carry a password into the request or a log.
    task_options = {}

    def _init_options(self, kwargs):
        super()._init_options(kwargs)
        if self.options:
            raise TaskOptionsError(f"This task takes no options; it was given {', '.join(sorted(self.options))}")
        self.options = {"path": SCRIPT}

    def _update_credentials(self):
        # Here and not in _run_task: CumulusCI signs in to the org right after this.
        if not self.org_config.scratch:
            raise TaskOptionsError("This is not a scratch org, so its password was left alone")
        super()._update_credentials()

    def _run_task(self):
        before = self._last_change()
        super()._run_task()
        after = self._last_change()
        # Both are UTC in one format, so they compare as text. A user who never had a password has no date.
        if (after or "") <= (before or ""):
            raise CumulusCIException(
                "The password was not changed: User.LastPasswordChangeDate is still "
                f"{after or 'empty'} after the script ran"
            )
        self.logger.info("The scratch org user has a new random password, set %s. Nothing keeps it: "
                         "sign in with `sf org open`.", after)

    def _last_change(self):
        soql = f"SELECT LastPasswordChangeDate FROM User WHERE Id = '{self.org_config.user_id}'"
        return self.sf.query(soql)["records"][0]["LastPasswordChangeDate"]
