"""Answers an old command of the Transaction Data Harness, which moved; goes with the next release line. Org access: none."""
with open(2, "w", closefd=False) as stderr:
    print("ERROR: the harness moved: run `python skills/txn-data-harness/scripts/txn_harness.py <command>` from the "
          "clone's root (plugin install: give the script's full path, from your own folder)", file=stderr)
raise SystemExit(2)
