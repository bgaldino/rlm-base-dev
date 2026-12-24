# Post-deploy component check: commands and measured behaviour

Part of the `overlay-pack` skill ([`SKILL.md`](../SKILL.md)). Read this before writing or changing the check a `deploy` step
makes, or when a metadata type can't be listed. How to read the result back is in `SKILL.md` → **Org read-back**.

A metadata deploy can report success without deploying what you meant. A deploy from
an ignored path reported success with an empty package [Measured: 264, prior build, date not recorded],
and an empty `package.xml` deploys nothing and succeeds. So a `deploy` step:

1. Reads `<dir>/package.xml` into (type, member) pairs. It refuses a `*` member and a
   manifest with no members before deploying.
2. Runs `sf project deploy start --metadata-dir <dir> --target-org <sf alias> --wait
   <wait> --json`, adding `--test-level RunSpecifiedTests --tests <name>` per listed test.
3. Fails with the component failures if the command or the deploy status is not
   Succeeded.
4. Compares the pairs with the result's `componentSuccesses` (type and full name).
5. Lists each type on the org with `sf org list metadata --metadata-type <type>
   --target-org <sf alias> --json` and matches members case-insensitively. A type the
   listing returns nothing for (`StandardValueSet` is not listable) is retrieved by
   name with `sf project retrieve start --metadata <type>:<member>
   --target-metadata-dir <tmp> --unzip --target-org <sf alias>`; a member with no retrieved
   file is missing. Name the target org on every `sf` call: without it the CLI falls back to
   its default org, which may not be the one the pack is loading.
6. Prints package.xml, deployed and on-org counts, names each `NOT DEPLOYED` and
   `NOT ON ORG` member, and exits 4 if any.

Fed wrong inputs, the check failed each way: an empty `package.xml` was refused before
deploying; a member expected but not shipped exited 4 as not deployed and not on the
org; an absent flow was listed missing. A member named in `package.xml` but missing
from the folder is refused by the platform itself ("named in package.xml, but was not
found in zipped directory") [Measured: 2026-11-18, 264]. `verify` found 93 components
from 7 deploy steps on two orgs, none missing [Measured: 2026-11-18, 264].

Run the deploy with `sf`, not CCI's `deploy` task, so the step reads the JSON result.
A page patch keeps its own retrieve-and-compare: a `run` step that retrieves the live
page, patches it, deploys, re-retrieves and checks every value.
