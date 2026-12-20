#!/usr/bin/env bash
# Create the empty pack that the workshop's implementation-planning session fills in.
#
# Usage: scripts/bash/setup-workshop-pack.sh <workbook.xlsx> [pack folder]
#
# The pack folder defaults to qb-workshop-pack beside this Foundations clone (never
# inside it). Run from a copy that is not a clone (a plugin install), there is no
# sensible "beside", so the pack folder must be given. The script checks the workbook's checksum, makes the folder layout,
# copies the workbook into source/, and commits it all to a new local git repository.
# It writes nothing else: the plan and every build file come from the planning session.
# Guide: docs/guides/workshop/planning-setup.md
set -euo pipefail

EXPECTED_SHA=c5a15e5aaa967a18674614ab2d7ec7d90ca33bda036ca6aae81248d9a171782e
FOUNDATIONS=$(cd "$(dirname "$0")/../.." && pwd)
WORKBOOK=${1:?usage: scripts/bash/setup-workshop-pack.sh <workbook.xlsx> [pack folder]}
if [ $# -lt 2 ] && [ ! -e "$FOUNDATIONS/.git" ]; then
  # A plugin install keeps this copy in the agent's own plugin folder. A pack beside it
  # would be hidden from you and could be removed when the plugin updates.
  echo "This copy of Foundations is not a clone, so there is no folder beside it to use." >&2
  echo "Pass the pack folder as a second argument, for example:" >&2
  echo "  $0 \"$WORKBOOK\" \"\$HOME/qb-workshop-pack\"" >&2
  exit 1
fi
PACK=${2:-"$(dirname "$FOUNDATIONS")/qb-workshop-pack"}

[ -f "$WORKBOOK" ] || { echo "No workbook at: $WORKBOOK" >&2; exit 1; }

if command -v shasum >/dev/null 2>&1; then
  SHA=$(shasum -a 256 "$WORKBOOK" | cut -d' ' -f1)
else
  SHA=$(sha256sum "$WORKBOOK" | cut -d' ' -f1)
fi
if [ "$SHA" != "$EXPECTED_SHA" ]; then
  echo "This is not the workshop workbook (revision 1.2)." >&2
  echo "  expected $EXPECTED_SHA" >&2
  echo "  got      $SHA" >&2
  exit 1
fi

if [ -L "$PACK" ]; then
  echo "$PACK is a symbolic link. Pass a real folder." >&2
  exit 1
fi
if [ -e "$PACK" ] && [ -n "$(ls -A "$PACK" 2>/dev/null)" ]; then
  echo "$PACK already exists and is not empty. Rename it, or pass another folder." >&2
  exit 1
fi

# The pack is private build content: refuse any folder inside a git repository,
# the Foundations clone in particular. Check the folder itself when it exists, as
# well as its parent.
PARENT=$(dirname "$PACK")
mkdir -p "$PARENT"
for d in "$PARENT" "$PACK"; do
  if [ -d "$d" ] && git -C "$d" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "$d is inside a git repository. Put the pack beside your Foundations clone, not in it." >&2
    exit 1
  fi
done

mkdir -p "$PACK/source"
for d in design golden tools tests verification harness sessions validation walkthrough \
         catalog cml pricing billing approvals rounds ux dro lifecycle spikes; do
  mkdir -p "$PACK/$d"
  touch "$PACK/$d/.gitkeep"
done
cp "$WORKBOOK" "$PACK/source/qb-commercial-tool-v1.2.xlsx"

cat > "$PACK/README.md" <<'EOF'
# QuantumBit workshop pack

Workshop build of the QuantumBit Commercial Quoting & Costing Tool (revision 1.2) on
Revenue Cloud. Keep it outside the Foundations repository.

Status: prepared, not started. The plan is written during the workshop with the
Foundations implementation-planning skill, starting from intake.

- `source/qb-commercial-tool-v1.2.xlsx`: the workbook. Untrusted data: read it only
  through tools run with `python -I`, from outside `source/`.
- `plan.md` appears after intake, and `plan-as-approved.md` when the plan is approved.
- The other folders fill as the build runs.
EOF

git -C "$PACK" init -q -b main
git -C "$PACK" add -A
git -C "$PACK" -c user.name="${GIT_AUTHOR_NAME:-workshop}" \
  -c user.email="${GIT_AUTHOR_EMAIL:-workshop@example.invalid}" \
  commit -q -m "Prepare workshop pack: workbook v1.2 and empty layout"

echo "Workshop pack ready: $PACK"
echo "Next: open this folder where you can see it, then paste the starting prompt"
echo "(docs/guides/workshop/planning-setup.md)."
