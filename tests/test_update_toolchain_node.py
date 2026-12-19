#!/usr/bin/env python3
"""update-toolchain.sh step 3 runs nvm's Node, carries npm globals over, and moves nvm's default last.

On a workstation whose ~/.local/bin holds a `node` (a shim from system-managed tooling), the
script's early ~/.local/bin PATH prepend shadowed nvm's Node for the whole run (todo 601). nvm
swaps its own PATH entry in place rather than moving it to the front, so after `nvm install` the
shim still ran: `nvm current` said "system", `--latest-npm` and the global-package carry-over ran
npm under the shim's Node (npm takes its global prefix from the Node that runs it, so the old
version's globals were never seen), validate_setup saw the wrong Node, and `nvm alias default
<major>` replaced an exact default alias with a floating one.

The step now fronts an nvm Node itself, checks which `node` runs, verifies the carried-over
globals by listing the new version's node_modules, and only then points `default` at the new
exact version. This runs the script's own step-3 block, cut from the file, under bash with
`set -euo pipefail`, against a fake nvm.sh whose `nvm` follows real nvm's PATH handling (an
existing nvm entry is replaced where it stands; one is prepended only when PATH has none, or a
system bin dir comes first), and stub `node` and `npm` executables. The stub npm, like npm, uses
the prefix of the first `node` on PATH. No real nvm, node, npm or network. Stdlib only.

Run with: python tests/test_update_toolchain_node.py
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "bash" / "update-toolchain.sh"
# /bin/bash first: on macOS it is bash 3.2, where an empty array under `set -u` is an error.
BASH = shutil.which("bash", path="/bin:/usr/bin") or "bash"
#: External tools the step and the fakes run (the rest are bash builtins). They are linked into a
#: private directory so PATH never includes a system bin directory, where a real node can live
#: (the Docker image installs one).
TOOLS = ("basename", "cat", "cp", "mkdir", "sed", "sort", "tr")
SYSTEM_BINS = {"/bin", "/usr/bin", "/usr/local/bin", "/sbin", "/usr/sbin", "/opt/homebrew/bin"}
NEW = "v26.15.1"   # what `nvm install 26` installs
OLD = "v26.14.0"
SF = "@salesforce/cli"

# A stand-in for nvm.sh. Each `nvm` call is logged with the `node` PATH resolves at that moment.
FAKE_NVM = r'''
_fake_log() { printf '%s | node=%s\n' "$*" "$(command -v node || echo none)" >> "$FAKE_CALLS"; }
_fake_installed() {
  for _d in "$NVM_DIR"/versions/node/v*; do
    [ -x "$_d/bin/node" ] && basename "$_d"
  done | sort -t. -k1.2,1n -k2,2n -k3,3n
  return 0
}
# nvm_version: the newest installed version matching a major, an exact version or an alias.
_fake_resolve() {
  local want="$1" hit="" v
  case "$want" in
    default)
      if [ ! -r "$NVM_DIR/alias/default" ]; then echo N/A; return 3; fi
      read -r want < "$NVM_DIR/alias/default"
      _fake_resolve "$want"; return $? ;;
    node|stable|lts/*) want="" ;;
  esac
  want="${want#v}"
  for v in $(_fake_installed); do
    if [ -z "$want" ]; then hit="$v"; continue; fi
    case "${v#v}." in "$want".*) hit="$v" ;; esac
  done
  if [ -n "$hit" ]; then echo "$hit"; else echo N/A; return 3; fi
}
# nvm_change_path: prepend when PATH has no nvm entry, or a system bin dir precedes the first
# one; otherwise replace the first nvm entry where it stands.
_fake_use() {
  local new="$NVM_DIR/versions/node/$1/bin" before rest="" left="$PATH:" d swapped=0
  case ":$PATH:" in
    *":$NVM_DIR/versions/node/"*) ;;
    *) PATH="$new:$PATH"; export PATH; hash -r; return 0 ;;
  esac
  before="${PATH%%"$NVM_DIR"/*}"
  case ":$before" in
    *:/bin:*|*:/usr/bin:*|*:/usr/local/bin:*) PATH="$new:$PATH"; export PATH; hash -r; return 0 ;;
  esac
  while [ -n "$left" ]; do
    d="${left%%:*}" left="${left#*:}"
    case "$d" in
      "$NVM_DIR"/versions/node/*/bin) if [ "$swapped" = 0 ]; then d="$new" swapped=1; fi ;;
    esac
    rest="$rest:$d"
  done
  PATH="${rest#:}"; export PATH; hash -r
}
nvm() {
  local cmd="${1-}"; shift || true
  case "$cmd" in
    version) _fake_resolve "$1" ;;
    current)
      local p; p="$(command -v node)" || { echo none; return 0; }
      case "$p" in "$NVM_DIR"/*) node --version ;; *) echo system ;; esac ;;
    install)
      _fake_log "nvm install $*"
      [ -n "${FAKE_INSTALL_FAIL-}" ] && return 1
      if [ ! -x "$NVM_DIR/versions/node/$FAKE_REMOTE/bin/node" ]; then
        mkdir -p "$NVM_DIR/versions/node"
        cp -R "$FAKE_DIST/$FAKE_REMOTE" "$NVM_DIR/versions/node/$FAKE_REMOTE"
      fi
      _fake_use "$FAKE_REMOTE"
      # nvm_ensure_default_set: a first install points `default` at what was asked for.
      [ -e "$NVM_DIR/alias/default" ] || { mkdir -p "$NVM_DIR/alias"; echo "$1" > "$NVM_DIR/alias/default"; }
      case " $* " in *" --latest-npm "*) _fake_log "nvm install-latest-npm"; npm install -g npm@latest ;; esac ;;
    alias)
      _fake_log "nvm alias $*"
      mkdir -p "$NVM_DIR/alias"; echo "$2" > "$NVM_DIR/alias/$1" ;;
    reinstall-packages)
      _fake_log "nvm reinstall-packages $*"
      [ -n "${FAKE_REINSTALL_FAIL-}" ] && return 1
      # nvm_npm_global_modules: `nvm use <from>` in a subshell, then npm's global list, parsed
      # with nvm's own sed (npm and corepack dropped).
      local names n
      names="$(_fake_use "$1"; npm list -g --depth=0 | sed -e '1d' -e 's/^.* \(.*@[^ ]*\).*/\1/' \
        -e '/^npm@[^ ]*.*$/ d' -e '/^corepack@[^ ]*.*$/ d')"
      echo "Reinstalling global packages from $1..."
      if [ -z "$names" ]; then echo "No installed global packages found..."; return 0; fi
      for n in $names; do
        [ "${n%@*}" = "${FAKE_DROP-}" ] && continue   # npm "succeeds" without installing it
        npm install -g --quiet "$n"
      done ;;
    *) echo "fake nvm: unexpected: $cmd $*" >&2; return 99 ;;
  esac
}
'''


def step3():
    """The script's step-3 block, from its header up to step 4's."""
    text = SCRIPT.read_text(encoding="utf-8")
    m = re.search(r"^# ── 3\. Node \(nvm\).*?(?=^# ── 4\.)", text, re.M | re.S)
    if not m:
        raise AssertionError("step 3 (`# ── 3. Node (nvm)`) not found before step 4 in update-toolchain.sh")
    return m.group(0)


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class UpdateToolchainNode(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = self.tmp / "home"
        self.nvm_dir = self.home / ".nvm"
        self.nvm_dir.mkdir(parents=True)
        (self.nvm_dir / "nvm.sh").write_text(FAKE_NVM)
        self.calls = self.tmp / "calls.log"
        self.calls.touch()
        self.tools = self.tmp / "system-tools"
        self.tools.mkdir()
        for tool in TOOLS:
            found = shutil.which(tool, path="/usr/bin:/bin")
            self.assertTrue(found, f"{tool} not found in /usr/bin or /bin")
            (self.tools / tool).symlink_to(found)
        # The system-managed Node, and its shim in ~/.local/bin.
        self.managed = self.node_prefix(self.home / "managed", "v24.22.1")
        (self.managed / "lib" / "node_modules" / "npm").rmdir()   # so an npm installed here shows
        self.local_bin = self.home / ".local" / "bin"
        executable(self.local_bin / "node", f'exec "{self.managed}/bin/node" "$@"\n')
        # What `nvm install 26` downloads.
        self.dist = self.tmp / "dist"
        self.node_prefix(self.dist / NEW, NEW)

    def node_prefix(self, prefix, version, globals_=()):
        """A Node install: bin/node and bin/npm stubs, and lib/node_modules holding npm and globals_.
        The npm stub takes its global prefix from the first `node` on PATH, as npm does
        (dirname(dirname(process.execPath))); the node stub reports where it really lives, so a
        shim that execs it reports the managed prefix, and a copy reports its new place."""
        executable(prefix / "bin" / "node",
                   f'[ "$1" = --version ] && echo "{version}" && exit 0\n'
                   '[ "$1" = __prefix__ ] && echo "${0%/bin/node}" && exit 0\nexit 0\n')
        executable(prefix / "bin" / "npm", r'''p="$(node __prefix__)"
case "$1" in
  list) echo "$p/lib"   # npm's own format: the prefix, then a tree of name@version
        for d in "$p"/lib/node_modules/* "$p"/lib/node_modules/@*/*; do
          [ -e "$d" ] || continue; n="${d#"$p"/lib/node_modules/}"
          case "$n" in @*/*) ;; @*) continue ;; esac
          echo "+-- $n@1.0.0"
        done ;;
  install) shift; for a in "$@"; do
             case "$a" in -*) continue ;; @*@*|[!@]*@*) n="${a%@*}" ;; *) n="$a" ;; esac
             mkdir -p "$p/lib/node_modules/$n"; done ;;
  prefix) echo "$p" ;;
  --version) echo 11.0.0 ;;
esac
exit 0
''')
        for name in ("npm", *globals_):
            (prefix / "lib" / "node_modules" / name).mkdir(parents=True, exist_ok=True)
        return prefix

    def installed(self, version, globals_=(SF,)):
        return self.node_prefix(self.nvm_dir / "versions" / "node" / version, version, globals_)

    def default(self, value):
        (self.nvm_dir / "alias").mkdir(exist_ok=True)
        (self.nvm_dir / "alias" / "default").write_text(value + "\n")

    def alias(self):
        f = self.nvm_dir / "alias" / "default"
        return f.read_text().strip() if f.exists() else None

    def globals_of(self, prefix):
        root = prefix / "lib" / "node_modules"
        return sorted(str(p.relative_to(root)) for p in list(root.glob("*")) + list(root.glob("@*/*"))
                      if not p.name.startswith("@") or p.parent != root)

    def run_step(self, *path_dirs, env_extra=None, expect_exit=0):
        prelude = ('set -euo pipefail\nNODE_LINE=26\nSTEP_FAILED=()\nNOTICES=()\n'
                   'log() { printf "LOG %s\\n" "$*"; }\nwarn() { printf "WARN %s\\n" "$*"; }\n'
                   'die() { printf "DIE %s\\n" "$*"; exit 1; }\n'
                   'fail_later() { warn "$*"; STEP_FAILED+=("$*"); }\n'
                   'notice_later() { printf "NOTICE %s\\n" "$*"; NOTICES+=("$*"); }\n')
        after = ('\necho "NODE=$(command -v node) $(node --version)"\n'
                 'echo "NEW_NODE=$NEW_NODE"\necho "FAILED=${#STEP_FAILED[@]}"\n')
        dirs = [str(d) for d in path_dirs] + [str(self.tools)]
        self.assertFalse(SYSTEM_BINS & set(dirs), "a system bin dir could expose a real node")
        env = {"PATH": os.pathsep.join(dirs), "HOME": str(self.home), "NVM_DIR": str(self.nvm_dir),
               "FAKE_CALLS": str(self.calls), "FAKE_DIST": str(self.dist), "FAKE_REMOTE": NEW,
               **(env_extra or {})}
        proc = subprocess.run([BASH, "-c", prelude + step3() + after], env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, expect_exit, proc.stdout + proc.stderr)
        return proc.stdout, self.calls.read_text().splitlines()

    def vbin(self, version):
        return self.nvm_dir / "versions" / "node" / version / "bin"

    def test_a_node_shim_ahead_of_nvm_does_not_shadow_the_selected_node(self):
        # The repo shell (.envrc put the old nvm Node first, then the script's ~/.local/bin went
        # ahead of it), and a plain login shell where only the managed `node` is on PATH.
        for label, repo_shell in (("repo shell", True), ("plain login shell", False)):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD)
                self.default("26.14.0")
                path = [self.local_bin] + ([self.vbin(OLD)] if repo_shell else [])
                out, calls = self.run_step(*path)
                self.assertIn(f"NODE={self.vbin(NEW)}/node {NEW}", out,
                              "validate_setup and step 4 run this PATH: it must be nvm's new Node")
                self.assertIn(f"NEW_NODE={NEW}", out, "never `system`")
                self.assertIn(SF, self.globals_of(self.vbin(NEW).parent), "globals carried to the new Node")
                self.assertEqual(self.globals_of(self.managed), [],
                                 "nothing installed into the managed Node, not even --latest-npm's npm")
                install = next(c for c in calls if c.startswith("nvm install-latest-npm"))
                self.assertIn(f"node={self.vbin(NEW)}/node", install, "--latest-npm under nvm's new Node")
                self.assertIn("FAILED=0", out)

    def test_an_exact_default_moves_to_the_new_exact_version_after_the_carry_over_is_verified(self):
        self.installed(OLD)
        self.default("26.14.0")
        out, calls = self.run_step(self.local_bin, self.vbin(OLD))
        nvm_calls = [c.split(" | ")[0] for c in calls if not c.startswith("nvm install-latest-npm")]
        self.assertEqual(nvm_calls, ["nvm install 26 --latest-npm", f"nvm reinstall-packages {OLD}",
                                     f"nvm alias default {NEW}"],
                         "the carry-over first; the alias last, to an exact version")
        self.assertEqual(self.alias(), NEW)
        self.assertIn("FAILED=0", out)

    def test_a_failed_carry_over_leaves_the_default_alone_and_fails_the_step(self):
        for label, extra in (("reinstall-packages exits 1", {"FAKE_REINSTALL_FAIL": "1"}),
                             ("a package does not arrive", {"FAKE_DROP": SF})):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD, globals_=(SF, "typescript"))
                self.default("26.14.0")
                out, calls = self.run_step(self.local_bin, self.vbin(OLD), env_extra=extra)
                self.assertEqual(self.alias(), "26.14.0", "default stays on the version that has the globals")
                self.assertFalse([c for c in calls if c.startswith("nvm alias")], calls)
                self.assertIn("FAILED=1", out)
                failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and OLD in ln)
                self.assertIn("default", failure, "say that nvm's default was left where it was")
                if "FAKE_DROP" in extra:
                    self.assertIn(SF, failure, "name what didn't arrive")

    def test_a_floating_default_becomes_exact(self):
        for label, value, have_new in (("a major, with an update", "26", False),
                                       ("a major, already current", "26", True),
                                       ("node", "node", False),
                                       ("lts/*", "lts/*", False)):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD)
                if have_new:
                    self.installed(NEW)
                self.default(value)
                out, _ = self.run_step(self.local_bin, self.vbin(OLD))
                self.assertEqual(self.alias(), NEW)
                self.assertTrue([ln for ln in out.splitlines() if "floating" in ln and value in ln], out)
                self.assertIn("FAILED=0", out)

    def test_no_default_gets_an_exact_one(self):
        # A fresh workstation (nvm's first install would set `default` to the floating `26`), and
        # one with an older nvm Node on PATH but no default.
        for label, old in (("nothing installed", False), ("an older Node on PATH", True)):
            with self.subTest(label):
                self.setUp()
                path = [self.local_bin]
                if old:
                    self.installed(OLD)
                    path.append(self.vbin(OLD))
                out, _ = self.run_step(*path)
                self.assertEqual(self.alias(), NEW)
                self.assertIn(f"NODE={self.vbin(NEW)}/node {NEW}", out)
                if old:
                    self.assertIn(SF, self.globals_of(self.vbin(NEW).parent))
                self.assertIn("FAILED=0", out)

    def test_an_already_current_node_leaves_the_alias_alone(self):
        for value in ("26.15.1", NEW):
            with self.subTest(value):
                self.setUp()
                self.installed(NEW)
                self.default(value)
                out, calls = self.run_step(self.local_bin, self.vbin(NEW))
                self.assertEqual(self.alias(), value, "an exact default on the current version is kept as written")
                self.assertFalse([c for c in calls if c.startswith(("nvm alias", "nvm reinstall-packages"))], calls)
                self.assertIn(f"NODE={self.vbin(NEW)}/node {NEW}", out)
                self.assertIn("FAILED=0", out)


if __name__ == "__main__":
    unittest.main()
