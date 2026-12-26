"""scripts package marker.

This file exists so the build harness and TUI can use absolute imports of
the form `from scripts.build_harness.harness.config import ...`. The modules
directly in this folder are imported by plain name instead, with this folder
on `sys.path` (scripts/ai/check_helper_imports.py says why).
"""
