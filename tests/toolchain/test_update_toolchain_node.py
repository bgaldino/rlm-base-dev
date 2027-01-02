#!/usr/bin/env python3
"""update-toolchain.sh steps 3-4 install nvm's Node and the repo's sf under it, then move nvm's default.

On a workstation whose ~/.local/bin holds a `node` (a shim from system-managed tooling), the
script's early ~/.local/bin PATH prepend shadowed nvm's Node for the whole run (todo 601). nvm
swaps its own PATH entry in place rather than moving it to the front, so after `nvm install` the
shim still ran: `nvm current` said "system", npm ran under the shim's Node (npm takes its global
prefix from the Node that runs it), validate_setup saw the wrong Node, and `nvm alias default
<major>` replaced an exact default alias with a floating one.

Step 3 now fronts an nvm Node itself, checks which `node` runs, and installs Node only: no npm
global is moved. Step 4 puts the repo's sf CLI under the new Node; only once that sf runs does
`default` move to the new exact version (it is pinned to the old exact version before `nvm
install`, and `system` is never written). The other npm globals of the newest older version
that the new one lacks are then listed (registry ones, linked ones and dangling links apart,
each with its own command), never installed, and the listing never fails the run.

This runs the script's own step-3 and step-4 blocks, cut from the file, under bash with `set -euo
pipefail`, against a fake nvm.sh whose `nvm` follows real nvm's PATH handling (an existing nvm
entry is replaced where it stands; one is prepended only when PATH has none, or a system bin dir
comes first), and stub `node`, `npm` and `sf` executables. The stub npm, like npm, uses the
prefix of the first `node` on PATH. No real nvm, node, npm, sf or network. Stdlib only.

Run with: python tests/toolchain/test_update_toolchain_node.py
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "bash" / "update-toolchain.sh"
# /bin/bash first: on macOS it is bash 3.2, where an empty array under `set -u` is an error.
BASH = shutil.which("bash", path="/bin:/usr/bin") or "bash"
#: External tools the steps and the fakes run (the rest are bash builtins). They are linked into a
#: private directory so PATH never includes a system bin directory, where a real node or sf can
#: live (the Docker image installs both).
TOOLS = ("basename", "chmod", "cp", "cut", "head", "ln", "mkdir", "rm", "sort", "tr")
SYSTEM_BINS = {"/bin", "/usr/bin", "/usr/local/bin", "/sbin", "/usr/sbin", "/opt/homebrew/bin"}
NEW = "v26.15.1"   # what `nvm install 26` installs
OLD = "v26.14.0"
SF = "@salesforce/cli"
LISTED = "are listed here, not moved"
#: Words a message must not use: nothing is carried over, and nothing is retried later.
PROMISES = r"carr|reinstall|retr|migrat"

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
      [ -n "${FAKE_INTERRUPT-}" ] && exit 130   # the run is stopped part-way (Ctrl-C, a closed lid)
      _fake_use "$FAKE_REMOTE"
      # nvm_ensure_default_set: a first install points `default` at what was asked for.
      [ -e "$NVM_DIR/alias/default" ] || { mkdir -p "$NVM_DIR/alias"; echo "$1" > "$NVM_DIR/alias/default"; }
      case " $* " in *" --latest-npm "*) _fake_log "nvm install-latest-npm"; npm install -g npm@latest ;; esac ;;
    alias)
      _fake_log "nvm alias $*"
      [ -n "${FAKE_ALIAS_FAIL-}" ] && return 1
      mkdir -p "$NVM_DIR/alias"; echo "$2" > "$NVM_DIR/alias/$1" ;;
    *) _fake_log "nvm $cmd $*"; echo "fake nvm: unexpected: $cmd $*" >&2; return 99 ;;
  esac
}
'''

# The sf CLI's bin entry, as npm installs it under a Node's prefix.
FAKE_SF = '[ "$1" = --version ] && echo "@salesforce/cli/2.0.0 fake" && exit 0\nexit 0\n'


def block(name):
    """A block of the script, cut from the file: a function definition, or a step up to the next."""
    text = SCRIPT.read_text(encoding="utf-8")
    pattern = {"finish_run": r"^finish_run\(\) \{.*?^\}\n",
               "step3": r"^# ── 3\. Node \(nvm\).*?(?=^# ── 4\.)",
               "step4": r"^# ── 4\. sf CLI.*?(?=^# ── 5\.)"}[name]
    m = re.search(pattern, text, re.M | re.S)
    if not m:
        raise AssertionError(f"{name} not found in update-toolchain.sh")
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
        """A Node install: bin/node and bin/npm stubs, and lib/node_modules holding npm and globals_
        (with sf's bin entry when it holds the sf CLI). The npm stub takes its global prefix from
        the first `node` on PATH, as npm does (dirname(dirname(process.execPath))); the node stub
        reports where it really lives, so a shim that execs it reports the managed prefix."""
        executable(prefix / "bin" / "node",
                   f'[ "$1" = --version ] && echo "{version}" && exit 0\n'
                   '[ "$1" = __prefix__ ] && echo "${0%/bin/node}" && exit 0\nexit 0\n')
        executable(prefix / "bin" / "npm", r'''p="$(node __prefix__)"
echo "npm $* | prefix=$p" >> "$FAKE_CALLS"
case "$1" in
  install) shift; for a in "$@"; do
             case "$a" in -*) continue ;; @*@*|[!@]*@*) n="${a%@*}" ;; *) n="$a" ;; esac
             [ "$n" = "${FAKE_DROP-}" ] && continue   # npm "succeeds" without installing it
             mkdir -p "$p/lib/node_modules/$n"
             if [ "$n" = @salesforce/cli ]; then
               printf '#!/bin/sh\n%s' "$FAKE_SF" > "$p/bin/sf"; chmod +x "$p/bin/sf"
             fi; done ;;
  link) d="$(pwd -P)"; ln -s "$d" "$p/lib/node_modules/${d##*/}" ;;   # from a project's directory
  prefix) echo "$p" ;;
  --version) echo 11.0.0 ;;
esac
exit 0
''')
        for name in ("npm", *globals_):
            (prefix / "lib" / "node_modules" / name).mkdir(parents=True, exist_ok=True)
        if SF in globals_:
            executable(prefix / "bin" / "sf", FAKE_SF)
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
        """Steps 3 and 4 as the script runs them, with a marker between them."""
        prelude = ('set -euo pipefail\nNODE_LINE=26\nSTEP_FAILED=()\nNOTICES=()\n'
                   'log() { printf "LOG %s\\n" "$*"; }\nwarn() { printf "WARN %s\\n" "$*"; }\n'
                   'die() { printf "DIE %s\\n" "$*"; exit 1; }\n'
                   'fail_later() { warn "$*"; STEP_FAILED+=("$*"); }\n'
                   'notice_later() { printf "NOTICE %s\\n" "$*"; NOTICES+=("$*"); }\n' + block("finish_run"))
        if earlier:
            prelude += 'fail_later "EARLIER: step 2 failed"\nnotice_later "EARLIER: a step-1 notice"\n'
        after = ('\necho "NODE=$(command -v node) $(node --version)"\n'
                 'echo "NEW_NODE=$NEW_NODE"\necho "FAILED=${#STEP_FAILED[@]}"\n')
        script = prelude + block("step3") + "echo STEP_4_REACHED\n" + block("step4") + after
        proc = self.sh(script, *path_dirs, env_extra=env_extra)
        self.assertEqual(proc.returncode, expect_exit, proc.stdout + proc.stderr)
        return proc.stdout, self.calls.read_text().splitlines()

    def sh(self, script, *path_dirs, env_extra=None):
        """Run bash in the sandbox: its HOME and NVM_DIR, and PATH = path_dirs + the tool links."""
        dirs = [str(d) for d in path_dirs] + [str(self.tools)]
        self.assertFalse(SYSTEM_BINS & set(dirs), "a system bin dir could expose a real node or sf")
        env = {"PATH": os.pathsep.join(dirs), "HOME": str(self.home), "NVM_DIR": str(self.nvm_dir),
               "FAKE_CALLS": str(self.calls), "FAKE_DIST": str(self.dist), "FAKE_REMOTE": NEW,
               "FAKE_SF": FAKE_SF, **(env_extra or {})}
        return subprocess.run([BASH, "-c", script], env=env, capture_output=True, text=True, timeout=60)

    def nvm_calls(self, calls):
        return [c.split(" | ")[0] for c in calls if c.startswith("nvm ") and not c.startswith("nvm install-latest-npm")]

    def new_shell_node(self):
        """What a new shell outside the repo gets from nvm's `default` (`nvm version default`)."""
        return self.sh(f'. "{self.nvm_dir}/nvm.sh"; nvm version default').stdout.strip()

    def vbin(self, version):
        return self.nvm_dir / "versions" / "node" / version / "bin"

    def lines(self, out, prefix, *needles):
        return [ln for ln in out.splitlines() if ln.startswith(prefix) and all(n in ln for n in needles)]

    def listing(self, out):
        """The listing notice and the command lines printed under it."""
        lines = out.splitlines()
        i = next((i for i, ln in enumerate(lines) if ln.startswith("NOTICE") and LISTED in ln), None)
        if i is None:
            return None, []
        cmds = []
        for ln in lines[i + 1:]:
            if not ln.startswith("  "):
                break
            cmds.append(ln.strip())
        return lines[i], cmds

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
                self.assertIn(SF, self.globals_of(self.vbin(NEW).parent), "step 4 put sf under the new Node")
                self.assertEqual(self.globals_of(self.managed), [],
                                 "nothing installed into the managed Node, not even --latest-npm's npm")
                for c in calls:
                    if c.startswith(("npm install", "nvm install-latest-npm")):
                        self.assertIn(str(self.vbin(NEW).parent), c, "npm runs under nvm's new Node")
                self.assertIn("FAILED=0", out)

    def test_only_node_is_installed_and_no_global_is_moved(self):
        self.installed(OLD, globals_=(SF, "typescript"))
        self.default("26.14.0")
        out, calls = self.run_step(self.local_bin, self.vbin(OLD))
        self.assertEqual(self.nvm_calls(calls), ["nvm install 26 --latest-npm", f"nvm alias default {NEW}"],
                         "install, then the alias once sf runs: no other nvm command")
        self.assertEqual(self.globals_of(self.vbin(NEW).parent), [SF, "npm"], "only what step 4 installs")
        self.assertEqual(self.globals_of(self.vbin(OLD).parent), [SF, "npm", "typescript"], "the old Node untouched")
        self.assertFalse(re.search(PROMISES, out.lower()), out)

    def test_default_moves_to_the_new_exact_version_only_after_sf_runs_under_it(self):
        self.installed(OLD)
        self.default("26.14.0")
        out, calls = self.run_step(self.local_bin, self.vbin(OLD))
        self.assertEqual(self.alias(), NEW)
        sf_install = next(i for i, c in enumerate(calls) if c.startswith(f"npm install -g {SF}"))
        alias = next(i for i, c in enumerate(calls) if c.startswith(f"nvm alias default {NEW}"))
        self.assertLess(sf_install, alias, "sf under the new Node first; the alias after")
        self.assertIn("FAILED=0", out)

    def test_without_a_working_sf_the_default_stays_on_the_old_node(self):
        # sf's install "succeeds" without sf arriving. Whatever the alias said, it was pinned to the
        # old exact version before the install, and stays there.
        for label, value in (("exact", "26.14.0"), ("a floating major", "26"), ("no default", None)):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD)
                if value:
                    self.default(value)
                out, calls = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_DROP": SF})
                self.assertIn(self.alias(), ("26.14.0", OLD), "an exact old version, as written or as pinned")
                self.assertEqual(self.new_shell_node(), OLD, "new shells keep the Node they had")
                self.assertFalse([c for c in calls if c.startswith(f"nvm alias default {NEW}")], calls)
                self.assertIn("FAILED=1", out)
                failure = self.lines(out, "WARN", "Node:", "default")[-1]
                self.assertIn("sf CLI doesn't run", failure)
                self.assertFalse(re.search(PROMISES, failure.lower()), failure)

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
                self.assertIn("FAILED=0", out)

    def test_an_already_current_node_leaves_the_alias_alone(self):
        for value in ("26.15.1", NEW):
            with self.subTest(value):
                self.setUp()
                self.installed(NEW)
                self.default(value)
                out, calls = self.run_step(self.local_bin, self.vbin(NEW))
                self.assertEqual(self.alias(), value, "an exact default on the current version is kept as written")
                self.assertFalse([c for c in calls if c.startswith("nvm alias")], calls)
                self.assertIn(f"NODE={self.vbin(NEW)}/node {NEW}", out)
                self.assertIn("FAILED=0", out)

    def test_the_default_is_pinned_to_the_old_node_before_nvm_install(self):
        # A floating, missing or uninstalled default would resolve to the new Node the moment
        # `nvm install` creates it, before sf is under it. So it is pinned to the exact old version
        # first, and a run stopped part-way leaves new shells on it; the next run moves it.
        for label, value in (("a floating major", "26"), ("no default", None),
                             ("a default naming an uninstalled version", "26.9.9")):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD)
                if value:
                    self.default(value)
                out, calls = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_INTERRUPT": "1"},
                                           expect_exit=130)
                nvm_calls = self.nvm_calls(calls)
                self.assertLess(nvm_calls.index(f"nvm alias default {OLD}"), nvm_calls.index("nvm install 26 --latest-npm"))
                self.assertEqual(self.alias(), OLD)
                self.assertEqual(self.new_shell_node(), OLD, "new shells keep the Node they had")
                out, _ = self.run_step(self.local_bin, self.vbin(OLD))
                self.assertEqual(self.alias(), NEW)
                self.assertIn("FAILED=0", out)

    def test_a_default_that_resolves_to_system_is_never_written(self):
        # `system` directly, or through another alias; with a system Node on PATH or none (real
        # nvm: `nvm version default` then says N/A, but nvm_resolve_alias still says `system`);
        # with sf working under the new Node or not. Decided once, on what `default` resolves to.
        for label, chain in (("system", {"default": "system"}), ("an alias chain", {"default": "mine", "mine": "system"})):
            for shim in (True, False):
                for sf_ok in (True, False):
                    with self.subTest(label, system_node=shim, sf=sf_ok):
                        self.setUp()
                        self.installed(OLD, globals_=(SF, "typescript"))
                        (self.nvm_dir / "alias").mkdir(exist_ok=True)
                        for name, target in chain.items():
                            (self.nvm_dir / "alias" / name).write_text(target + "\n")
                        path = ([self.local_bin] if shim else []) + [self.vbin(OLD)]
                        out, calls = self.run_step(*path, env_extra={} if sf_ok else {"FAKE_DROP": SF})
                        self.assertFalse([c for c in calls if c.startswith("nvm alias")], calls)
                        self.assertEqual(self.alias(), chain["default"])
                        self.assertTrue(self.lines(out, "NOTICE", "'system'"), out)
                        notice, _ = self.listing(out)
                        self.assertIn("typescript", notice or "", "the listing runs under `system` too")

    def test_a_failed_pin_says_so_and_stops_before_installing(self):
        self.installed(OLD)
        self.default("26")
        out, calls = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_ALIAS_FAIL": "1"},
                                   expect_exit=1, earlier=True)
        self.assertFalse([c for c in calls if c.startswith("nvm install")], calls)
        self.assertEqual(self.alias(), "26")
        failure = self.lines(out, "WARN", "Node:")[0]
        self.assertIn("still '26'", failure)
        self.assertNotIn(f"names {OLD}", failure, "the pin didn't happen: don't say it did")
        self.assertFalse(re.search(PROMISES, failure.lower()), failure)
        self.assertGreaterEqual(out.count("EARLIER: step 2 failed"), 2, "repeated by the end of run")
        self.assertIn("2 step(s) failed", out)

    def test_a_failed_nvm_install_ends_the_run_through_its_usual_end(self):
        # Under `set -e` a failed `nvm install` would exit on the spot: steps 1-2's failures and
        # notices, and the alias just pinned, would go unmentioned.
        self.installed(OLD)
        self.default("26")
        out, _ = self.run_step(self.local_bin, self.vbin(OLD), env_extra={"FAKE_INSTALL_FAIL": "1"},
                               expect_exit=1, earlier=True)
        self.assertNotIn("STEP_4_REACHED", out)
        self.assertEqual(self.alias(), OLD)
        failure = self.lines(out, "WARN", "Node:")[0]
        self.assertIn(f"names {OLD}", failure, "the pin is mentioned")
        self.assertFalse(re.search(PROMISES, failure.lower()), failure)
        self.assertGreaterEqual(out.count("EARLIER: step 2 failed"), 2)
        self.assertGreaterEqual(out.count("EARLIER: a step-1 notice"), 2)
        self.assertIn("2 step(s) failed", out)

    def test_a_failure_with_no_alias_says_none(self):
        # A first install after which nvm reports no Node, and so no alias (nvm sets one only on
        # success). It ends through the run's usual end too, repeating steps 1-2's failures.
        out, _ = self.run_step(self.local_bin, env_extra={"FAKE_INSTALL_NOTHING": "1"}, expect_exit=1, earlier=True)
        self.assertIsNone(self.alias())
        self.assertNotIn("STEP_4_REACHED", out)
        failure = self.lines(out, "WARN", "Node:")[0]
        self.assertIn("alias is none", failure)
        self.assertGreaterEqual(out.count("EARLIER: step 2 failed"), 2)
        self.assertIn("2 step(s) failed", out)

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
                failure = self.lines(out, "WARN", "v0.0.1")[0]
                self.assertIn(f"{self.vbin(NEW)}/node", failure, "the path that runs")
                self.assertFalse([c for c in calls if c.startswith("npm install -g @")], calls)
                if old:
                    self.assertEqual(self.alias(), "26.14.0")

    def test_other_globals_are_listed_by_kind_each_with_its_own_command(self):
        # The workstation case: `default` names an old Node with globals, and the new version was
        # installed before the run, empty. A registry package, an `npm link`ed project, a link
        # whose project is gone, and a name with a quote in it; npm and corepack aren't listed.
        project = self.tmp / "projects" / "my-tool"
        project.mkdir(parents=True)
        old = self.installed(OLD, globals_=(SF, "typescript", "corepack"))
        mods = old / "lib" / "node_modules"
        (mods / "my-tool").symlink_to(project)
        (mods / "gone-tool").symlink_to(self.tmp / "deleted-project")
        (mods / "@scope").mkdir()
        (mods / "@scope" / "it's").symlink_to(self.tmp / "also-deleted")
        self.installed(NEW, globals_=())
        self.default("26.14.0")
        out, _ = self.run_step(self.local_bin, self.vbin(OLD))
        self.assertIn("FAILED=0", out, "a listing, never a failure")
        self.assertEqual(self.alias(), NEW, "sf now runs under the new Node")
        notice, cmds = self.listing(out)
        self.assertTrue(notice, out)
        self.assertIn(f"of {OLD} that {NEW} lacks", notice)
        self.assertRegex(notice, r"From the registry: typescript\.")
        self.assertRegex(notice, r"Linked \(npm link\)[^.]*: my-tool\.")
        self.assertRegex(notice, r"Dangling \(npm link to a path that is gone\): gone-tool, @scope/it's\.")
        self.assertNotIn(SF, notice, "step 4 put sf under the new Node")
        self.assertNotRegex(notice, r"\bnpm\b,|corepack")
        self.assertNotIn("npm install -g my-tool", out)
        self.assertNotIn("npm install -g gone-tool", out)
        self.assertFalse(re.search(PROMISES, notice.lower()), notice)
        # Each printed command works as printed, from a shell where the managed `node` is first.
        install = re.search(r"(\(PATH=.*npm install -g <name>\))", notice).group(1).replace("<name>", "typescript")
        link = next(c for c in cmds if "npm link" in c)
        self.assertIn(f"cd '{project.resolve()}'", link)
        rms = [c for c in cmds if c.startswith("rm ")]
        self.assertEqual(len(rms), 2, cmds)
        for cmd in (install, link, *rms):
            proc = self.sh(cmd, self.local_bin)
            self.assertEqual(proc.returncode, 0, cmd + proc.stdout + proc.stderr)
        new = self.vbin(NEW).parent / "lib" / "node_modules"
        self.assertTrue((new / "typescript").is_dir())
        self.assertEqual((new / "my-tool").resolve(), project.resolve())
        self.assertFalse((mods / "gone-tool").is_symlink() or (mods / "@scope" / "it's").is_symlink(), "each rm removed its link")
        self.assertTrue(project.is_dir(), "rm touches only the dangling links")
        self.assertEqual(self.globals_of(self.managed), [])

    def test_the_listing_compares_the_old_default_and_only_what_the_new_one_lacks(self):
        # The version `default` named before the run, whichever it is; nothing when that is the new
        # version. Other installed versions stay quiet.
        for label, others, default, new_has, expect in (
                ("the default names an even older version", {"v26.10.0": ("typescript",), OLD: ("eslint",)}, "v26.10.0", (SF,), "typescript"),
                ("the default names a newer major", {"v27.1.0": (SF, "typescript")}, "v27.1.0", (SF,), "typescript"),
                ("the default is already the new version", {OLD: ("typescript",)}, NEW, (SF,), None),
                ("the new one has them all", {OLD: (SF, "typescript")}, OLD, (SF, "typescript"), None),
                ("some missing", {OLD: (SF, "typescript", "eslint")}, OLD, (SF, "eslint"), "typescript")):
            with self.subTest(label):
                self.setUp()
                for version, globals_ in others.items():
                    self.installed(version, globals_=globals_)
                self.installed(NEW, globals_=new_has)
                self.default(default)
                out, _ = self.run_step(self.local_bin, self.vbin(default))
                self.assertIn("FAILED=0", out)
                notice, _ = self.listing(out)
                if expect is None:
                    self.assertIsNone(notice, out)
                else:
                    self.assertIn(f"of {default} that {NEW} lacks", notice, "names the compared version")
                    self.assertRegex(notice, rf"From the registry: {expect}\.")

    def test_a_listing_that_hits_an_odd_entry_never_fails_the_run(self):
        # A link to a file (not a project directory) is a link whose target exists, so it is listed
        # as linked, with its own path, never as dangling with an `rm`; an unreadable scope is
        # skipped. Never a failure, and `default` still moves.
        old = self.installed(OLD)
        mods = old / "lib" / "node_modules"
        (self.tmp / "a-file").write_text("not a directory\n")
        (mods / "a-file-tool").symlink_to(self.tmp / "a-file")
        locked = mods / "@locked"
        locked.mkdir()
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o755)
        self.default(OLD)
        out, _ = self.run_step(self.local_bin, self.vbin(OLD))
        self.assertIn("FAILED=0", out)
        self.assertEqual(self.alias(), NEW)
        notice, cmds = self.listing(out)
        self.assertRegex(notice, r"Linked \(npm link\)[^.]*: a-file-tool\.")
        self.assertNotIn("Dangling", notice)
        self.assertEqual(cmds, [f"(cd '{mods / 'a-file-tool'}' && PATH='{self.vbin(NEW)}':\"$PATH\" npm link)"])
        self.assertNotIn("npm install -g a-file-tool", out)

    def test_the_old_nodes_npm_sf_comes_back_under_the_new_node_even_with_another_sf_on_path(self):
        # Another sf (standalone, Homebrew) on PATH too. When the old Node had the npm sf, step 4
        # installs it under the new Node and `default` moves only once that one runs; when it had
        # none, the other sf is the owner's, step 4 updates it, and `default` moves on it.
        for label, old_npm_sf, drop, moves in (("old Node had the npm sf", True, False, True),
                                               ("its install under the new Node fails", True, True, False),
                                               ("old Node had none", False, False, True)):
            with self.subTest(label):
                self.setUp()
                self.installed(OLD, globals_=(SF,) if old_npm_sf else ())
                other = executable(self.tmp / "standalone" / "bin" / "sf",
                                   'echo "sf $*" >> "$FAKE_CALLS"\n' + FAKE_SF)
                self.default("26.14.0")
                out, calls = self.run_step(self.local_bin, self.vbin(OLD), other.parent,
                                           env_extra={"FAKE_DROP": SF} if drop else {})
                npm_sf = [c for c in calls if c.startswith(f"npm install -g {SF}")]
                self.assertEqual(bool(npm_sf), old_npm_sf, calls)
                for c in npm_sf:
                    self.assertIn(f"prefix={self.vbin(NEW).parent}", c)
                self.assertEqual("sf update" in calls, not old_npm_sf, calls)
                if moves:
                    self.assertEqual(self.alias(), NEW)
                    self.assertIn("FAILED=0", out)
                else:
                    self.assertEqual(self.alias(), "26.14.0", "the other sf runs, but it isn't the one relied on")
                    failure = self.lines(out, "WARN", "Node:", "default")[-1]
                    self.assertIn(f"{self.vbin(NEW)}/sf", failure)

    def test_a_first_install_without_a_working_sf_names_nvms_own_alias(self):
        # No earlier nvm Node: there is no Node new shells "had" to keep.
        out, _ = self.run_step(self.local_bin, env_extra={"FAKE_DROP": SF})
        self.assertIn("FAILED=1", out)
        failure = self.lines(out, "WARN", "Node:", "default")[-1]
        self.assertIn("as nvm's first install set it", failure)
        self.assertNotIn("keep the Node they had", failure)

    def test_an_inherited_nvm_bin_is_not_left_stale(self):
        stale = {"NVM_BIN": str(self.tmp / "stale" / "bin"), "NVM_INC": str(self.tmp / "stale" / "inc")}
        out, calls = self.run_step(self.local_bin, env_extra=stale)
        install = next(c for c in calls if c.startswith("nvm install 26"))
        self.assertNotIn("stale", install, "nvm runs with NVM_BIN cleared or naming a real version")
        self.assertIn("FAILED=0", out)


if __name__ == "__main__":
    unittest.main()
