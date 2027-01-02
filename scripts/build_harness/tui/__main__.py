"""Module entrypoint for the CCI build manager TUI."""

from __future__ import annotations

import shlex
import sys
import traceback
from contextlib import suppress

def main() -> int:
    try:
        from scripts.build_harness.harness.execution import raise_on_stop_signals
        from scripts.build_harness.tui.app import BuildManagerApp
    except ModuleNotFoundError as exc:
        if exc.name in {"textual", "yaml"}:
            print(
                "Missing dependency for TUI startup. Install with "
                "`./tui-cci --upgrade` (or `.harness/tui-venv/bin/python -m pip install -r scripts/build_harness/tui/requirements.txt`).",
                file=sys.stderr,
            )
            return 2
        raise

    try:
        app = BuildManagerApp()
        try:
            app.run()
        finally:
            # However the app ended (Ctrl+Q, a kill, a crash): the build runs in a daemon thread, which
            # would end with this process and leave the running step on its own. The app's own signal
            # handlers are gone by now, so without these a second kill would cut the wait short.
            while True:
                try:
                    raise_on_stop_signals()
                    app.stop_run_and_wait()
                    break
                except KeyboardInterrupt:  # it came before the wait began to hold them
                    continue
            with suppress(OSError):  # the terminal may be gone
                if app.stop_warning:
                    print(app.stop_warning, file=sys.stderr, flush=True)
                if app.org_not_deleted:
                    alias, reason = app.org_not_deleted, app.not_deleted_reason
                    if not app.org_created_in_run:
                        reason = "this run did not create it."
                    print(f"Could not confirm that '{alias}' was deleted{f': {reason}' if reason else '.'}", file=sys.stderr)
                    sf_alias = shlex.quote(app.created_sf_alias)
                    if app.delete_check_matched:
                        print(
                            f"If the scratch org still exists, delete it with: cci org scratch_delete {shlex.quote(alias)}\n"
                            "If CumulusCI has no record of it: "
                            f"sf org delete scratch --target-org {sf_alias}",
                            file=sys.stderr,
                        )
                    elif app.created_org_id:  # the name may be another org's by now
                        print(
                            f"The scratch org may still exist. Its Organization.Id is {app.created_org_id}. Before you "
                            f"delete anything, check that the alias still names that id: sf org display --target-org {sf_alias}",
                            file=sys.stderr,
                        )
                    elif app.org_created_in_run:
                        print(
                            "The scratch org may still exist. No Organization.Id was recorded, so nothing tells "
                            "whether the alias still names it.",
                            file=sys.stderr,
                        )
                elif app.org_kept and app.org_created_in_run:
                    no_id = "" if app.created_org_id else " No Organization.Id was recorded for it."
                    print(f"Kept scratch org '{app.org_kept}', as you chose.{no_id}", file=sys.stderr)
                sys.stderr.flush()
        return app.return_code or 0  # Textual has shown the error of a crash, and not raised it
    except Exception:  # pragma: no cover - defensive startup diagnostics
        traceback.print_exc(file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
