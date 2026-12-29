"""Compatibility entry point for existing isolated build CLI commands."""

if __name__ == "__main__":
    import runpy

    runpy.run_module("scripts.build_harness.isolated", run_name="__main__")
