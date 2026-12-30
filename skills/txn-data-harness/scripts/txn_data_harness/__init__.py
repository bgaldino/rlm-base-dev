"""Transaction Data Harness.

Standalone, config-driven tool that mints realistic Revenue Cloud demo data by
driving the real transaction lifecycle against a target org:

    (Opportunity) -> Quote (Place Sales Transaction) -> Order
        -> Activate -> Generate Invoice -> Post Invoice

Not part of ``prepare_rlm_org`` -- a one-off, re-runnable, additive tool. See
``references/contracts.md`` for the live-verified endpoint/body/response
contracts that ``lifecycle.py`` transcribes, and ``references/command-line.md`` for usage.

Entry point::

    python3 "<skill_dir>/scripts/txn_harness.py" plan --target-org <sf-alias> [--config <file>] [options]
    python3 "<skill_dir>/scripts/txn_harness.py" run --target-org <sf-alias> [--config <file>] [options]

``--target-org`` accepts an ``sf`` CLI alias / username only (NOT a CCI alias).
"""
