"""
CumulusCI task to repair scratch-org identity in the local Salesforce CLI auth file.

Works around an SF CLI v2.x bug where Enterprise-Edition ("ent"/workspace)
scratch orgs created via the DevHub API are written to the local auth file
(``~/.sfdx/<username>.json``) with ``isScratch: false`` even though they are real
scratch orgs (valid ``devHubUsername``, present in ``sf org list`` scratchOrgs).
The SF CLI then rejects scratch-only commands against them with
NonScratchOrgError, e.g.:

* ``sf org create user``        (this repo: the create_personas_sales_rep_user task)
* ``sf org generate password``  (a developer running it manually)

This task reads the org's auth file(s), and when ``isScratch`` is false/missing
*but* a ``devHubUsername`` is present (i.e. it really is a scratch org), flips
``isScratch`` to true and writes the file back atomically (preserving 0600
permissions). It is idempotent (a no-op when the flag is already correct) and
non-fatal by default (warns and continues), so it is safe to run as the first
step of a build flow or standalone.

Usage:
    In cumulusci.yml (as step 1 of prepare_core, gated on scratch):
        fix_scratch_org_identity:
            class_path: tasks.rlm_fix_scratch_identity.FixScratchOrgIdentity

    Command line (one-off repair before `sf org create user` etc.):
        cci task run fix_scratch_org_identity --org ent-r1
"""
import glob
import json
import os
import tempfile
from pathlib import Path

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag

try:
    from cumulusci.core.tasks import BaseTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseTask = object

    class TaskOptionsError(Exception):
        """Dedicated fallback when CumulusCI is unavailable (e.g. stdlib-only
        test runs). A distinct type — not bare ``Exception`` — so callers and
        tests that ``except TaskOptionsError`` catch only intended failures."""


class FixScratchOrgIdentity(BaseTask):
    """Ensure a CCI-created scratch org is marked ``isScratch: true`` locally.

    Safe and idempotent: sets ``isScratch`` to true when it is false *or
    missing*, only when the auth file has a ``devHubUsername`` and is not itself
    a DevHub or sandbox. Never sets a true flag back to false. Non-fatal by
    default.
    """

    # Flag only, not BaseSalesforceTask: cci offers --org, but this best-effort
    # repair does not inherit an OAuth refresh that could fail before it runs.
    salesforce_task = True

    task_options = {
        "raise_on_failure": {
            "description": (
                "Raise if no auth file is found or a file cannot be read/written. "
                "Defaults to False (warn and continue) so a healthy build is never "
                "broken by this best-effort repair; also when blank. A list or an "
                "unparseable value is refused (`-o raise_on_failure False` is False)."
            ),
            "required": False,
            "type": bool,
        },
    }

    def _init_options(self, kwargs):
        super()._init_options(kwargs)
        # Read unconditionally, first: a bad value is refused at init, with or without an org,
        # before anything looks for an auth file.
        self._raise = self._raise_on_failure()
        # With the flag set and no org, BaseTask.__call__ raises before _run_task
        # reaches its warn-and-continue branch. Drop it for this instance so the
        # task stays non-fatal by default.
        if not self.org_config and not self._raise:
            self.salesforce_task = False

    def _raise_on_failure(self) -> bool:
        """raise_on_failure as a bool: the string "False" from `-o` is False, not a truthy string."""
        return option_flag(self.options.get("raise_on_failure"), "raise_on_failure", TaskOptionsError)

    def _run_task(self):
        if not getattr(self, "org_config", None):
            self._fail_or_warn("No org config available; nothing to repair.")
            return

        # CCI's own scratch flag is independent of the CLI's isScratch flag.
        # If CCI doesn't consider this a scratch org, do nothing (the flow gate
        # should already prevent this, but guard defensively).
        if not getattr(self.org_config, "scratch", False):
            self.logger.info(
                "Org is not a CCI scratch org (org_config.scratch is false); "
                "skipping scratch-identity repair."
            )
            return

        username = getattr(self.org_config, "username", None)
        if not username:
            self._fail_or_warn("Org config has no username; cannot locate auth file.")
            return

        auth_files = self._find_auth_files(username)
        if not auth_files:
            self._fail_or_warn(
                "No local SF CLI auth file found for the target org "
                "(looked in ~/.sfdx and ~/.sf)."
            )
            return

        patched, errors = 0, 0
        for path in auth_files:
            try:
                if self._repair_file(path):
                    patched += 1
            except Exception as exc:  # noqa: BLE001 - report per-file, keep going
                errors += 1
                # _fail_or_warn raises when raise_on_failure is set; otherwise
                # warns so an unreadable auth file is never swallowed silently.
                # Pass cause=exc so the raised error chains the original
                # traceback (JSONDecodeError, etc.) for easier debugging.
                # No org identifier: the file is named after the username, and the log is kept. An OS
                # error quotes its filename, so only its class and strerror are logged.
                reason = exc.__cause__ or exc
                said = reason.strerror if isinstance(reason, OSError) else exc
                detail = f"{type(reason).__name__}: {said}"
                self._fail_or_warn(
                    f"Could not process auth file {self._shown(path)}: {detail}", cause=exc
                )

        if errors:
            # Errors were already warned per-file above; make the summary reflect
            # them too, even when some files were patched, so a partial repair is
            # never mistaken for a full one.
            if patched:
                self.logger.warning(
                    f"Scratch-org identity PARTIALLY repaired for the target org: "
                    f"set isScratch=true in {patched} file(s), but {errors} "
                    f"file(s) could not be processed (see warnings above)."
                )
            else:
                self.logger.warning(
                    f"Scratch-org identity NOT verified for the target org: "
                    f"{errors} auth file(s) could not be processed (see warnings above)."
                )
        elif patched:
            self.logger.info(
                f"Scratch-org identity repaired: set isScratch=true in "
                f"{patched} auth file(s) for the target org."
            )
        else:
            self.logger.info("Scratch-org identity already correct for the target org; no changes made.")

    @staticmethod
    def _shown(path):
        """``path`` for the log: an auth file is named after the org's username."""
        return f"{Path(path).parent}/<username>.json"

    # ------------------------------------------------------------------
    # Auth-file discovery
    # ------------------------------------------------------------------

    def _find_auth_files(self, username):
        """Return existing auth files for ``username`` in ~/.sfdx and ~/.sf.

        The legacy ``~/.sfdx/<username>.json`` is the primary location the SF
        CLI's StateAggregator reads. ``~/.sf`` is scanned defensively in case a
        newer CLI version stores a per-org auth file there too.
        """
        home = Path.home()
        candidates = [home / ".sfdx" / f"{username}.json"]
        sf_dir = home / ".sf"
        if sf_dir.is_dir():
            # Escape the directory prefix and the filename so any glob
            # metacharacters in the path or username (e.g. "[") are matched
            # literally; only the "**" segment stays a recursive wildcard.
            pattern = os.path.join(
                glob.escape(str(sf_dir)), "**", glob.escape(f"{username}.json")
            )
            candidates += [
                Path(p) for p in glob.glob(pattern, recursive=True)
            ]
        # De-dupe while preserving order; keep only files that exist.
        seen, found = set(), []
        for path in candidates:
            rp = str(path)
            if rp in seen:
                continue
            seen.add(rp)
            if path.is_file():
                found.append(path)
        return found

    # ------------------------------------------------------------------
    # Per-file repair
    # ------------------------------------------------------------------

    def _repair_file(self, path):
        """Patch a single auth file. Returns True if it was changed.

        Raises on an unreadable / non-JSON / non-object auth file so the caller
        can surface it (warn, or raise when raise_on_failure is set) instead of
        silently reporting "already correct" when the repair never actually ran.
        """
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise RuntimeError(f"cannot read auth file: {exc}") from exc
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"auth file is not valid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise RuntimeError("auth file is not a JSON object")

        if data.get("isScratch") is True:
            self.logger.debug(f"{self._shown(path)}: isScratch already true.")
            return False

        # Only flip when this really looks like a scratch org. A scratch org has
        # a DevHub and is neither a DevHub nor a sandbox itself.
        if not data.get("devHubUsername"):
            self.logger.warning(
                f"{self._shown(path)}: isScratch is not true but no devHubUsername is present; "
                "leaving it unchanged (does not look like a scratch org)."
            )
            return False
        if data.get("isDevHub") or data.get("isSandbox"):
            self.logger.warning(
                f"{self._shown(path)}: looks like a DevHub/sandbox, not a scratch org; "
                "leaving isScratch unchanged."
            )
            return False

        previous = data.get("isScratch")
        data["isScratch"] = True
        self._atomic_write(path, data)
        self.logger.info(
            f"{self._shown(path)}: isScratch {previous!r} -> True."
        )
        return True

    @staticmethod
    def _atomic_write(path, data):
        """Write JSON to ``path`` atomically with 0600 (owner-only) permissions.

        Auth files hold credentials, so the result is forced to exactly 0600
        (owner read/write — no group/other access and no execute bit)
        regardless of the file's prior (possibly lax, e.g. 0644 or 0700) mode.
        """
        # Force exactly 0600; never carry over the prior mode for a creds file.
        mode = 0o600
        directory = os.path.dirname(str(path)) or "."
        fd, tmp = tempfile.mkstemp(prefix=".rlm_auth_", dir=directory)
        fd_open = True  # we still own fd until os.fdopen takes it over
        try:
            # Restrict perms BEFORE writing any secrets — never leave a window
            # where the file is readable while credentials are on disk. os.fchmod
            # is POSIX-only; fall back to os.chmod(path) on platforms without it
            # (e.g. Windows). mkstemp already creates the file 0600 on POSIX; this
            # enforces it explicitly on both paths.
            if hasattr(os, "fchmod"):
                os.fchmod(fd, mode)
            else:
                os.chmod(tmp, mode)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fd_open = False  # fdopen now owns fd and closes it on exit
                json.dump(data, fh, indent=2)
                fh.write("\n")
            os.replace(tmp, str(path))
        except BaseException:
            # On any failure: close fd if fdopen never took ownership (e.g.
            # os.fchmod raised) so we don't leak it, then remove the temp file.
            if fd_open:
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ------------------------------------------------------------------
    # Error handling
    # ------------------------------------------------------------------

    def _fail_or_warn(self, message, cause=None):
        if self._raise:
            # Chain the originating exception (when there is one) so the
            # traceback/cause is preserved, per the repo's `raise ... from exc`
            # convention. cause=None at non-exception call sites is harmless.
            raise TaskOptionsError(message) from cause
        self.logger.warning(message)
