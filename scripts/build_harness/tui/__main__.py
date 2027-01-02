"""Module entrypoint for the CCI build manager TUI."""

from __future__ import annotations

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
                    reason = f": {app.not_deleted_reason}" if app.not_deleted_reason else "."
                    print(
                        f"Could not confirm that '{app.org_not_deleted}' was deleted{reason}\n"
                        f"If the scratch org still exists, delete it with: cci org scratch_delete {app.org_not_deleted}\n"
                        "If CumulusCI has no record of it: "
                        f"sf org delete scratch --target-org rlm-base__{app.org_not_deleted}",
                        file=sys.stderr,
                        flush=True,
                    )
        return app.return_code or 0  # Textual has shown the error of a crash, and not raised it
    except Exception:  # pragma: no cover - defensive startup diagnostics
        traceback.print_exc(file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
