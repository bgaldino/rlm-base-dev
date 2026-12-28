"""Standalone BRE Decision Table inspection and lifecycle tools.

Authentication is delegated to the ``sf`` CLI. Definitions use Metadata or
Tooling API; CSV data uses Connect; source rows and recipe mappings use REST.
Mutators preview by default and require ``--confirm`` to write.

The commands are the scripts beside this package; they import it as ``from
decision_tables._x import ...``. It is independent of CumulusCI tasks. See
``references/toolkit-scripts.md`` of the skill for the commands and its
``SKILL.md`` for workflow guidance.
"""
