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
exact version. A failed carry-over pins `default` to the old Node's exact version (so new
shells keep the globals and a rerun retries); `system` is never changed; globals the newest
older version holds and the new one lacks are named on every run (names only, never a bulk
carry-over command), and so are `corepack enable`
shims left behind; a dangling `npm link` (which npm lists as a bare `name@`, so nvm would
fetch that name from the registry) stops the carry-over until it is removed.

This runs the script's own step-3 block, cut from the file, under bash with `set -euo pipefail`, against a fake nvm.sh whose `nvm` follows real nvm's PATH handling (an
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
TOOLS = ("basename", "cat", "cp", "ln", "mkdir", "paste", "readlink", "sed", "sort", "tr")
SYSTEM_BINS = {"/bin", "/usr/bin", "/usr/local/bin", "/sbin", "/usr/sbin", "/opt/homebrew/bin"}
NEW = "v26.15.1"   # what `nvm install 26` installs
OLD = "v26.14.0"
SF = "@salesforce/cli"
STRANDED = "lacks npm globals that"


def stranded_names(notice):
    """The registry-installed package names a stranded-globals notice lists."""
    m = re.search(r"Installed from the registry: (.*?)\. ", notice)
    return m.group(1).split(", ") if m else []

# A stand-in for nvm.sh. Each `nvm` call is logged with the `node` PATH resolves at that moment.
FAKE_NVM = r'''
_fake_log() { printf '%s | node=%s nvm_bin=%s\n' "$*" "$(command -v node || echo none)" "${NVM_BIN-}" >> "$FAKE_CALLS"; }
_fake_installed() {
  for _d in "$NVM_DIR"/versions/node/v*; do
    [ -x "$_d/bin/node" ] && basename "$_d"
  done | sort -t. -k1.2,1n -k2,2n -k3,3n
  return 0
}
# nvm_resolve_alias: follows a chain of aliases to its literal end (`system`, `v26.9.9`, `26`),
# installed or not; nothing (exit 2) for an alias that isn't set.
nvm_resolve_alias() {
  local a="$1" seen=" "
  while [ -r "$NVM_DIR/alias/$a" ]; do
    case "$seen" in *" $a "*) return 2 ;; esac
    seen="$seen$a "; read -r a < "$NVM_DIR/alias/$a"
  done
  [ "$a" != "$1" ] || return 2
  case "$a" in [0-9]*.*.*) echo "v$a" ;; *) echo "$a" ;; esac
}
# nvm_version: the newest installed version matching a major, an exact version or an alias.
# `system` only when a node outside nvm is on PATH (nvm_has_system_node); else N/A.
_fake_resolve() {
  local want="$1" hit="" v
  case "$want" in
    default)
      if [ ! -r "$NVM_DIR/alias/default" ]; then echo N/A; return 3; fi
      read -r want < "$NVM_DIR/alias/default"
      _fake_resolve "$want"; return $? ;;
    system)
      local d p="" left="$PATH:"
      while [ -n "$left" ]; do
        d="${left%%:*}" left="${left#*:}"
        case "$d" in "$NVM_DIR"/*) continue ;; esac
        [ -x "$d/node" ] && { p="$d/node"; break; }
      done
      if [ -n "$p" ]; then echo system; return 0; fi; echo N/A; return 3 ;;
    node|stable|lts/*) want="" ;;
    *) if [ -r "$NVM_DIR/alias/$want" ]; then   # nvm_resolve_alias follows a chain of aliases
         read -r want < "$NVM_DIR/alias/$want"; _fake_resolve "$want"; return $?
       fi ;;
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
      [ -n "${FAKE_INSTALL_NOTHING-}" ] && return 0   # "succeeds" with nothing installed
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
      [ -n "${FAKE_ALIAS_FAIL-}" ] && return 1
      mkdir -p "$NVM_DIR/alias"; echo "$2" > "$NVM_DIR/alias/$1" ;;
    reinstall-packages)
      _fake_log "nvm reinstall-packages $*"
      [ -n "${FAKE_REINSTALL_FAIL-}" ] && return 1
      [ -n "${FAKE_INTERRUPT-}" ] && exit 130   # the run is stopped part-way (Ctrl-C, a closed lid)
      # nvm_npm_global_modules: `nvm use <from>` in a subshell, then npm's global list, parsed
      # with nvm's own sed: installs (npm and corepack dropped), and linked packages' targets.
      local list names links n rc=0
      list="$(_fake_use "$1"; npm list -g --depth=0 | sed -e '1d')"
      names="$(printf '%s\n' "$list" | sed -e '/ -> / d' -e 's/^.* \(.*@[^ ]*\).*/\1/' \
        -e '/^npm@[^ ]*.*$/ d' -e '/^corepack@[^ ]*.*$/ d')"
      links="$(printf '%s\n' "$list" | sed -n 's/.* -> \(.*\)/\1/ p')"
      echo "Reinstalling global packages from $1..."
      if [ -z "$names" ]; then echo "No installed global packages found..."; fi
      for n in $names; do
        [ "${n%@*}" = "${FAKE_DROP-}" ] && continue   # npm "succeeds" without installing it
        if [ "${n%@*}" = "${FAKE_DANGLE-}" ]; then   # leaves a link to nothing in its place
          d="$(node __prefix__)/lib/node_modules/${n%@*}"; mkdir -p "${d%/*}"; ln -s "$FAKE_DIST/nothing" "$d"; continue
        fi
        npm install -g --quiet "$n"
      done
      # `cd <target> && npm link` for each; a target that is gone fails, and so does the command.
      for n in $links; do
        [ "${n##*/}" = "${FAKE_DROP-}" ] && continue
        if [ "${n##*/}" = "${FAKE_LINK_AS_COPY-}" ]; then mkdir -p "$(node __prefix__)/lib/node_modules/${n##*/}"; continue; fi
        if [ "${n##*/}" = "${FAKE_DANGLE-}" ]; then ln -s "$FAKE_DIST/nothing" "$(node __prefix__)/lib/node_modules/${n##*/}"; continue; fi
        if [ -d "$n" ] || [ -f "$n" ]; then ln -s "$n" "$(node __prefix__)/lib/node_modules/${n##*/}"; else echo "cd: $n: no such directory" >&2; rc=1; fi
      done
      return "$rc" ;;
    *) echo "fake nvm: unexpected: $cmd $*" >&2; return 99 ;;
  esac
}
'''


def finish_run():
    """The script's own end-of-run function, which the Node step calls to stop a run."""
    text = SCRIPT.read_text(encoding="utf-8")
    m = re.search(r"^finish_run\(\) \{.*?^\}\n", text, re.M | re.S)
    if not m:
        raise AssertionError("finish_run() not found in update-toolchain.sh")
    return m.group(0)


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
  # npm's own format: the prefix, then a tree of name@version. As npm 11 prints them, measured
  # on a throwaway prefix: a link is `name@version -> path`, and a link whose target is gone is
  # a bare `name@`, with no arrow (and npm still exits 0).
  list) echo "$p/lib"
        for d in "$p"/lib/node_modules/* "$p"/lib/node_modules/@*/*; do
          [ -e "$d" ] || [ -L "$d" ] || continue; n="${d#"$p"/lib/node_modules/}"
          case "$n" in @*/*) ;; @*) continue ;; esac
          if [ -L "$d" ] && [ ! -e "$d" ]; then echo "+-- $n@"
          elif [ -L "$d" ]; then echo "+-- $n@1.0.0 -> $(readlink "$d")"
          else echo "+-- $n@1.0.0"; fi
        done ;;
  # `name@` with no version asks the registry for whatever package has that name.
  install) shift; for a in "$@"; do
             case "$a" in -*) continue ;; @*@|[!@]*@) n="${a%@}" ;; @*@*|[!@]*@*) n="${a%@*}" ;; *) n="$a" ;; esac
             mkdir -p "$p/lib/node_modules/$n"
             case "$a" in *@) : > "$p/lib/node_modules/$n/from-the-registry" ;; esac; done ;;
  link) d="$(pwd -P)"; ln -s "$d" "$p/lib/node_modules/${d##*/}" ;;   # from a project's directory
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

    def run_step(self, *path_dirs, env_extra=None, expect_exit=0, earlier=False):
        prelude = ('set -euo pipefail\nNODE_LINE=26\nSTEP_FAILED=()\nNOTICES=()\n'
                   'log() { printf "LOG %s\\n" "$*"; }\nwarn() { printf "WARN %s\\n" "$*"; }\n'
                   'die() { printf "DIE %s\\n" "$*"; exit 1; }\n'
                   'fail_later() { warn "$*"; STEP_FAILED+=("$*"); }\n'
                   'notice_later() { printf "NOTICE %s\\n" "$*"; NOTICES+=("$*"); }\n' + finish_run())
        if earlier:
            prelude += 'fail_later "EARLIER: step 2 failed"\nnotice_later "EARLIER: a step-1 notice"\n'
        after = ('\necho STEP_4_REACHED\necho "NODE=$(command -v node) $(node --version)"\n'
                 'echo "NEW_NODE=$NEW_NODE"\necho "FAILED=${#STEP_FAILED[@]}"\n')
        proc = self.sh(prelude + step3() + after, *path_dirs, env_extra=env_extra)
        self.assertEqual(proc.returncode, expect_exit, proc.stdout + proc.stderr)
        return proc.stdout, self.calls.read_text().splitlines()

    def sh(self, script, *path_dirs, env_extra=None):
        """Run bash in the sandbox: its HOME and NVM_DIR, and PATH = path_dirs + the tool links."""
        dirs = [str(d) for d in path_dirs] + [str(self.tools)]
        self.assertFalse(SYSTEM_BINS & set(dirs), "a system bin dir could expose a real node")
        env = {"PATH": os.pathsep.join(dirs), "HOME": str(self.home), "NVM_DIR": str(self.nvm_dir),
               "FAKE_CALLS": str(self.calls), "FAKE_DIST": str(self.dist), "FAKE_REMOTE": NEW,
               **(env_extra or {})}
        return subprocess.run([BASH, "-c", script], env=env, capture_output=True, text=True, timeout=60)

    def rerun_keeps_default_until_the_new_node_has_everything(self, missing=SF):
        """The rerun after a failure that left the new Node installed: no bulk reinstall into it,
        `default` stays on the old Node with a notice naming what is missing, and moves once the
        owner installs that under the new Node."""
        self.calls.write_text("")
        out, calls = self.run_step(self.local_bin, self.vbin(NEW))
        self.assertFalse([c for c in calls if c.startswith("nvm reinstall-packages")], calls)
        self.assertEqual(self.alias(), OLD)
        self.assertIn("FAILED=0", out)
        self.assertTrue([ln for ln in out.splitlines() if ln.startswith("NOTICE") and "default" in ln and missing in ln], out)
        (self.vbin(NEW).parent / "lib" / "node_modules" / missing).mkdir(parents=True, exist_ok=True)
        out, calls = self.run_step(self.local_bin, self.vbin(NEW))
        self.assertEqual(self.alias(), NEW)
        self.assertIn("FAILED=0", out)

    def new_shell_node(self):
        """What a new shell outside the repo gets from nvm's `default` (`nvm version default`)."""
        return self.sh(f'. "{self.nvm_dir}/nvm.sh"; nvm version default').stdout.strip()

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

    def test_a_failed_carry_over_pins_default_to_the_old_node_and_a_rerun_retries_it(self):
        # A floating, missing or dangling default would resolve to the new, empty Node once it is
        # installed (nvm itself writes a floating one when there is none). After a failure new
        # shells must keep the old Node, and a rerun must carry from it again.
        for label, value in (("a floating major", "26"), ("no default", None),
                             ("a default naming an uninstalled version", "26.9.9")):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD)
                if value:
                    self.default(value)
                out, _ = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_REINSTALL_FAIL": "1"})
                self.assertIn("FAILED=1", out)
                self.assertEqual(self.alias(), OLD, "pinned to the exact old version")
                self.assertEqual(self.new_shell_node(), OLD, "new shells keep the Node that has the globals")
                failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and OLD in ln)
                self.assertNotIn("carries them over from", failure, "a rerun doesn't carry into a Node it didn't install")
                self.rerun_keeps_default_until_the_new_node_has_everything()

    def test_the_default_is_pinned_to_the_old_node_before_nvm_install(self):
        # A floating, missing or uninstalled default would resolve to the new Node the moment
        # `nvm install` creates it, before its globals are verified. So it is pinned to the exact
        # old version first, and a run stopped part-way leaves new shells, and the rerun, on it.
        for label, value in (("a floating major", "26"), ("no default", None),
                             ("a default naming an uninstalled version", "26.9.9")):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD)
                if value:
                    self.default(value)
                out, calls = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_INTERRUPT": "1"},
                                           expect_exit=130)
                nvm_calls = [c.split(" | ")[0] for c in calls]
                self.assertLess(nvm_calls.index(f"nvm alias default {OLD}"), nvm_calls.index("nvm install 26 --latest-npm"))
                self.assertEqual(self.alias(), OLD)
                self.assertEqual(self.new_shell_node(), OLD, "new shells keep the Node that has the globals")
                self.rerun_keeps_default_until_the_new_node_has_everything()

    def test_a_default_that_resolves_to_system_is_never_written(self):
        # `system` directly, or through another alias. Decided once, on what `default` resolves to.
        for label, chain in (("system", {"default": "system"}), ("an alias chain", {"default": "mine", "mine": "system"})):
            for outcome in ("carried", "failed"):
                with self.subTest(f"{label}, {outcome}"):
                    self.setUp()
                    self.installed(OLD, globals_=(SF, "typescript"))
                    for name, target in chain.items():
                        (self.nvm_dir / "alias").mkdir(exist_ok=True)
                        (self.nvm_dir / "alias" / name).write_text(target + "\n")
                    extra = {"FAKE_DROP": "typescript"} if outcome == "failed" else {}
                    out, calls = self.run_step(self.local_bin, self.vbin(OLD), env_extra=extra)
                    self.assertFalse([c for c in calls if c.startswith("nvm alias")], calls)
                    self.assertEqual(self.alias(), chain["default"])
                    if outcome == "carried":
                        self.assertIn("FAILED=0", out)
                        self.assertTrue([ln for ln in out.splitlines() if ln.startswith("NOTICE") and "'system'" in ln], out)
                        continue
                    # Nowhere to keep a retry source: say where the packages are, promise no retry.
                    self.assertIn("FAILED=1", out)
                    failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and "typescript" in ln)
                    self.assertIn(f"still under {OLD}", failure)
                    self.assertNotRegex(failure.lower(), r"carries them over|retr")
                    # The next run's comparison names what is still missing.
                    self.calls.write_text("")
                    out, calls = self.run_step(self.local_bin, self.vbin(NEW))
                    self.assertFalse([c for c in calls if c.startswith("nvm alias")], calls)
                    notice = next((ln for ln in out.splitlines() if ln.startswith("NOTICE") and STRANDED in ln), None)
                    self.assertTrue(notice, out)
                    self.assertEqual(stranded_names(notice), ["typescript"])

    def test_a_system_default_with_no_system_node_on_path_is_still_never_written(self):
        # Real nvm: `nvm version default` says N/A, not `system`, when no node outside nvm is on
        # PATH; nvm_resolve_alias still says `system`. The owner's choice stands either way.
        for label, chain in (("system", {"default": "system"}), ("an alias chain", {"default": "mine", "mine": "system"})):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD)
                (self.nvm_dir / "alias").mkdir(exist_ok=True)
                for name, target in chain.items():
                    (self.nvm_dir / "alias" / name).write_text(target + "\n")
                out, calls = self.run_step(self.vbin(OLD))   # no `node` outside nvm on PATH
                self.assertFalse([c for c in calls if c.startswith("nvm alias")], calls)
                self.assertEqual(self.alias(), chain["default"])
                self.assertIn(SF, self.globals_of(self.vbin(NEW).parent))
                self.assertIn("FAILED=0", out)

    def test_a_failed_pin_says_so_and_stops_before_installing(self):
        self.installed(OLD)
        self.default("26")
        out, calls = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_ALIAS_FAIL": "1"},
                                   expect_exit=1, earlier=True)
        self.assertFalse([c for c in calls if c.startswith("nvm install")], calls)
        self.assertEqual(self.alias(), "26")
        failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and "Node:" in ln)
        self.assertIn("still '26'", failure)
        self.assertNotIn(f"names {OLD}", failure, "the pin didn't happen: don't say it did")
        self.assertNotRegex(failure.lower(), r"carries them over")
        self.assertGreaterEqual(out.count("EARLIER: step 2 failed"), 2, "repeated by the end of run")
        self.assertIn("2 step(s) failed", out)

    def test_a_failed_nvm_install_ends_the_run_through_its_usual_end(self):
        # Under `set -e` a failed `nvm install`, or nvm reporting no Node after it, would exit on the
        # spot: steps 1-2's failures and notices, and the alias just pinned, would go unmentioned.
        # (nvm reporting no Node after an install: test_a_failure_with_no_alias_says_none.)
        for label, extra in (("nvm install fails", {"FAKE_INSTALL_FAIL": "1"}),):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD)
                self.default("26")
                out, _ = self.run_step(self.local_bin, self.vbin(OLD), env_extra=extra, expect_exit=1, earlier=True)
                self.assertNotIn("STEP_4_REACHED", out)
                self.assertEqual(self.alias(), OLD)
                failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and "Node:" in ln)
                self.assertIn(f"names {OLD}", failure, "the pin is mentioned")
                self.assertGreaterEqual(out.count("EARLIER: step 2 failed"), 2)
                self.assertGreaterEqual(out.count("EARLIER: a step-1 notice"), 2)
                self.assertIn("2 step(s) failed", out)

    def test_a_failed_carry_over_under_a_system_default_promises_a_later_notice_only_from_an_older_node(self):
        # Later runs compare the newest version older than the new one: from a newer one (a v27
        # beside the new v26), no later notice comes, so none is promised.
        for label, old, promised in (("older", OLD, True), ("a newer major", "v27.1.0", False)):
            with self.subTest(label):
                self.setUp()
                self.installed(old, globals_=(SF, "typescript"))
                self.default("system")
                out, _ = self.run_step(self.local_bin, self.vbin(old), env_extra={"FAKE_DROP": "typescript"})
                self.assertIn("FAILED=1", out)
                failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and "typescript" in ln)
                self.assertIn(f"still under {old}", failure)
                self.assertEqual("later run" in failure, promised, failure)

    def test_a_link_whose_old_target_cant_be_entered_still_needs_a_working_link(self):
        # Two directories that can't be resolved compare equal as empty: never count that as carried.
        target = self.tmp / "projects" / "a-file-tool"
        target.parent.mkdir(parents=True)
        target.write_text("not a directory\n")
        old = self.installed(OLD)
        (old / "lib" / "node_modules" / "a-file-tool").symlink_to(target)
        self.default("26.14.0")
        out, _ = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_DANGLE": "a-file-tool"})
        self.assertIn("FAILED=1", out)
        self.assertTrue([ln for ln in out.splitlines() if ln.startswith("WARN") and "a-file-tool" in ln], out)

    def test_a_failure_with_no_alias_says_none(self):
        # A first install after which nvm reports no Node, and so no alias (nvm sets one only on
        # success). It ends through the run's usual end too, repeating steps 1-2's failures.
        out, _ = self.run_step(self.local_bin, env_extra={"FAKE_INSTALL_NOTHING": "1"}, expect_exit=1, earlier=True)
        self.assertIsNone(self.alias())
        self.assertNotIn("STEP_4_REACHED", out)
        failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and "Node:" in ln)
        self.assertIn("alias is none", failure)
        self.assertGreaterEqual(out.count("EARLIER: step 2 failed"), 2)
        self.assertIn("2 step(s) failed", out)

    def test_an_unusable_link_under_the_new_version_is_not_counted_as_carried(self):
        # A link to nothing satisfies `-L` but not `-e`: the package isn't there to run.
        self.installed(OLD)
        self.default("26.14.0")
        out, _ = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_DANGLE": SF})
        self.assertIn("FAILED=1", out)
        failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and "missing" in ln)
        self.assertIn(SF, failure)
        self.assertEqual(self.alias(), "26.14.0")

    def test_a_healthy_linked_global_must_come_back_as_a_link_to_the_same_project(self):
        # nvm re-links a healthy `npm link` global (`cd <target> && npm link`) rather than fetching
        # its name from the registry, so the check wants the same: a link to the same directory.
        for label, extra, ok in (("re-linked", {}, True), ("a registry copy in its place", {"FAKE_LINK_AS_COPY": "my-tool"}, False)):
            with self.subTest(label):
                self.setUp()
                project = self.tmp / "projects" / "my-tool"
                project.mkdir(parents=True)
                old = self.installed(OLD)
                (old / "lib" / "node_modules" / "my-tool").symlink_to(project)
                self.default("26.14.0")
                out, _ = self.run_step(self.local_bin, self.vbin(OLD), env_extra=extra)
                if ok:
                    self.assertIn("FAILED=0", out)
                    link = self.vbin(NEW).parent / "lib" / "node_modules" / "my-tool"
                    self.assertEqual(link.resolve(), project.resolve())
                else:
                    self.assertIn("FAILED=1", out)
                    self.assertTrue([ln for ln in out.splitlines() if ln.startswith("WARN") and "my-tool" in ln], out)

    def test_stranded_linked_globals_get_npm_link_from_their_directory_never_a_registry_install(self):
        project = self.tmp / "projects" / "my-tool"
        project.mkdir(parents=True)
        old = self.installed(OLD)
        (old / "lib" / "node_modules" / "my-tool").symlink_to(project)
        self.installed(NEW, globals_=())
        self.default("26")
        out, _ = self.run_step(self.local_bin, self.vbin(NEW))
        self.assertIn("FAILED=0", out)
        self.assertEqual(stranded_names(out), [SF], "the linked one isn't a registry package")
        self.assertNotIn("npm install -g my-tool", out)
        line = next(ln for ln in out.splitlines() if "npm link" in ln and str(project.resolve()) in ln)
        self.assertIn(f"cd '{project.resolve()}'", line)
        proc = self.sh(line.strip(), self.local_bin)   # as printed, with the managed `node` first
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual((self.vbin(NEW).parent / "lib" / "node_modules" / "my-tool").resolve(), project.resolve())
        self.assertEqual(self.globals_of(self.managed), [])

    def test_a_node_installed_before_the_run_gets_no_bulk_reinstall(self):
        # Its own globals stay as they are (a newer typescript, a link of its own). `default` moves
        # to it only when it already has every global the old default's version has.
        for label, new_has, moves in (("it has them all", (SF, "typescript"), True),
                                      ("it lacks sf", ("typescript",), False)):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD, globals_=(SF, "typescript"))
                new = self.installed(NEW, globals_=new_has)
                mark = new / "lib" / "node_modules" / "typescript" / "its-own-version"
                mark.write_text("5\n")
                self.default("26.14.0")
                out, calls = self.run_step(self.local_bin, self.vbin(OLD))
                self.assertFalse([c for c in calls if c.startswith("nvm reinstall-packages")], calls)
                self.assertTrue(mark.exists(), "its own globals untouched")
                self.assertIn("FAILED=0", out)
                if moves:
                    self.assertEqual(self.alias(), NEW)
                else:
                    self.assertEqual(self.alias(), "26.14.0", "a fresh shell keeps working tools")
                    notice = next(ln for ln in out.splitlines() if ln.startswith("NOTICE") and "default" in ln and SF in ln)
                    self.assertIn("only when this script installs it", notice)

    def test_a_system_default_is_left_alone(self):
        # An owner who points nvm's default at the system Node chose system-first on purpose.
        self.installed(OLD)
        self.default("system")
        out, calls = self.run_step(self.local_bin, self.vbin(OLD))
        self.assertEqual(self.alias(), "system")
        self.assertFalse([c for c in calls if c.startswith("nvm alias")], calls)
        self.assertIn(SF, self.globals_of(self.vbin(NEW).parent), "globals still carried to the new Node")
        self.assertTrue([ln for ln in out.splitlines() if ln.startswith("NOTICE") and "'system'" in ln], out)
        self.assertNotIn("floating", out)
        self.assertIn("FAILED=0", out)

    def test_a_dangling_linked_global_stops_the_run_before_anything_is_installed(self):
        # `npm link`ed from a project that is gone. npm lists it as a bare `name@`, so nvm would ask
        # the registry for whatever package has that name, and so would step 4 for `sf`. The run
        # stops before `nvm install`, so nothing changes until the link is removed.
        old = self.installed(OLD)
        link = old / "lib" / "node_modules" / "@salesforce" / "cli"
        shutil.rmtree(link)
        link.symlink_to(self.tmp / "deleted-project")
        self.default("26")
        out, calls = self.run_step(self.local_bin, self.vbin(OLD), expect_exit=1, earlier=True)
        self.assertNotIn("STEP_4_REACHED", out)
        self.assertFalse([c for c in calls if c.startswith(("nvm install", "nvm reinstall-packages"))], calls)
        self.assertFalse((self.nvm_dir / "versions" / "node" / NEW).exists(), "nothing installed")
        self.assertEqual(self.alias(), OLD, "new shells keep the old Node meanwhile")
        # The exact command for each link, one per line: a single symlink path, quoted, no -r, no glob.
        self.assertIn(f"\n  rm '{link}'\n", out + "\n")
        self.assertGreaterEqual(out.count("EARLIER: step 2 failed"), 2)
        link.unlink()
        self.installed(OLD)   # its sf back, from the registry
        self.calls.write_text("")
        out, _ = self.run_step(self.local_bin, self.vbin(OLD))
        self.assertIn("FAILED=0", out)
        self.assertIn(SF, self.globals_of(self.vbin(NEW).parent))
        self.assertEqual(self.alias(), NEW)

    def test_globals_stranded_on_an_older_version_are_named_without_a_bulk_command(self):
        # What the shadowed run left behind: the newest version, which `default` resolves to, has
        # no globals, and an older one still holds them, beside a link whose directory is gone.
        # The notice names the packages and how to install one; it never prints a bulk carry-over
        # (which would send the broken link's name to the registry) or offers the link for install.
        old = self.installed(OLD)
        (old / "lib" / "node_modules" / "gone-tool").symlink_to(self.tmp / "deleted-project")
        self.installed(NEW, globals_=())
        self.default("26")
        out, calls = self.run_step(self.local_bin, self.vbin(NEW))
        self.assertIn("FAILED=0", out)
        self.assertEqual(self.alias(), NEW)
        notice = next((ln for ln in out.splitlines() if ln.startswith("NOTICE") and STRANDED in ln), None)
        self.assertTrue(notice, out)
        self.assertEqual(stranded_names(notice), [SF])
        self.assertNotIn("reinstall-packages", out)
        self.assertNotIn("npm install -g gone-tool", notice)
        self.assertRegex(notice, r"no longer exist[^.]*: gone-tool")
        install = re.search(r"(\(PATH=.*npm install -g <name>\))", notice)
        self.assertTrue(install, notice)
        # The command as printed works from a shell where the managed `node` is first.
        proc = self.sh(install.group(1).replace("<name>", SF), self.local_bin)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(SF, self.globals_of(self.vbin(NEW).parent))
        self.assertEqual(self.globals_of(self.managed), [])

    def test_a_newer_version_beside_the_new_one_never_draws_the_stranded_notice(self):
        self.installed("v27.1.0", globals_=("typescript",))
        self.installed(OLD, globals_=(SF,))
        self.default("v26.14.0")
        out, _ = self.run_step(self.local_bin, self.vbin(OLD))
        self.assertIn("FAILED=0", out)
        self.assertEqual(self.alias(), NEW)
        self.assertFalse([ln for ln in out.splitlines() if "v27.1.0" in ln or "typescript" in ln], out)

    def test_globals_still_missing_from_the_newest_other_version_are_named_on_every_run(self):
        # The first run names both; step 4 then installs sf under the new Node, and the next run
        # still names what is missing, not what has since arrived.
        self.installed(OLD, globals_=(SF, "typescript"))
        self.installed(NEW, globals_=())
        self.default("26")
        for run, (named, not_named) in enumerate(((("typescript", SF), ()), (("typescript",), (SF,)))):
            if run == 1:  # what step 4 did on the first run
                (self.vbin(NEW).parent / "lib" / "node_modules" / SF).mkdir(parents=True, exist_ok=True)
            with self.subTest(run=run + 1):
                out, _ = self.run_step(self.local_bin, self.vbin(NEW))
                self.assertIn("FAILED=0", out, "a notice, never a failure")
                notice = next((ln for ln in out.splitlines() if ln.startswith("NOTICE") and f"{STRANDED} {OLD}" in ln), None)
                self.assertTrue(notice, out)
                self.assertEqual(sorted(stranded_names(notice)), sorted(named))
                for name in not_named:
                    self.assertNotIn(name, stranded_names(notice))
                self.assertNotIn("reinstall-packages", notice)
                self.assertIn("each run", notice)

    def test_no_stranded_notice_when_the_new_version_has_them_all(self):
        self.installed("v26.10.0", globals_=("typescript",))
        self.installed(OLD, globals_=(SF,))
        self.installed(NEW, globals_=(SF,))
        self.default("v26.15.1")
        out, _ = self.run_step(self.local_bin, self.vbin(NEW))
        self.assertFalse([ln for ln in out.splitlines() if STRANDED in ln], out)
        self.assertIn("FAILED=0", out)

    def test_a_corepack_that_nvm_does_not_carry_is_named_only_when_its_shims_are_in_use(self):
        # `corepack enable` links pnpm, yarn, ... in the version's bin to corepack's shims. A bin
        # with only corepack's own entry (an older Node bundled it) holds none.
        for label, shims, expect in (("enabled", ("pnpm", "yarn"), True), ("bundled, never enabled", (), False),
                                     ("enabled, the new bin's pnpm a link to nothing", ("pnpm",), True)):
            with self.subTest(label):
                self.setUp()
                old = self.installed(OLD, globals_=(SF, "corepack"))
                for name in ("corepack", *shims):
                    (old / "bin" / name).symlink_to(f"../lib/node_modules/corepack/dist/{name}.js")
                if "nothing" in label:
                    (self.dist / NEW / "bin" / "pnpm").symlink_to("../lib/node_modules/corepack/dist/pnpm.js")
                self.default("26.14.0")
                out, _ = self.run_step(self.local_bin, self.vbin(OLD))
                self.assertIn("FAILED=0", out)
                notice = [ln for ln in out.splitlines() if ln.startswith("NOTICE") and "corepack" in ln]
                self.assertEqual(bool(notice), expect, out)
                if expect:
                    self.assertIn("pnpm", notice[0])

    def test_a_node_that_fails_its_check_stops_the_run_before_step_4(self):
        # Step 4 runs `npm install -g` under whatever `node` this step leaves: never one that just
        # failed its check. The run stops through the script's own end of run, naming both what runs
        # and what it reports.
        for label, old in (("an update", True), ("a first install", False)):
            with self.subTest(label):
                self.setUp()
                executable(self.dist / NEW / "bin" / "node",
                           '[ "$1" = --version ] && echo v0.0.1 && exit 0\n'
                           '[ "$1" = __prefix__ ] && echo "${0%/bin/node}" && exit 0\nexit 0\n')
                path = [self.local_bin]
                if old:
                    self.installed(OLD)
                    self.default("26.14.0")
                    path.append(self.vbin(OLD))
                out, calls = self.run_step(*path, expect_exit=1, earlier=True)
                self.assertNotIn("STEP_4_REACHED", out)
                self.assertGreaterEqual(out.count("EARLIER: step 2 failed"), 2, "earlier failures repeated")
                self.assertIn("step(s) failed", out, "ended by the script's own end of run")
                failure = next(ln for ln in out.splitlines() if ln.startswith("WARN") and "v0.0.1" in ln)
                self.assertIn(f"{self.vbin(NEW)}/node", failure, "the path that runs")
                self.assertNotRegex(failure, r"from +again|from +\.")
                self.assertFalse([c for c in calls if c.startswith("nvm reinstall-packages")], calls)
                if old:
                    self.assertEqual(self.alias(), "26.14.0")

    def test_an_inherited_nvm_bin_is_not_left_stale(self):
        stale = {"NVM_BIN": str(self.tmp / "stale" / "bin"), "NVM_INC": str(self.tmp / "stale" / "inc")}
        out, calls = self.run_step(self.local_bin, env_extra=stale)
        install = next(c for c in calls if c.startswith("nvm install 26"))
        self.assertNotIn("stale", install, "nvm runs with NVM_BIN cleared or naming a real version")
        self.assertIn("FAILED=0", out)


if __name__ == "__main__":
    unittest.main()
