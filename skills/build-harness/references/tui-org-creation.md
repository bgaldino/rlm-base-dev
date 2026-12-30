# Creating a scratch org for a person through the TUI

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this when a person asks for an org and you take them through the
RLM Build Manager TUI. Resume, exit codes and stopping a run are in `SKILL.md`.

These instructions cover **Local build**. For **Isolated build**, see
[the isolated controls](../../../scripts/build_harness/tui/README.md#optional-isolated-runs).

## Step 1: Confirm defaults and ask for overrides

Before opening the TUI, ask the user to confirm these defaults:

- Dev Hub: the intended signed-in Hub
- org shape: `ent`
- days: `30`
- alias: auto-generated

Confirm all four settings before creation.

Suggested prompt:
"I can create this with shape `ent`, days `30`, and an auto-generated alias. Which Dev Hub should I use, and would you like to change the shape, days or alias?"

## Step 2: Launch TUI

```bash
./tui-cci
```

If startup exits unexpectedly, run:

```bash
./tui-cci --debug-launch
```

Fallback manual launch:

```bash
python -m venv .harness/tui-venv
.harness/tui-venv/bin/python -m pip install -r scripts/build_harness/tui/requirements.txt
.harness/tui-venv/bin/python -m scripts.build_harness.tui
```

## Step 3: Apply values in wizard

Choose **Local build**, then follow the wizard.

- Step 1: choose org shape (default `ent`, unless user overrode)
- Step 2: choose the Dev Hub and set alias and days (default `30`; alias can be generated, then user-approved)
- Step 3: review runtime flag overrides
- Step 4: monitor build output and status

The wizard's flag overrides affect the build itself, not only the display.

## Alias auto-generation guidance

If user accepts auto-generated alias, generate a unique, readable alias (<= 60 chars) with short random suffix, for example:

- `ent-tui-a3f9`

Always share the generated alias with the user before creation.

The TUI's own default alias is `<shape>-tui-<4char>`, and it retries on collisions.

## What the TUI does with a failed org

- A failed run triggers a scratch delete only if the org was created in that same TUI run.
- `delete_org_on_failure` defaults to `true`; set it to `false` in `scripts/build_harness/tui/settings.local.json` to preserve the org for inspection.
