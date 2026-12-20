"""Offline fixtures for the Claude Code hooks in .claude/hooks/ and scripts/ai/gate_python.py.

Each hook runs as a subprocess with a JSON event on stdin, the way Claude Code calls it, against
throwaway git repositories. Stdlib only; no org, network or agent client required.
Run with: python tests/test_claude_hooks.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

# Run as if outside any git hook. A hook exports GIT_DIR and friends, which would aim every fixture
# and every script under test at this repository instead of a throwaway one; one fixture once wrote
# its identity into the developer's .git/config that way (todo 237).
# GIT_CONFIG* would inject config into every fixture, past GIT_CONFIG_GLOBAL/SYSTEM; the ceiling
# and discovery variables only narrow where git looks, so they stay.
for _var in [v for v in os.environ
             if v in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                      "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX",
                      "GIT_NAMESPACE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT")
             or v.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]:
    os.environ.pop(_var)

REPO = Path(__file__).resolve().parents[1]
GUARD = REPO / ".claude" / "hooks" / "pre_tool_guard.py"
STOP = REPO / ".claude" / "hooks" / "stop_gate.py"


def sh(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def run_hook(script, event, env=None):
    full_env = {k: v for k, v in os.environ.items()
                if k not in ("LOOP_ROLE", "LOOP_RUN_DIR", "LOOP_BASE", "RLM_GATE_PYTHON")}
    full_env.update(env or {})
    return subprocess.run([sys.executable, str(script)], input=json.dumps(event),
                          capture_output=True, text=True, env=full_env, timeout=120)


def make_repo(root):
    """A clone of a bare remote with main, a preview and a release line, a dev and a feature
    branch, all tracking origin. Branch names are placeholders: the guard matches `preview/*`
    and `release/*` by prefix, so no release number belongs here."""
    remote, work = root / "remote.git", root / "work"
    sh(root, "git", "init", "-q", "--bare", str(remote))
    sh(root, "git", "init", "-q", "-b", "main", str(work))
    for key, value in (("user.email", "t@example.com"), ("user.name", "t"),
                       ("commit.gpgsign", "false")):
        sh(work, "git", "config", key, value)
    sh(work, "git", "commit", "-q", "--allow-empty", "-m", "base")
    sh(work, "git", "remote", "add", "origin", str(remote))
    for branch in ("main", "preview/next", "release/next", "dev/next", "feature"):
        if branch != "main":  # main is checked out, and git won't force the current branch
            sh(work, "git", "branch", branch)
        sh(work, "git", "push", "-q", "-u", "origin", branch)
    sh(work, "git", "checkout", "-q", "feature")
    return work


class PushGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.work = make_repo(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def decision(self, command, branch="feature"):
        sh(self.work, "git", "checkout", "-q", branch)
        return verdict(self, run_hook(GUARD, {"tool_name": "Bash", "cwd": str(self.work),
                                               "tool_input": {"command": command}}))

    def test_protected_targets_are_denied_however_spelled(self):
        for command in ("git push origin main", "git push origin HEAD:main",
                        "git push origin feature:refs/heads/release/next",
                        "git push origin release/next", "git push origin HEAD:preview/next",
                        "git -C . push origin main", "FOO=1 git push origin main",
                        "cd . && git push origin main", "git status; git push origin release/next",
                        "git push -o ci.skip origin main", "git push --delete origin main",
                        "git push --mirror", "git push --all origin", "git push origin :",
                        "git push origin HEAD:heads/main", "git push origin HEAD:refs/heads/main",
                        "git push origin feature:heads/release/next", "git push origin :heads/main",
                        "env -i git push origin HEAD:main", "env -u HOME git push origin main",
                        "command git push origin main", "sudo -E git push origin main",
                        "time git push origin main", "nohup git push origin main &",
                        "nice -n 10 git push origin main", "git push \\\n  origin main",
                        "sudo -n git push origin main", "exec -a x git push origin main",
                        "timeout 60 git push origin main", "ionice -c3 git push origin main",
                        "true \\\\\ngit push origin main", "# note \\\ngit push origin main",
                        "git push \\\r\n  origin main", "sudo -u git git push origin main",
                        "! git push origin HEAD:main", "if git push origin main; then :; fi",
                        "while ! git push origin main; do sleep 1; done", "{ git push origin main; }",
                        "env -C /srv/git git push origin main", "env GIT_DIR=x git push origin feature",
                        "git push -fo ci.skip origin main",
                        "cat > x.md <<'EOF'\nnotes\nEOF\ngit push origin main"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")

    def test_bare_push_follows_the_current_branch_and_upstream(self):
        self.assertEqual(self.decision("git push", branch="main"), "deny")
        self.assertEqual(self.decision("git push", branch="release/next"), "deny")
        self.assertEqual(self.decision("git push", branch="preview/next"), "deny")
        self.assertEqual(self.decision("git push origin HEAD", branch="release/next"), "deny")
        self.assertEqual(self.decision("git push", branch="feature"), "allow")
        # A dev/ branch is ordinary work; only main, preview/* and release/* are protected.
        self.assertEqual(self.decision("git push", branch="dev/next"), "allow")

    def test_a_tag_only_push_from_a_protected_branch_is_allowed(self):
        # `--tags` with no other refspec pushes only tags, whatever branch is checked out.
        for command in ("git push --tags origin", "git push origin --tags", "git push --tags",
                        "git -c push.default=matching push --tags"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="main"), "allow")
        sh(self.work, "git", "config", "remote.origin.push", "HEAD:refs/heads/main")
        try:
            self.assertEqual(self.decision("git push --tags origin"), "allow")
        finally:
            sh(self.work, "git", "config", "--unset", "remote.origin.push")
        # A branch named alongside --tags is still checked.
        self.assertEqual(self.decision("git push --tags origin main"), "deny")
        self.assertEqual(self.decision("git push --tags origin HEAD", branch="main"), "deny")
        self.assertEqual(self.decision("git push --follow-tags", branch="main"), "deny")
        # The last of --tags / --no-tags wins, as in git.
        self.assertEqual(self.decision("git push --tags --no-tags origin", branch="main"), "deny")
        self.assertEqual(self.decision("git push --tags --no-ta origin", branch="main"), "deny")
        self.assertEqual(self.decision("git push --no-tags --tags origin", branch="main"), "allow")
        # After `--`, every word is the repository or a refspec, as in git.
        self.assertEqual(self.decision("git push -- --tags main"), "deny")
        self.assertEqual(self.decision("git push -- --mirror main"), "deny")
        self.assertEqual(self.decision("git push -- origin main"), "deny")
        self.assertEqual(self.decision("git push -- origin feature"), "allow")

    def main_clone(self):
        """A second clone of this fixture's remote, checked out on main."""
        on_main = Path(self.tmp.name) / "on-main"
        if not on_main.exists():
            sh(Path(self.tmp.name), "git", "clone", "-q", "-b", "main",
               str(Path(self.tmp.name) / "remote.git"), str(on_main))
        return on_main

    def artifacts_clone(self):
        """A clone, on main, of a remote whose URL names the private artifacts repo."""
        root = Path(self.tmp.name)
        remote = root / "gh" / "bgaldino" / "rlm-base-artifacts.git"
        clone = root / "artifacts"
        if not clone.exists():
            remote.parent.mkdir(parents=True)
            sh(root, "git", "init", "-q", "--bare", str(remote))
            sh(root, "git", "init", "-q", "-b", "main", str(clone))
            for key, value in (("user.email", "t@example.com"), ("user.name", "t"),
                               ("commit.gpgsign", "false")):
                sh(clone, "git", "config", key, value)
            sh(clone, "git", "commit", "-q", "--allow-empty", "-m", "base")
            sh(clone, "git", "remote", "add", "origin", str(remote))
            sh(clone, "git", "push", "-q", "-u", "origin", "main")
            # What the guard matches is the push URL: GitHub host and repository path. The
            # guard only reads it; nothing in these tests pushes.
            sh(clone, "git", "config", "remote.origin.pushurl",
               "git@github.com:bgaldino/rlm-base-artifacts.git")
        return clone

    def test_the_artifacts_repo_takes_direct_pushes_to_main(self):
        art = self.artifacts_clone()
        for command in (f"git -C {art} push", f"git -C {art} push origin main",
                        f"cd {art} && git push", f"cd {art} && git add -A && git push -q 2>&1"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")
        # A force push there still asks; this repository's main is still refused.
        self.assertEqual(self.decision(f"git -C {art} push -f origin main"), "ask")
        # GitHub names are case-insensitive, so a differently cased URL is still the repo.
        self.assertEqual(self.decision(f"git -C {art} -c remote.origin.pushurl=https://github.com/"
                                       "BGaldino/RLM-Base-Artifacts.git push origin main"), "allow")
        # The same repository path on another host, or as a local path, is not the repo.
        for url in ("https://example.com/bgaldino/rlm-base-artifacts.git",
                    "git@example.com:bgaldino/rlm-base-artifacts.git",
                    str(Path(self.tmp.name) / "gh" / "bgaldino" / "rlm-base-artifacts.git"),
                    "https://github.com.evil.example/bgaldino/rlm-base-artifacts.git"):
            with self.subTest(url=url):
                self.assertEqual(self.decision(f"git -C {art} -c remote.origin.pushurl={url} "
                                               "push origin main"), "deny")
        # So does deleting a protected-looking branch there.
        for command in (f"git -C {art} push origin :release/foo",
                        f"git -C {art} push --delete origin release/foo",
                        f"git -C {art} push -d origin main",
                        f"git -C {art} push --delete origin heads/main",
                        f"git -C {art} push origin :refs/heads/release/x"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "ask")
        self.assertEqual(self.decision(f"git -C {art} push origin :scratch"), "allow")
        self.assertEqual(self.decision(f"git -C {art} push --delete --no-delete origin main"),
                         "allow")
        self.assertEqual(self.decision(f"cd {art} && git push && cd {self.work} && git push "
                                       "origin main"), "deny")
        # A second change of directory makes where a push runs unresolvable, so it's refused,
        # even from a feature checkout and even if the second target looks harmless.
        on_main = self.main_clone()
        for command in (f"cd {art} && cd {on_main} && git push", f"cd {art} && pushd {on_main} "
                        "&& git push", f"cd {art} && cd . && git push",
                        f"cd -- {on_main} && git push", f"cd -P {on_main} && git push",
                        f"cd {on_main}; git push", f"true && cd {on_main} && git push",
                        f"pushd {on_main} && git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        self.assertEqual(self.decision(f"cd {art} && cd . && git status"), "allow")
        # A heredoc body that mentions cd is data, not a change of directory.
        self.assertEqual(self.decision("git commit -q -F - <<'EOF'\nfix: cd a && cd b\nEOF\n"
                                       "git push -q origin feature"), "allow")
        for command in (f"cd -- {art} && git push", f"cd -P {art} && git push",
                        f"cd -L -- {art} && git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="main"), "allow")
        self.assertEqual(self.decision("git push origin main"), "deny")

    def test_the_exemption_needs_every_push_url_to_be_the_artifacts_repo(self):
        art = self.artifacts_clone()
        remote = Path(self.tmp.name) / "gh" / "bgaldino" / "rlm-base-artifacts.git"
        here = Path(self.tmp.name) / "remote.git"
        # A second push URL that is another repository: git pushes to both, so no exemption.
        self.assertEqual(self.decision(f"git -C {art} -c remote.origin.pushurl={remote} "
                                       f"-c remote.origin.pushurl={here} push origin main"),
                         "deny")
        # A raw URL or path is never exempt, whatever insteadOf would rewrite it to.
        self.assertEqual(self.decision(f"git -C {art} push {remote} main"), "deny")
        self.assertEqual(self.decision(f"git -c url.{here}.insteadOf={remote} push {remote} "
                                       "main:main"), "deny")

    def test_a_leading_cd_is_followed_only_when_the_rest_depends_on_it(self):
        art = self.artifacts_clone()
        # If the cd fails, `;` and `||` still run the push here, on main.
        for command in (f"cd {art}; git push", f"cd {art} || git push", f"cd {art} && x; git push",
                        f"cd {art} && x\ngit push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="main"), "deny")
        # A target the guard can't resolve as the shell would also checks the starting
        # directory; so does a separator hidden behind an escaped quote.
        for command in ("cd - && git push", 'cd "$PWD" && git push', "cd `pwd` && git push",
                        "cd /nonexistent && git push",
                        f"cd {art} && echo \\' ; git push \\'"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="main"), "deny")
        self.assertEqual(self.decision(f"cd {art} && git push", branch="main"), "allow")
        self.assertEqual(self.decision(f"(cd {art} && git push)", branch="main"), "allow")
        # A push after a newline runs in either directory, so both are checked: allowed when
        # both are safe, and a newline straight after `&&` continues the list.
        for command in (f"cd {art} && git commit -q -F - <<'EOF'\nmsg\nEOF\ngit push",
                        f"cd {art} &&\n  git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")
        self.assertEqual(self.decision(f"cd {art} &&\n  git push", branch="main"), "allow")
        # After the subshell's `)`, commands run back in the starting directory.
        for command in (f"(cd {art} && true) && git push", f"(cd {art} && (true)) && git push",
                        f"(cd {art} && echo '(') && git push",
                        f"(cd {art} && git push) && git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="main"), "deny")
        # Only a push after the `)` runs back here; a redirection or a pipe to tail doesn't.
        for command in (f"(cd {art} && git push) 2>&1", f"(cd {art} && git push) 2>&1 | tail -1"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="main"), "allow")
        on_main = self.main_clone()
        # A target the shell resolves and the guard can't (a variable) is refused outright: it
        # could be any directory, not just the starting one.
        self.assertEqual(self.decision(f"ON_MAIN={on_main} && cd \"$ON_MAIN\" && git push"), "deny")
        self.assertEqual(self.decision("cd \"$MAIN_CHECKOUT\" && git push"), "deny")
        # A tilde target is refused: quoted it's a literal directory, unquoted it's $HOME.
        tilde = self.work / "~"
        if not tilde.exists():
            sh(self.work, "git", "clone", "-q", "-b", "main",
               str(Path(self.tmp.name) / "remote.git"), str(tilde))
        # A continuation inside a word is deleted by bash, so `c\⏎d` is a cd.
        art = self.artifacts_clone()
        self.assertEqual(self.decision(f"cd {art} && c\\\nd {on_main} && git push"), "deny")
        # Only a plain literal path is followed; anything the shell might expand is refused.
        for name in ("x!", "a b", "a=b"):
            (self.work / name).mkdir(exist_ok=True)
        for command in ("cd x! && git push", "cd 'a b' && git push", "cd a=b && git push",
                        f"cd \\{on_main.name} && git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        # A glob or brace target is refused: quoted it's literal, unquoted the shell expands it.
        (self.work / "[x]").mkdir(exist_ok=True)
        for command in ("cd [x] && git push", "cd '[x]' && git push", "cd *x* && git push",
                        "cd {a,b} && git push", "cd ?x? && git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        for command in ("cd '~' && git push", "cd \\~ && git push", "cd ~ && git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        # `link/..` is where you started under bash's default `cd -L`, not the link's parent.
        art = self.artifacts_clone()
        (art / "sub").mkdir(exist_ok=True)
        link = self.work / "link-into-artifacts"
        if not link.exists():
            link.symlink_to(art / "sub")
        for command in (f"cd {link.name}/.. && git push", f"cd -L {link.name}/.. && git push",
                        f"cd -P {link.name}/.. && git push", f"cd -LP {link.name}/.. && git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="main"), "deny")
        self.assertEqual(self.decision(f"cd -PL {link.name}/.. && git status", branch="main"),
                         "allow")
        # Without an explicit -L, `..` is refused: the shell may be in physical mode.
        art_link = art / "link-into-main"
        if not art_link.exists():
            art_link.symlink_to(self.main_clone())
        self.assertEqual(self.decision(f"git -C {art} status && cd {art_link.name}/.. && git push"),
                         "deny")
        self.assertEqual(self.decision(f"cd -L {art}/{art_link.name}/.. && git push"), "allow")
        self.assertEqual(self.decision(f"cd {art}/{art_link.name}/.. && git push"), "deny")
        # A redirection's operand named cd is not a change of directory.
        for command in ("cat < cd && git push origin feature", "grep x < cd && git push origin feature",
                        "cat <<< cd && git push origin feature",
                        "git add cd-notes.md && git push origin feature"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")
        # Any other standalone cd word counts, wherever it sits, so a prefix can't hide it; a cd
        # that is only data is refused too, which errs toward refusing.
        for command in (f"time cd {on_main} && git push", f"command -p cd {on_main} && git push",
                        f"{{fd}}>/tmp/log cd {on_main} && git push", f"exec cd {on_main} && git push",
                        "echo cd && git push origin feature"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        self.assertEqual(self.decision(f"builtin cd {on_main} ; git push"), "deny")
        # A descriptor-prefixed redirection before the cd doesn't hide it.
        for command in (f"2>/tmp/x cd {on_main} && git push", f"2> /tmp/x cd {on_main} && git push",
                        f"0</dev/null cd {on_main} && git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        self.assertEqual(self.decision(f"cd {art} && git add cd-notes.md && git commit -m "
                                       f"'a\nb' && git push", branch="main"), "allow")
        self.assertEqual(self.decision(f"cd '{art}' && git push 2>&1 | tail -1", branch="main"),
                         "allow")

    def test_a_quote_spanning_lines_does_not_hide_a_push(self):
        # The usual agent commit: a multi-line message, then a push, in one command.
        for command in ('git commit -m "title\n\nbody" && git push origin main',
                        "git commit -m \"$(cat <<'EOF'\nmsg\nEOF\n)\" && git push origin HEAD:main",
                        'echo "a\nb" ; git push origin HEAD:main'):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        art = self.artifacts_clone()
        for command in (f'cd {art} && git commit -m "t\n\nb" && git push --force',
                        f'cd {art} && git commit -m "t\n\nb" && git push origin --delete main'):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "ask")
        self.assertEqual(self.decision('git commit -m "a\nb" && git push origin feature'), "allow")
        self.assertEqual(self.decision("git commit -q -F - <<'EOF'\nfix: x\n\nbody\nEOF\n"
                                       "git push -q origin feature 2>&1 | tail -1"), "allow")

    def test_redirections_are_not_push_arguments(self):
        for command in ("git push 2>&1 | tail -1", "git push >/tmp/push.log",
                        "git push &>> log", "git push 1>&2 2> /dev/null", "git push < /dev/null",
                        "git push -q 2>&1"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="main"), "deny")
        self.assertEqual(self.decision(">/tmp/push.log git push origin HEAD:main"), "deny")
        self.assertEqual(self.decision('git commit -m "a > b" && git push origin main'), "deny")
        self.assertEqual(self.decision("git push origin feature 2>&1 | tail -1"), "allow")
        self.assertEqual(self.decision("git push 2>&1"), "allow")

    def test_config_location_overrides_are_refused(self):
        for command in ("HOME=/tmp/elsewhere git push origin",
                        "env HOME=/tmp/elsewhere git push origin feature",
                        "XDG_CONFIG_HOME=/tmp/x git push origin feature"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        self.assertEqual(self.decision("HOME=/tmp/elsewhere git status"), "allow")

    def test_a_branch_tracking_main_cannot_bare_push(self):
        # `git switch -c work origin/main` tracks main. Plain git refuses a bare push from it,
        # but `-c push.default=upstream` would send it to main, so the guard refuses both.
        sh(self.work, "git", "branch", "-f", "--track", "tracks-main", "origin/main")
        for command in ("git push", "git -c push.default=upstream push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch="tracks-main"), "deny")
        self.assertEqual(self.decision("git push -u origin tracks-main:tracks-main",
                                       branch="tracks-main"), "allow")

    def test_force_push_to_a_feature_branch_asks(self):
        for command in ("git push --force origin feature", "git push -f",
                        "git push --force-with-lease origin feature", "git push origin +feature",
                        "git push -uf origin feature", "git push -fu origin feature",
                        "git push --force-with-lease=feature origin feature",
                        "git push -fo ci.skip origin feature"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "ask")

    def test_ordinary_commands_are_allowed(self):
        for command in ("git push origin feature", "git push -u origin feature",
                        "git log main", "git pushx origin main",
                        "git -c user.name=x push origin feature", "sudo ls", "time make",
                        "git push --follow-tags origin feature",
                        "command -v git", "git push -oforce origin feature",
                        "timeout 60 git fetch origin", "git push -o ci.skip origin feature",
                        "git push --no-force origin feature", "git push --push-option=x origin feature",
                        "git push --dry-run origin feature",
                        "cat > x.md <<'EOF'\ngit push origin main\nEOF",
                        "cat <<-EOF > x.md\n\tgit push origin main\n\tEOF",
                        "grep -c x <<< 'git push origin main'"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")

    def test_a_wrapper_that_changes_directory_is_resolved_there(self):
        # From the feature checkout, `env -C <a checkout on main> git push` pushes main.
        other = Path(self.tmp.name) / "on-main"
        if not other.exists():
            sh(Path(self.tmp.name), "git", "clone", "-q", "-b", "main",
               str(Path(self.tmp.name) / "remote.git"), str(other))
        for command in (f"env -C {other} git push", f"env --chdir={other} git push",
                        f"sudo -D {other} git push", f"env --chd={other} git push",
                        f"env --c {other} git push", f"sudo --chd {other} git push",
                        f"timeout 60 env -C {other} git push",
                        f"nice -n 5 sudo -D {other} git push", f"env -C{other} git push",
                        f"sudo -D{other} git push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        self.assertEqual(self.decision(f"env -C {other} git status"), "allow")

    def test_configured_push_refspecs_are_resolved(self):
        # `git -c remote.origin.push=HEAD:main push origin` really pushes to main; the guard
        # used to resolve it with separate git calls that never saw the `-c`.
        for command in ("git -c remote.origin.push=HEAD:main push origin",
                        "git -c remote.origin.push=HEAD:main push",
                        "git -c remote.origin.push=refs/heads/feature:refs/heads/release/next "
                        "push origin",
                        "git -c remote.origin.push=HEAD:main push --recurse-submodules check "
                        "origin",
                        "git -c remote.origin.push=HEAD:main push --receive git-receive-pack "
                        "origin",
                        "git -c remote.origin.push=HEAD:main push --recurse check origin",
                        "git -c remote.origin.push=HEAD:main push --push-opt x origin",
                        "git push --mir", "git push --bra origin",
                        "git -c push.default=matching push",
                        "git -c push.default=Matching push origin",
                        "/usr/lib/git-core/git-push origin HEAD:main", "git-push origin main",
                        "env -i git-push origin main"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        sh(self.work, "git", "config", "remote.origin.push", "HEAD:refs/heads/main")
        try:
            self.assertEqual(self.decision("git push origin"), "deny")
            self.assertEqual(self.decision("git push"), "deny")
            self.assertEqual(self.decision("git push origin feature"), "allow")  # explicit wins
        finally:
            sh(self.work, "git", "config", "--unset", "remote.origin.push")

    def test_aliases_that_push_are_resolved(self):
        sh(self.work, "git", "config", "alias.p", "push")
        sh(self.work, "git", "config", "alias.ship", "!git push origin HEAD:main")
        sh(self.work, "git", "config", "alias.lg", "log --oneline")
        # An alias may start with global options, or name another alias.
        sh(self.work, "git", "config", "alias.cp", "-c remote.origin.push=HEAD:main push")
        sh(self.work, "git", "config", "alias.pf", "p -f")
        sh(self.work, "git", "config", "alias.loop", "loop")
        # A shell alias whose push is inside a string another shell runs.
        sh(self.work, "git", "config", "alias.ship2", "!sh -c 'git push origin HEAD:main'")
        try:
            self.assertEqual(self.decision("git p origin HEAD:main"), "deny")
            self.assertEqual(self.decision("git ship"), "deny")
            self.assertEqual(self.decision("git ship2"), "deny")
            # A shell alias inherits the command's `-c` options: its git may be an alias too.
            sh(self.work, "git", "config", "alias.viaq", "!git q origin main")
            self.assertEqual(self.decision("git -c alias.q=push viaq"), "deny")
            sh(self.work, "git", "config", "--unset", "alias.viaq")
            # An alias is still looked up beside a `case` that isn't a statement.
            self.assertEqual(self.decision("echo case; git p origin main"), "deny")
            self.assertEqual(self.decision("git cp origin"), "deny")
            self.assertEqual(self.decision("git pf origin HEAD:main"), "deny")
            # An alias that pushes is refused wherever it points: spell it `git push`.
            self.assertEqual(self.decision("git pf origin feature"), "deny")
            self.assertEqual(self.decision("git p origin feature"), "deny")
            self.assertEqual(self.decision("git -c alias.q=push q origin feature"), "deny")
            self.assertEqual(self.decision("git -c 'alias.q=!git push' q origin feature"), "deny")
            self.assertEqual(self.decision("env -i git p origin feature"), "deny")
            self.assertEqual(self.decision("git loop"), "allow")
            self.assertEqual(self.decision("git lg"), "allow")
            self.assertEqual(self.decision("git -c alias.q=status q"), "allow")
            # A built-in is never an alias, even where git's configuration can't be resolved.
            self.assertEqual(
                self.decision("cd . && git merge-tree --write-tree HEAD HEAD | head -1"), "allow")
            self.assertEqual(self.decision("cd . && git zz HEAD | head -1"), "deny")
        finally:
            for name in ("p", "ship", "ship2", "lg", "cp", "pf", "loop"):
                sh(self.work, "git", "config", "--unset", f"alias.{name}")

    def test_spellings_outside_the_accepted_form_are_refused_by_design(self):
        # The guard accepts one push shape (pre_tool_guard.ACCEPTED). Each spelling below was
        # allowed, or asked, under the old denylist; it is now refused whatever it targets, and
        # the comment names the accepted spelling.
        art = self.artifacts_clone()
        for command in (
                "git push --dry origin feature",  # options in full: --dry-run
                "git push --forc origin feature",  # --force
                "git push --force-w origin feature",  # --force-with-lease
                "git push --ta origin",  # --tags
                f"git -C {art} push --del origin main",  # --delete
                "git push --push-option x origin feature",  # --push-option=x or -o x
                "git push --repo=origin feature",  # a positional remote
                "env -u HOME git push origin feature",  # no wrapper: git push …
                f"env -C {art} git push",  # git -C <dir> push
                "sudo git push origin feature", "time git push origin feature",
                "FOO=1 git push origin feature",  # no assignment before git
                "/usr/bin/git push origin feature",  # `git` itself, from PATH
                "echo git push origin main",  # a push mentioned as words is refused
                "git --git-dir=.git push origin feature",  # only -C and -c
                "git push origin ~/feature", "git push origin \"$BRANCH\"",  # literal refspecs
                "git push origin 'feat*'", "git -C ~ push origin feature",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        # A subcommand that is no alias at all is just a git command that fails: allowed.
        self.assertEqual(self.decision("git p origin feature"), "allow")

    def test_the_ordinary_workflows_stay_allowed(self):
        art = self.artifacts_clone()
        for command, branch in (
                ("git push -q origin feature 2>&1 | tail -1", "feature"),
                ("git push -u origin feature", "feature"),
                ("git add -A && git commit -q -F - <<'EOF'\nfix: push the fix\n\nbody: git push "
                 "origin main\nEOF\ngit push -q origin feature 2>&1 | tail -1", "feature"),
                ("git commit -m \"$(cat <<'EOF'\nfix: a (push) guard\n\nEOF\n)\" && "
                 "git push origin feature", "feature"),
                (f"git -C {art} push", "main"),
                (f"cd {art} && git add -A && git commit -q -m 'claim: x' && git push", "main"),
                (f"(cd {art} && git add -A && git commit -q -m x && git push -q) 2>&1 | tail -2",
                 "main"),
                ("gh pr create --title 'git push guard' --body \"$(cat <<'EOF'\nrun git push "
                 "origin main\nEOF\n)\"", "main"),
                ("docker push example/image", "main"),
                ("git log --oneline -3 && git status -sb", "main"),
        ):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command, branch=branch), "allow")

    def test_a_push_inside_a_substitution_or_computed_subcommand_is_refused(self):
        for command in ('git commit -m "$(git push origin feature)"',
                        "echo `git push origin feature`", "x=$(git push origin feature)",
                        "cat <<EOF\n$(git push origin main)\nEOF",
                        "git $'\\x70ush' origin main", "git $SUB origin main",
                        "git pu?h origin main", 'git "$(echo push)" origin main',
                        "X=push; git $X origin main",
                        "git send-pack origin main", "git subtree push --prefix=x origin main",
                        "git-send-pack origin main", "git lfs push origin main",
                        # A substitution inside `${…}`, and an unterminated heredoc's last line.
                        "echo ${x:-$(git push origin main)}", "echo ${a:-${b:-`git push`}}",
                        "cat <<EOF\n$(git push origin main)",
                        # A program the shell computes may be git.
                        "$(which git) push origin main", '"$GIT" push origin main'):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        self.assertEqual(self.decision("docker push $IMAGE && echo ${HOME:-x}"), "allow")
        # Quoted digits before `>` are an argument, not a descriptor.
        self.assertEqual(self.decision('git push origin feature "2">/dev/null'), "allow")
        self.assertEqual(self.decision('git push origin feature "1">/dev/null', branch="main"),
                         "allow")
        # A quoted heredoc's body is data, even when it has a substitution in it.
        self.assertEqual(self.decision("cat <<'EOF'\n$(git push origin main)\nEOF"), "allow")
        self.assertEqual(self.decision("cat <<EOF\n\\$(git push origin main)\nEOF"), "allow")

    def test_an_unparsable_command_that_mentions_a_push_is_refused(self):
        self.assertEqual(self.decision("git push origin feature 'unterminated"), "deny")
        self.assertEqual(self.decision("echo 'unterminated"), "allow")

    def test_syntax_the_lexer_does_not_read_is_refused_when_it_spells_a_push(self):
        on_main = self.main_clone()
        for command in ("{git,push} origin main", "command {git,push} origin main",
                        "git -c {x.y=1,push} origin main", "git -C {.,push} origin main",
                        "echo `echo \\`git push origin main\\``",
                        "echo ${x:-'}'}; git push origin main; echo \\'",
                        "g''it push origin main; echo ${x:-'}'}",
                        f"$'cd' {on_main} && git push", f"{{cd,}} {on_main} && git push",
                        "git $'\\x70ush' origin main", "=git push origin main"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        # The same syntax with no push in it is not the guard's business.
        for command in ("cp a{,.bak} /tmp/x", "printf $'a\\tb'", "echo ${x:-'}'}"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")

    def test_backtick_escapes_case_arms_and_brace_alternatives_are_read_as_bash_does(self):
        for command in (
                # bash removes one backslash layer in a backtick body before parsing it, so
                # `g\\` + newline + `it` is a continued `git`.
                "echo `g\\\\\nit push origin main`", 'echo "`g\\\\\nit push origin main`"',
                # A `case` arm's `)` is not the end of the substitution.
                'echo "$(case x in x) git push origin main;; esac)"',
                "if true; then case x in x) git push origin main;; esac; fi",
                # Wherever `case` sits, since too many words make the next one a command.
                'echo "$(time -p case x in x) git push origin main;; esac)"',
                'echo "$(time -- case x in x) git push origin main;; esac)"',
                'echo "$(coproc case x in x) git push origin main;; esac)"',
                'echo "$(coproc c case x in x) git push origin main;; esac)"',
                'echo "$(repeat 1 case x in x) git push origin main;; esac)"',
                'echo "$(function f case x in x) git push origin main;; esac; f)"',
                'echo "$(case x\nin x) git push origin main;; esac)"',
                # A command the lexer can't read that names git and expands something may be
                # computing git's subcommand.
                "case a in a) ;; esac; P=pu; git ${P}sh origin main",
                "echo $'x'; git $(echo pu)$(echo sh) origin main",
                "case a in a) ;; esac; P=pu; g''it ${P}sh origin main",
                "case a in a) ;; esac; P=pu; {g,}it ${P}sh origin main",
                "case a in a) ;; esac; P=pu; $'\\x67it' ${P}sh origin main",
                "case a in a) ;; esac; P=pu; /usr/bin/git ${P}sh origin main",
                # … with git continued across a backslash-newline, or picked by a pattern.
                "echo $'x'; P=pu; g\\\nit ${P}sh origin main",
                "P=pu; g?t ${P}sh origin main; echo $'x'",
                "P=pu; /usr/bin/[g]it ${P}sh origin main; echo $'x'",
                # bash ends a `$'…'` fragment at its first NUL.
                "P=pu; $'git\\0suffix' ${P}sh origin main",
                "P=pu; $'git\\x0suffix' ${P}sh origin main",
                # Characters spelled by number are not decoded: bash wraps `\\547` to `g`.
                "$'\\547it' $'\\560ush' origin main",
                "$'g\\Uffffffffit' $'\\560ush' origin main",
                "P=pu; $'git\\c@suffix' ${P}sh origin main",
                # A backslash-newline after `$` still starts a command substitution.
                'echo "$\\\n(git push origin main)"',
                "$\\\n(printf git) push origin main",
                'echo ${x:-$\\\n(git push origin main)}',
                'echo "${x:-$\\\n(git push origin main)}"',
                # A `<<` in `((…))` is a shift, not a heredoc that hides the next line.
                "((1 << 1))\ngit push origin main",
                "echo $[1 << 1]\ngit push origin main",
                "a[1<<2]=x\ngit push origin main",
                # … and a `<<` with no closing line is not taken for a heredoc at all.
                "let x=1<<2\ngit push origin main",
                # A computed word in a companion may be an option that writes a file.
                "git log -1 feature '--format=ref: refs/heads/main' "
                "--$(echo output=.git/HEAD) && git push",
                # … also after a `-m` that takes no value, and `--output` shortened.
                "git log -m $(echo --output=.git/HEAD) && git push",
                "git log -1 '--format=ref: refs/heads/main' --out=.git/HEAD && git push",
                # A file redirection on a group is written before the group's push runs.
                "(echo '[remote \"origin\"]'; echo 'push=HEAD:main'; git push origin) "
                "> .git/config",
                # zsh's `case word { … }` form.
                'echo "$(case x { x) git push origin main;; })"',
                # Any git in a command it can't read, since its subcommand can't be checked.
                "case a in a) ;; esac; git -c help.autocorrect=immediate psuh origin main",
                # Too many brace expansions beside a git spelled as a glob or an expansion.
                "echo {a..z}{a..z} >/dev/null; /opt/homebrew/bin/g?t push origin main",
                "echo {a..z}{a..z} >/dev/null; /opt/homebrew/bin/g?t p?sh origin main",
                "echo {a..z}{a..z} >/dev/null; $(printf '\\x67it') push origin main",
                # A globbed subcommand or git-* program, read in full.
                "echo case; git pus? origin main",
                "/opt/homebrew/opt/git/libexec/git-core/git-pus? origin main",
                # `#` after `(` or `|` is a zsh pattern character, not a comment.
                "[[ a != (x|#) ]] && git push origin main",
                # An unquoted `case` word beside git, wherever it sits, by design.
                "git log --grep case --oneline -1",
                'echo "$(case x in x) git push origin main ;; esac>&2)"',
                'echo "$(case x in x) git push origin main ;; es\\\nac)"',
                # `#` after any operator is a zsh pattern character.
                "[[ a != (x)# ]] && git push origin main",
                "[[ a != <-># ]] && git push origin main",
                # `\u` and `\U` take 1-4 and 1-8 hex digits.
                "$'\\u67it' $'\\u70ush' origin main",
                "$'\\U67it' $'\\U70ush' origin main",
                # A program the shell picks by pattern.
                "/opt/homebrew/opt/git/libexec/git-core/g*-push origin main",
                "/opt/homebrew/opt/git/libexec/git-core/[g]it-push origin main",
                # Beside a push, only companions: no config, file write, export or branch change.
                "printf '[alias]\\n\\tp = push\\n' >> .git/config; git p origin main",
                "export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.p GIT_CONFIG_VALUE_0=push; git p origin main",
                "/opt/homebrew/opt/git/libexec/git-core/git-config remote.origin.push "
                "refs/heads/feature:refs/heads/main && git push origin feature",
                "git checkout -b x && git push -u origin x",
                "echo x > cd && git push origin feature",
                # Config the same command changes first isn't what the guard reads.
                "git config alias.p2 push && git p2 origin main",
                # A risky command gets no exemption, through any path, wrapper or git option.
                "git -C . checkout main && git -C . push origin HEAD",
                "git -C . config remote.origin.push HEAD:main && git -C . push origin",
                "git -C . config alias.p push && git p origin main",
                "git --no-pager config alias.p push && git p origin main",
                "git config alias.p push && command git p origin main",
                "git config alias.p push && /usr/bin/git p origin main",
                "git config alias.p push && env git p origin main",
                "git push origin feature && python3 scripts/ai/pr_gate.py --base origin/main",
                "git log --output=.git/config -1 && git push origin feature",
                # A program picked by pattern behind a wrapper's options.
                "timeout 30 /opt/homebrew/opt/git/libexec/git-core/git-pus? origin HEAD:main",
                "git config remote.origin.push refs/heads/feature:refs/heads/main && git push origin feature",
                "git config remote.origin.mirror true && git push origin feature",
                "git branch -u origin/main && git push",
                # Each alternative counts: `git {pu,zz}sh main` is `git push zzsh main`.
                "git {pu,zz}sh main", "git {p..p}ush origin main"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        for command in ("echo `date`", 'echo "`git rev-parse HEAD`"', "case x in x) echo hi;; esac",
                        # A quoted `case` is a word; an unquoted one beside git is refused.
                        'git log --grep "case" --oneline -1',
                        # Too many brace expansions to list is only a worry next to git.
                        "printf %s {a..z}{a..z}",
                        # A `case` that is a redirection's target is not a word.
                        "echo x > case && git status",
                        "git config --get user.name && git status",
                        # A git-* pattern that can't name a pushing program.
                        "git add docs/git-*.md",
                        # git's own command after its options, with no push, is no risk.
                        "git -C . checkout -b x && npm test",
                        # Companions beside a push: `-C`, `/dev/null`, `gh pr`.
                        "git -C . add -A && git -C . commit -q -m x && git -C . push origin feature",
                        "git commit -q -m x > /dev/null && git push origin feature",
                        "git push origin feature 2>/dev/null && gh pr view --json url",
                        # A path that only contains the letters doesn't name git.
                        "V=/Users/me/GitHub/repo/.venv/bin/python; $V probe.py | grep x; echo =====",
                        "echo $'\\t' && mkdir -p a/{b,c}/{d,e}/{f,g}/{h,i}/{j,k}/{l,m}/{n,o}/{p,q}/{r,s}"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")

    def test_heredocs_and_cd_words_the_guard_cannot_decode_are_refused(self):
        art = self.artifacts_clone()
        for command in ('cat <<"E\\$OF"\nbody\nE$OF\ngit push origin main',
                        "cat <<E\\\nOF\nbody\nEOF\ngit push origin main",
                        "cat <<EOF\nE\\\nOF\ngit push origin main\nEOF",
                        "cat <<EOF\nx\\\n$(git push origin main)\nEOF"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        # A computed word in the leading cd makes its directory unknown.
        self.assertEqual(self.decision(f"cd -L$(printf P) {art} && git push origin main",
                                       branch="feature"), "deny")
        # The plain delimiters agents write still work, with continued lines in quoted bodies.
        for command in ("cat <<'EOF'\nline \\\nEOF\ngit push origin feature",
                        'cat <<"EOF"\nbody\nEOF\ngit push origin feature',
                        "cat <<EOF > x.md\nbody\nEOF"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")

    def test_git_options_and_autocorrect_cannot_hide_the_subcommand(self):
        for command in ("git -c alias.p=push --shallow-file status p origin main",
                        "git -c alias.p=push --attr-source HEAD p origin main",
                        "git --frobnicate p origin main",
                        "git -c help.autocorrect=immediate psuh origin main"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        self.assertEqual(self.decision("git --no-pager log -1"), "allow")
        self.assertEqual(self.decision("git -c help.autocorrect=show psuh"), "allow")

    def test_a_push_word_in_a_read_only_git_command_is_data(self):
        for command in ("git grep -n push -- .claude", "git log -S push --oneline",
                        "git help push", "git commit -m push", "git --no-pager log -S push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")
        # Commands that can run their arguments still count.
        for command in ("git submodule foreach git push origin main",
                        "git bisect run git push origin main"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")

    def test_configuration_that_adds_destinations_is_resolved(self):
        for command in ("git -c remote.origin.mirror=true push origin",
                        "git -c remote.origin.push=refs/heads/feature:refs/heads/main push "
                        "origin feature",
                        "git -c remote.origin.push=refs/heads/*:refs/heads/release/* push "
                        "origin next",
                        "git -c push.default=upstream -c branch.feature.merge=refs/heads/main "
                        "push origin feature",
                        "git -c push.default=upstream -c branch.feature.remote=origin "
                        "-c branch.feature.merge=refs/heads/release/x push"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        # A mapping for another source leaves an explicit branch alone.
        self.assertEqual(self.decision("git -c remote.origin.push=refs/heads/other:refs/heads/main "
                                       "push origin feature"), "allow")
        # Under --delete git deletes the branch as named; a mapping for its source doesn't apply.
        self.assertEqual(self.decision("git -c remote.origin.push=feature:main "
                                       "push --delete origin feature"), "allow")
        self.assertEqual(self.decision("git -c remote.origin.push=feature:main "
                                       "push origin feature"), "deny")

    def test_pushes_that_cannot_be_resolved_are_refused(self):
        for command in ("GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.push "
                        "GIT_CONFIG_VALUE_0=HEAD:main git push origin",
                        "git --config-env=remote.origin.push=TARGET push origin",
                        "git push origin 'refs/heads/*:refs/heads/*'"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")


class SfdmuGuard(unittest.TestCase):
    def decision(self, tool, tool_input):
        return verdict(self, run_hook(GUARD, {"tool_name": tool, "tool_input": tool_input,
                                               "cwd": str(REPO)}))

    def edit(self, old, new, path="datasets/sfdmu/qb/en-US/qb-pricing/export.json"):
        return self.decision("Edit", {"file_path": str(REPO / path), "old_string": old,
                                      "new_string": new})

    def test_adding_delete_old_data_asks(self):
        self.assertEqual(self.edit('"operation": "Upsert"',
                                   '"operation": "Upsert", "deleteOldData": true'), "ask")

    def test_flipping_upsert_to_insert_asks(self):
        self.assertEqual(self.edit('"operation": "Upsert"', '"operation": "Insert"'), "ask")

    def test_a_new_insert_object_or_a_non_dataset_file_is_allowed(self):
        self.assertEqual(self.edit('"objects": [', '"objects": [{"operation": "Insert"},'),
                         "allow")
        self.assertEqual(self.edit('"operation": "Upsert"', '"operation": "Insert"',
                                   path="docs/example.json"), "allow")

    def test_write_compares_against_the_file_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "datasets" / "plan" / "export.json"
            path.parent.mkdir(parents=True)
            path.write_text('{"operation": "Upsert", "deleteOldData": true}')
            same = {"file_path": str(path), "content": path.read_text()}
            self.assertEqual(self.decision("Write", same), "allow")
            path.write_text('{"operation": "Upsert"}')
            self.assertEqual(self.decision("Write", same), "ask")

    def test_multi_edit_is_checked(self):
        edits = [{"old_string": "a", "new_string": "b"},
                 {"old_string": '"x": 1', "new_string": '"deleteOldData": true'}]
        self.assertEqual(self.decision("MultiEdit", {
            "file_path": str(REPO / "datasets/plan/export.json"), "edits": edits}), "ask")

    @staticmethod
    def plan(*objects, sets=False):
        """An SFDMU plan; each object is (sObject, operation, deleteOldData)."""
        listed = [{"query": f"SELECT Id FROM {name}", "operation": op,
                   **({"deleteOldData": True} if delete else {})}
                  for name, op, delete in objects]
        body = {"objectSets": [{"objects": listed}]} if sets else {"objects": listed}
        return json.dumps(body, indent=2)

    def write(self, before, after):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "datasets" / "plan" / "export.json"
            path.parent.mkdir(parents=True)
            path.write_text(before)
            return self.decision("Write", {"file_path": str(path), "content": after})

    def test_moving_delete_old_data_to_another_object_asks(self):
        # Same count of `"deleteOldData": true` before and after: the old aggregate allowed it.
        self.assertEqual(self.write(self.plan(("Account", "Upsert", True), ("Product2", "Upsert", False)),
                                    self.plan(("Account", "Upsert", False), ("Product2", "Upsert", True))),
                         "ask")

    def test_swapping_upsert_and_insert_between_objects_asks(self):
        self.assertEqual(self.write(self.plan(("Account", "Upsert", False), ("Product2", "Insert", False)),
                                    self.plan(("Account", "Insert", False), ("Product2", "Upsert", False))),
                         "ask")

    def test_object_sets_are_compared_object_by_object(self):
        self.assertEqual(self.write(self.plan(("Account", "Upsert", False), sets=True),
                                    self.plan(("Account", "Upsert", True), sets=True)), "ask")

    def test_reordering_or_making_an_object_safer_is_allowed(self):
        before = self.plan(("Account", "Upsert", True), ("Product2", "Insert", False))
        self.assertEqual(self.write(before, self.plan(("Product2", "Insert", False),
                                                      ("Account", "Upsert", True))), "allow")
        self.assertEqual(self.write(before, self.plan(("Account", "Upsert", False),
                                                      ("Product2", "Upsert", False))), "allow")

    def test_edits_are_replayed_against_the_whole_plan(self):
        # One MultiEdit moves deleteOldData from Account to Product2.
        before = self.plan(("Account", "Upsert", True), ("Product2", "Upsert", False))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "datasets" / "plan" / "export.json"
            path.parent.mkdir(parents=True)
            path.write_text(before)
            edits = [{"old_string": '"operation": "Upsert",\n      "deleteOldData": true',
                      "new_string": '"operation": "Upsert"'},
                     {"old_string": 'FROM Product2",\n      "operation": "Upsert"',
                      "new_string": 'FROM Product2",\n      "operation": "Upsert",\n'
                                    '      "deleteOldData": true'}]
            for edit in edits:
                self.assertIn(edit["old_string"], before)
            self.assertEqual(self.decision("MultiEdit", {"file_path": str(path),
                                                         "edits": edits}), "ask")


def _guard_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("pre_tool_guard_under_test", GUARD)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    return guard


def verdict(case, proc, judged=True):
    """allow, ask or deny, from a PreToolUse hook run: exit 2 denies, JSON on stdout asks. A
    guard error also asks (main() fails closed), so unless `judged` is False an ask that says
    the guard could not judge the call fails the test instead of passing as a verdict."""
    if proc.returncode == 2:
        return "deny"
    case.assertEqual(proc.returncode, 0, proc.stderr)
    if proc.stdout.strip():
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        if judged:
            case.assertNotIn("could not judge", out["permissionDecisionReason"])
        return out["permissionDecision"]
    return "allow"


def _outside_any_repo(case, path):
    """Skip when `path` sits inside a git work tree (a $TMPDIR inside a checkout), since the
    case needs a folder no repository contains."""
    for d in (Path(path), *Path(path).parents):
        if (d / ".git").exists():
            case.skipTest(f"{path} is inside a git work tree ({d})")


class ArtifactsPlacement(unittest.TestCase):
    """Rule 4: the private tree's top level is closed, its archive and tooling ask, and a
    misnamed, misplaced or missing tree is refused. Judged on the path as spelled. Table cases
    run in-process; the hook's own protocol (exit codes, stdin) is exercised by run_write."""

    @classmethod
    def setUpClass(cls):
        cls.guard = _guard_module()
        cls.guard.stop_file = lambda cwd: None  # loop-agent stop files are KillSwitch's subject

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / ".git").mkdir()  # the public repository: misnamed folders here get committed
        self.tree = self.tmp / ".agents" / "artifacts"
        for d in ("topics/collections", "inbox", "todos/attachments", "archive/2026/x",
                  "verification", "tools", ".githooks", ".git/hooks"):
            (self.tree / d).mkdir(parents=True)  # .git: the private clone is a repo of its own

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_write(self, path, cwd=None, tool="Write", env=None):
        tool_input = {"file_path": path, "content": "x\n"}
        if tool == "Edit":
            tool_input = {"file_path": path, "old_string": "a", "new_string": "b"}
        return run_hook(GUARD, {"tool_name": tool, "tool_input": tool_input,
                                "cwd": str(cwd or self.tmp)}, env=env)

    def event(self, tool, tool_input, cwd=None, judged=True):
        """The decision for one event, through the hook process."""
        return verdict(self, run_hook(GUARD, {"tool_name": tool, "tool_input": tool_input,
                                              "cwd": str(cwd or self.tmp)}), judged)

    def decide(self, rel, tool="Write", cwd=None, raw=False):
        """The decision for `rel`, sent the way Claude Code sends it: absolute, `~` expanded and
        normalised (`backfillObservableInput`), unless `raw` sends the text as typed."""
        cwd = cwd or self.tmp
        path = rel if raw else os.path.normpath(os.path.join(str(cwd), os.path.expanduser(rel)))
        tool_input = {"file_path": path, "content": "x\n"}
        if tool == "Edit":
            tool_input = {"file_path": path, "old_string": "a", "new_string": "b"}
        return self.guard.decide({"tool_name": tool, "tool_input": tool_input,
                                  "cwd": str(cwd)})[0]

    def test_a_new_top_level_file_or_folder_is_denied(self):
        self.assertEqual(self.decide(".agents/artifacts/feature-gaps.md"), "deny")
        self.assertEqual(self.decide(str(self.tree / "new-topic" / "notes.md")), "deny")
        self.assertEqual(self.decide(".agents/artifacts/stray/.agents/artifacts/a.md"), "deny")
        proc = self.run_write(str(self.tree / "feature-gaps.md"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("an existing topics/<slug>/", proc.stderr)  # no invented topic
        self.assertIn("do not invent a topic", proc.stderr)

    def test_tier_paths_and_existing_folders_are_allowed(self):
        for rel in ("topics/collections/gaps.md", "inbox/2026-11-09-gaps.md",
                    "todos/attachments/358/evidence.md", "README.md", "MOVED.tsv",
                    "verification/344/ledger.md"):
            self.assertEqual(self.decide(f".agents/artifacts/{rel}"), "allow", rel)
        self.assertEqual(self.decide(".agents/artifacts/topics/collections/a.md", tool="Edit"),
                         "allow")

    def test_archive_writes_ask(self):
        self.assertEqual(self.decide(".agents/artifacts/archive/2026/x/HANDOFF.md"), "ask")

    def test_a_missing_archive_still_asks(self):
        # git keeps no empty folder, so a clone may have no archive/ yet.
        shutil.rmtree(self.tree / "archive")
        self.assertEqual(self.decide(".agents/artifacts/archive/2026/x/HANDOFF.md"), "ask")

    def test_writes_to_the_clones_own_tooling_ask(self):
        # Its git dir, the hooks it runs and the layout check they call back this rule up for
        # Bash writes; any of them can switch that off.
        for rel in (".git/hooks/pre-commit", ".git/config", ".githooks/pre-commit",
                    "tools/check_layout.py"):
            self.assertEqual(self.decide(f".agents/artifacts/{rel}"), "ask", rel)

    def test_a_case_variant_is_the_entry_only_where_the_disk_says_so(self):
        # Where the disk resolves ARCHIVE/ to archive/ it asks as archive/; on a case-sensitive
        # disk it would be a new top-level entry, and is refused like one.
        insensitive = (self.tree / "ARCHIVE").exists()
        for rel in ("ARCHIVE/2026/x/a.md", "Archive/new.md", "Tools/check_layout.py",
                    ".GIT/config", ".GitHooks/pre-commit"):
            self.assertEqual(self.decide(f".agents/artifacts/{rel}"),
                             "ask" if insensitive else "deny", rel)
        shutil.rmtree(self.tree / "archive")  # a variant of a missing entry is a new entry
        self.assertEqual(self.decide(".agents/artifacts/Archive/new.md"), "deny")

    def test_existing_entries_keep_their_names_on_a_case_sensitive_disk(self):
        # Folding is only for classifying an entry as tooling or archive: an existing README.md
        # or legacy folder is still itself, not a new `readme.md`.
        from unittest import mock
        (self.tree / "README.md").write_text("x")
        (self.tree / "MOVED.tsv").write_text("x")
        (self.tree / "Legacy-Notes").mkdir()

        def exact(path):  # lexists as a case-sensitive disk answers it
            path = Path(path)
            return path.parent.is_dir() and path.name in os.listdir(path.parent)

        with mock.patch.object(self.guard.os.path, "lexists", exact):
            for rel, expected in (("README.md", "allow"), ("MOVED.tsv", "allow"),
                                  ("Legacy-Notes/a.md", "allow"), ("legacy-notes/a.md", "deny"),
                                  ("ARCHIVE/a.md", "deny"), ("archive/2026/x/a.md", "ask")):
                self.assertEqual(self.decide(f".agents/artifacts/{rel}"), expected, rel)
        for rel in ("README.md", "MOVED.tsv", "Legacy-Notes/a.md"):  # and on this disk
            self.assertEqual(self.decide(f".agents/artifacts/{rel}"), "allow", rel)

    def test_sibling_and_variant_spellings_are_denied(self):
        for rel in (".agents/artifacts.old/notes.md", ".agents/artifacts-backup/notes.md",
                    ".agents/Artifacts/stray.md", ".Agents/artifacts/inbox/2026-11-09-a.md",
                    # A real tier behind the variant: on a case-insensitive disk only the
                    # spelling refuses it.
                    ".agents/Artifacts/inbox/2026-11-09-a.md",
                    # U+017F casefolds to "s": caught by casefold(), not by lower().
                    ".agents/artifactſ/newtop.md", ".agentſ/artifacts/newtop.md"):
            self.assertEqual(self.decide(rel), "deny", rel)
        proc = self.run_write(str(self.tmp / ".agents" / "artifacts.old" / "a.md"))
        self.assertIn("is not `.agents/artifacts` exactly", proc.stderr)

    def test_a_variant_folder_above_the_repository_is_not_judged(self):
        # Only pairs inside the work tree count: a checkout that happens to live under a folder
        # named like a sibling is judged by its own `.agents/artifacts`.
        _outside_any_repo(self, self.tmp.parent)
        outer = self.tmp / "scratch" / ".agents" / "artifacts.old" / "proj"
        (outer / ".git").mkdir(parents=True)
        (outer / ".agents" / "artifacts" / ".git").mkdir(parents=True)
        (outer / ".agents" / "artifacts" / "inbox").mkdir()
        shutil.rmtree(self.tmp / ".git")  # the fixture root must not be the repository here
        self.assertEqual(self.decide(str(outer / ".agents" / "artifacts" / "inbox" / "a.md")),
                         "allow")
        self.assertEqual(self.decide(str(outer / ".agents" / "artifacts" / "newtop.md")), "deny")

    def test_spelling_rules_apply_only_inside_a_git_work_tree(self):
        with tempfile.TemporaryDirectory() as scratch:
            _outside_any_repo(self, scratch)
            for rel in (".agents/artifacts.old/notes.md", ".agents/Artifacts/x.md",
                        ".agents/artifacts/x.md"):
                self.assertEqual(self.decide(rel, cwd=scratch), "allow", rel)

    def test_public_agents_files_are_untouched(self):
        self.assertEqual(self.decide(".agents/README.md"), "allow")
        self.assertEqual(self.decide(".agents/skills/x/SKILL.md"), "allow")
        self.assertEqual(self.decide("code/artifacts/new.md"), "allow")  # not under `.agents`

    def test_an_absent_clone_is_not_created_and_says_how_to_get_one(self):
        with tempfile.TemporaryDirectory() as other:
            (Path(other) / ".git").write_text("gitdir: elsewhere\n")  # a worktree's .git file
            proc = self.run_write(str(Path(other) / ".agents" / "artifacts" / "inbox" / "a.md"),
                                  cwd=other)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not cloned in this checkout", proc.stderr)
        self.assertIn("Maintainers clone it here", proc.stderr)
        self.assertIn("$TMPDIR", proc.stderr)

    def test_a_plain_repo_root_folder_is_not_the_clone(self):
        shutil.rmtree(self.tree / ".git")
        proc = self.run_write(str(self.tree / "inbox" / "a.md"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not the private clone (a git repository of its own)", proc.stderr)
        (self.tree / ".git").symlink_to(self.tmp / "nowhere")  # a dangling `.git` is no clone
        self.assertEqual(self.decide(str(self.tree / "inbox" / "a.md")), "deny")

    def test_a_tree_below_the_repository_root_is_not_the_clone(self):
        for nested in (self.tmp / "pub" / ".agents" / "artifacts",
                       self.tmp / "docs" / ".agents" / "artifacts"):
            (nested / "topics").mkdir(parents=True)
        (self.tmp / "docs" / ".agents" / "artifacts" / ".git").mkdir()  # even with its own repo
        for nested in ("pub", "docs"):
            proc = self.run_write(str(self.tmp / nested / ".agents" / "artifacts" / "topics" / "x.md"))
            self.assertEqual(proc.returncode, 2, nested)
            self.assertIn("below the repository root", proc.stderr)

    def test_a_tree_nested_inside_the_clone_is_just_a_folder_of_it(self):
        inner = self.tree / "topics" / "x" / ".agents" / "artifacts"
        (inner / ".git").mkdir(parents=True)
        # Outer rules: topics/ is a tier, so this is allowed; inner rules would call newtop.md a
        # new top-level entry.
        self.assertEqual(self.decide(".agents/artifacts/topics/x/.agents/artifacts/newtop.md"),
                         "allow")
        self.assertEqual(self.decide(".agents/artifacts/topics/collections/.agents/artifacts/a.md"),
                         "allow")

    def test_a_symlinked_clone_is_judged_where_it_is_spelled(self):
        # The clone linked to a folder of another name: judged by the path that spells it.
        store = self.tmp / "store" / "rlm-base-artifacts"
        store.parent.mkdir()
        shutil.move(str(self.tree), str(store))
        self.tree.symlink_to(store, target_is_directory=True)
        for path, expected in ((self.tree / "inbox" / "2026-11-10-a.md", "allow"),
                               (self.tree / "newtop.md", "deny"),
                               (self.tree / "archive" / "2026" / "x" / "a.md", "ask")):
            self.assertEqual(self.decide(str(path)), expected, path)

    def test_a_link_inside_the_clone_that_leads_out_of_it_asks(self):
        # The end state is judged: a write spelled inside the clone that a link lands in the
        # public checkout asks; a link that stays inside the clone changes nothing.
        public = self.tmp / "docs" / "analysis"
        public.mkdir(parents=True)
        (self.tree / "topics" / "shared").symlink_to(public, target_is_directory=True)
        (self.tree / "topics" / "alias").symlink_to(self.tree / "inbox", target_is_directory=True)
        for rel, expected in (("topics/shared/private-notes.md", "ask"),
                              ("topics/shared/new/x.md", "ask"),
                              ("topics/alias/2026-11-10-a.md", "allow"),
                              ("newtop.md", "deny")):
            self.assertEqual(self.decide(f".agents/artifacts/{rel}"), expected, rel)
        proc = self.run_write(str(self.tree / "topics" / "shared" / "x.md"))
        self.assertEqual(verdict(self, proc), "ask")
        self.assertIn("a link resolves it outside the private clone", proc.stdout)

    def test_a_relative_or_unnormalised_path_is_resolved_as_claude_code_would(self):
        for raw, expected in ((".agents/artifacts/inbox/a.md", "allow"),
                              (".agents/artifacts/newtop.md", "deny"),
                              (str(self.tmp / "lnk/../.agents/artifacts/newtop.md"), "deny"),
                              ("~/x.md", "allow")):
            self.assertEqual(self.decide(raw, raw=True), expected, raw)
        # A relative cwd is resolved too, rather than leaving the path relative (fail-open).
        self.assertEqual(self.guard.resolve_path("x/y.md", ""), os.path.abspath("x/y.md"))

    def test_the_depth_cap_asks_and_a_deep_scan_stays_fast(self):
        import time
        cap = self.guard.MAX_JUDGED_COMPONENTS
        self.assertEqual(self.decide("/".join(["a"] * (cap + 1)) + "/x.md"), "ask")
        # The worst case under the cap: a pair at every other part and no repository to stop
        # the scan early. The pair count leaves room for $TMPDIR's own depth.
        with tempfile.TemporaryDirectory() as scratch:
            _outside_any_repo(self, scratch)
            pairs = (cap - len(Path(scratch).parts) - 1) // 2
            deep = os.path.join(scratch, *([".agents", "artifacts.old"] * pairs), "x.md")
            start = time.monotonic()
            self.assertEqual(self.guard.artifacts_decision(deep, scratch)[0], "allow")
            self.assertLess(time.monotonic() - start, 1.0)

    def test_notebook_edits_get_the_same_rule(self):
        for name, expected in (("nb.ipynb", "deny"), ("inbox/nb.ipynb", "allow"),
                               ("archive/2026/x/nb.ipynb", "ask")):
            self.assertEqual(self.event("NotebookEdit", {"notebook_path": str(self.tree / name),
                                                         "new_source": "x"}), expected, name)

    def test_unusual_characters_are_judged_like_any_other(self):
        for name, expected in (("a\x00b.ipynb", "deny"), ("\udcff.md", "deny"),
                               ("topics/\udcff/x.md", "allow")):
            proc = self.run_write(str(self.tree) + "/" + name)
            self.assertEqual(verdict(self, proc), expected, name)
            self.assertNotIn("Traceback", proc.stderr, name)

    def test_an_unreadable_event_asks_instead_of_failing_open(self):
        for stdin in ("not json", "[1, 2]"):
            proc = subprocess.run([sys.executable, str(GUARD)], input=stdin, capture_output=True,
                                  text=True, timeout=60)
            self.assertIn('"ask"', proc.stdout, stdin)
        for tool in ("Write", "NotebookEdit"):  # tool_input not an object
            self.assertEqual(self.event(tool, "x", judged=False), "ask", tool)
        # Decoded as UTF-8 whatever the locale: a cp1252 pipe must not skip the rules. The raw
        # bytes matter (json.dumps would escape the character to ASCII).
        event = json.dumps({"tool_name": "Write", "cwd": str(self.tmp), "tool_input": {
            "file_path": str(self.tree / "newtop.md"), "content": "\u274c done"}},
            ensure_ascii=False).encode("utf-8")
        proc = subprocess.run([sys.executable, str(GUARD)], input=event, capture_output=True,
                              env={**os.environ, "PYTHONIOENCODING": "cp1252"}, timeout=60)
        self.assertEqual(proc.returncode, 2, proc.stderr)

    def test_an_error_inside_a_rule_asks(self):
        import contextlib
        import io
        from unittest import mock
        guard = _guard_module()

        def boom(*args, **kwargs):
            raise RuntimeError("boom")

        guard.decide = boom
        stdin = io.TextIOWrapper(io.BytesIO(b"{}"))
        with mock.patch.object(sys, "stdin", stdin), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(guard.main(), 0)
        self.assertIn('"ask"', out.getvalue())
        self.assertIn("RuntimeError", out.getvalue())

    def test_an_error_in_one_command_never_hides_a_later_push_deny(self):
        guard = _guard_module()
        guard.stop_file = lambda cwd: None
        real = guard.pushes

        def flaky(cmd, directory, depth=0):
            if cmd.words[0].text == "boom":
                raise RuntimeError("boom")
            return real(cmd, directory, depth)

        guard.pushes = flaky
        event = {"tool_name": "Bash", "cwd": str(self.tmp),
                 "tool_input": {"command": "boom && git push origin HEAD:main"}}
        self.assertEqual(guard.decide(event)[0], "deny")
        event["tool_input"]["command"] = "boom"
        self.assertEqual(guard.decide(event)[0], "ask")
        # A NUL in an argument fails the git call, not the scan.
        self.assertIsNone(guard.git(str(self.tmp), "config", "--get", "alias.a\x00b"))

    def test_only_sfdmu_plans_are_read(self):
        guard = _guard_module()
        guard.stop_file = lambda cwd: None

        def never(path):
            raise AssertionError(f"read {path}")

        guard.current_text = never
        event = {"tool_name": "Edit", "cwd": str(self.tmp),
                 "tool_input": {"file_path": str(self.tree / "inbox" / "a.md"),
                                "old_string": "a", "new_string": "b"}}
        self.assertEqual(guard.decide(event), ("allow", ""))

    def test_the_plan_reader_never_blocks_and_says_when_it_cannot_judge(self):
        datasets = self.tmp / "datasets" / "p"
        datasets.mkdir(parents=True)
        self.assertEqual(self.guard.current_text(str(datasets / "missing.json")), "")
        (datasets / "crlf.json").write_bytes(b"a\r\nb\rc\n")
        self.assertEqual(self.guard.current_text(str(datasets / "crlf.json")), "a\nb\nc\n")
        os.mkfifo(str(datasets / "fifo.json"))
        (datasets / "big.json").write_text("x" * (self.guard.MAX_PLAN_BYTES + 1))
        (datasets / "latin1.json").write_bytes(b"caf\xe9")
        import time
        start = time.monotonic()
        for name in ("fifo.json", "big.json", "latin1.json", "p\ud800.json", "a\x00b.json"):
            with self.assertRaises(self.guard.Unreadable, msg=name):
                self.guard.current_text(str(datasets / name))
        self.assertLess(time.monotonic() - start, 5.0)

    def test_a_plan_that_cannot_be_read_asks(self):
        plan = self.tmp / "datasets" / "sfdmu" / "big" / "export.json"
        plan.parent.mkdir(parents=True)
        pad = " " * self.guard.MAX_PLAN_BYTES
        plan.write_text('{"objects": [{"query": "SELECT Id FROM Account", '
                        '"operation": "Upsert"}]}' + pad)
        # Over the cap, the current plan is not compared as if it were empty: it asks.
        self.assertEqual(self.event("Write", {"file_path": str(plan), "content": (
            '{"objects": [{"query": "SELECT Id FROM Account", "operation": "Insert"}]}')}),
            "ask")
        # Nor is a result past the cap compared by the weaker snippet regex: a replay predicted
        # past it, or Write content past it in bytes (not characters), asks.
        plan.write_text('{"objects": [{"query": "SELECT Id FROM Account", '
                        '"operation": "Upsert"}]}')
        cap = self.guard.MAX_PLAN_BYTES
        for tool, tool_input in (
                ("Edit", {"old_string": " ", "new_string": " " * (cap // 4), "replace_all": True}),
                ("Write", {"content": "\u00e9" * (cap // 2 + 1)})):
            with self.assertRaises(self.guard.Unreadable, msg=tool):
                self.guard.text_change(tool, tool_input, str(plan))
            self.assertEqual(self.event(tool, {"file_path": str(plan), **tool_input}), "ask", tool)

    def test_a_placement_deny_stands_on_a_plan_path(self):
        plan = self.tmp / ".agents" / "artifacts.old" / "datasets" / "export.json"
        plan.parent.mkdir(parents=True)
        plan.write_text('{"objects": [{"query": "SELECT Id FROM Account", '
                        '"operation": "Upsert"}]}')
        self.assertEqual(self.event("Edit", {"file_path": str(plan), "old_string": '"Upsert"',
                                             "new_string": '"Insert"'}), "deny")

    def test_a_relative_plan_path_is_still_judged(self):
        plan = self.tmp / "datasets" / "sfdmu" / "p" / "export.json"
        plan.parent.mkdir(parents=True)
        plan.write_text('{"objects": [{"query": "SELECT Id FROM Account", '
                        '"operation": "Upsert"}]}')
        self.assertEqual(self.event("Edit", {"file_path": "export.json", "old_string": '"Upsert"',
                                             "new_string": '"Insert"'}, cwd=plan.parent), "ask")

    def test_a_crlf_plan_is_compared_as_claude_code_edits_it(self):
        # Claude Code matches edits against LF text; the plan on disk may be CRLF.
        plan = self.tmp / "datasets" / "sfdmu" / "p" / "export.json"
        plan.parent.mkdir(parents=True)
        plan.write_bytes(b'{"objects": [\r\n  {"query": "SELECT Id FROM Account",\r\n'
                         b'   "operation": "Upsert"}\r\n]}\r\n')
        self.assertEqual(self.event("Edit", {
            "file_path": str(plan),
            "old_string": '"SELECT Id FROM Account",\n   "operation": "Upsert"',
            "new_string": '"SELECT Id FROM Account",\n   "operation": "insert"'}), "ask")

    def test_malformed_input_after_placement_asks(self):
        plan = self.tree / "archive" / "2026" / "x" / "datasets" / "export.json"
        plan.parent.mkdir(parents=True)
        for tool, tool_input in (("MultiEdit", {"file_path": str(plan), "edits": [None]}),
                                 ("Edit", {"file_path": str(plan), "old_string": 5,
                                           "new_string": "x"})):
            proc = run_hook(GUARD, {"tool_name": tool, "cwd": str(self.tmp),
                                    "tool_input": tool_input})
            self.assertEqual(verdict(self, proc, judged=False), "ask", tool)  # main() fails closed

    def test_an_archived_plan_edit_gives_both_reasons(self):
        plan = self.tree / "archive" / "2026" / "x" / "datasets" / "export.json"
        plan.parent.mkdir(parents=True)
        plan.write_text('{"objects": [{"query": "SELECT Id FROM Account", '
                        '"operation": "Upsert"}]}')
        proc = run_hook(GUARD, {"tool_name": "Edit", "cwd": str(self.tmp),
                                "tool_input": {"file_path": str(plan), "old_string": '"Upsert"',
                                               "new_string": '"Insert"'}})
        self.assertIn("frozen history", proc.stdout)
        self.assertIn("Upsert to Insert", proc.stdout)


class KillSwitch(unittest.TestCase):
    def test_stop_file_refuses_loop_agents_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = make_repo(Path(tmp))
            (work / ".loop").mkdir()
            (work / ".loop" / "STOP").touch()
            event = {"tool_name": "Read", "tool_input": {"file_path": "x"}, "cwd": str(work)}
            self.assertEqual(run_hook(GUARD, event, {"LOOP_ROLE": "builder"}).returncode, 2)
            self.assertEqual(run_hook(GUARD, event).returncode, 0)

    def test_a_run_stop_file_refuses_only_that_run(self):
        # A remote cancel aimed at one run must not stop another run on the same workstation.
        with tempfile.TemporaryDirectory() as tmp:
            work = make_repo(Path(tmp))
            cancelled, other = work / ".loop" / "7", work / ".loop" / "8"
            cancelled.mkdir(parents=True)
            other.mkdir()
            (cancelled / "STOP").touch()
            event = {"tool_name": "Read", "tool_input": {"file_path": "x"}, "cwd": str(work)}
            hit = run_hook(GUARD, event, {"LOOP_ROLE": "builder", "LOOP_RUN_DIR": str(cancelled)})
            self.assertEqual(hit.returncode, 2)
            self.assertIn("this run's stop file", hit.stderr)
            self.assertEqual(run_hook(GUARD, event, {"LOOP_ROLE": "builder",
                                                     "LOOP_RUN_DIR": str(other)}).returncode, 0)
            self.assertEqual(run_hook(GUARD, event, {"LOOP_RUN_DIR": str(cancelled)}).returncode, 0)


FAKE_GATE = textwrap.dedent("""\
    import os, sys
    DEPS = {}
    CHECKS = []
    def have_module(name):
        return True
    if __name__ == "__main__":
        code = int(open(os.path.join(os.path.dirname(__file__), "exit_code")).read())
        print("[FAIL] fake_check" if code == 1 else "[PASS] fake_check")
        print("3 checks: 3 executed, 0 skipped, 0 blocked on a missing dependency.")
        sys.exit(code)
""")


class StopGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = make_repo(Path(self.tmp.name))
        ai = self.work / "scripts" / "ai"
        ai.mkdir(parents=True)
        shutil.copy(REPO / "scripts" / "ai" / "gate_python.py", ai)
        (ai / "pr_gate.py").write_text(FAKE_GATE)
        (self.work / "REVIEW.md").write_text(
            "# Review\n\n## The defect classes this repo actually produces\n\n"
            "**A partial failure hiding behind an aggregate.**\n\n## Next\n")
        sh(self.work, "git", "add", "-A")
        sh(self.work, "git", "commit", "-q", "-m", "fixture")
        sh(self.work, "git", "push", "-q", "origin", "feature")
        self.run_dir = Path(self.tmp.name) / "run"
        self.env = {"LOOP_ROLE": "builder", "LOOP_RUN_DIR": str(self.run_dir),
                    "LOOP_BASE": "origin/feature", "RLM_GATE_PYTHON": sys.executable}

    def gate_exits(self, code):
        (self.work / "scripts" / "ai" / "exit_code").write_text(str(code))

    def stop(self, env=None, session=None):
        event = {"hook_event_name": "Stop", "cwd": str(self.work)}
        if session:
            event["session_id"] = session
        return run_hook(STOP, event, dict(self.env, **(env or {})))

    def checks(self):
        return (self.run_dir / "checks.log").read_text().splitlines()

    def test_interactive_sessions_and_unchanged_checkouts_are_not_gated(self):
        self.gate_exits(1)  # the untracked exit_code file is itself a change
        self.assertEqual(self.stop({"LOOP_ROLE": ""}).returncode, 0)
        self.assertEqual(self.stop({"LOOP_ROLE": "spec-reviewer"}).returncode, 0)
        (self.work / "scripts" / "ai" / "exit_code").unlink()
        self.assertEqual(self.stop().returncode, 0)

    def test_a_branch_the_base_has_moved_past_is_not_gated(self):
        # The gate would fail if it ran; the branch has nothing of its own, so it mustn't.
        self.gate_exits(1)
        sh(self.work, "git", "add", "-A")
        sh(self.work, "git", "commit", "-q", "-m", "gate fails")
        sh(self.work, "git", "push", "-q", "origin", "feature")
        sh(self.work, "git", "checkout", "-q", "-b", "ahead")
        (self.work / "later.txt").write_text("base moved on\n")
        sh(self.work, "git", "add", "-A")
        sh(self.work, "git", "commit", "-q", "-m", "base moves")
        sh(self.work, "git", "push", "-q", "origin", "ahead:feature")
        sh(self.work, "git", "checkout", "-q", "feature")
        self.assertEqual(self.stop().returncode, 0)
        self.assertFalse((self.run_dir / "checks.log").exists())

    def test_a_failing_gate_blocks_with_its_output_and_the_defect_classes(self):
        self.gate_exits(1)
        proc = self.stop()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("[FAIL] fake_check", proc.stderr)
        self.assertIn("A partial failure hiding behind an aggregate", proc.stderr)
        self.assertTrue(self.checks()[0].startswith("blocked (3 checks:"))

    def test_a_passing_gate_allows_the_stop(self):
        self.gate_exits(0)
        self.assertEqual(self.stop().returncode, 0)
        self.assertTrue(self.checks()[0].startswith("pass"))

    def test_the_budget_lets_the_builder_stop_after_five_blocks(self):
        self.gate_exits(1)
        codes = [self.stop().returncode for _ in range(6)]
        self.assertEqual(codes, [2, 2, 2, 2, 2, 0])

    def test_setup_problems_block_once_and_do_not_spend_the_budget(self):
        self.gate_exits(1)
        missing = {"RLM_GATE_PYTHON": str(Path(self.tmp.name) / "no-python")}
        first, second = self.stop(missing), self.stop(missing)
        self.assertEqual((first.returncode, second.returncode), (2, 0))
        self.assertIn("setup problem", first.stderr)
        self.assertEqual([line.split()[0] for line in self.checks()], ["setup"])

    def test_a_gate_tool_error_is_a_setup_problem_not_a_pass(self):
        self.gate_exits(2)
        proc = self.stop()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("setup problem", proc.stderr)
        self.assertNotIn("pass", " ".join(self.checks()))

    def test_an_interpreter_below_the_matrix_minimum_is_a_setup_problem(self):
        self.gate_exits(0)
        gate = self.work / "scripts" / "ai" / "pr_gate.py"
        gate.write_text(FAKE_GATE.replace("CHECKS = []", "CHECKS = [{'min_python': (99, 0)}]"))
        proc = self.stop()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("needs 99.0+", proc.stderr)

    def test_the_kill_switch_lets_the_builder_stop(self):
        self.gate_exits(1)
        (self.work / ".loop").mkdir()
        (self.work / ".loop" / "STOP").touch()
        self.assertEqual(self.stop().returncode, 0)

    def test_a_run_stop_file_lets_that_builder_stop(self):
        self.gate_exits(1)
        self.run_dir.mkdir(parents=True)
        (self.run_dir / "STOP").touch()
        self.assertEqual(self.stop().returncode, 0)

    def test_sessions_without_a_run_dir_do_not_share_a_budget(self):
        # With no LOOP_RUN_DIR, the run folder used to be one shared .loop/: after one
        # session spent its five blocks, no later session was ever gated again.
        self.gate_exits(1)
        unset = {"LOOP_RUN_DIR": ""}
        first = [self.stop(unset, session="s1").returncode for _ in range(6)]
        self.assertEqual(first, [2, 2, 2, 2, 2, 0])
        self.assertEqual(self.stop(unset, session="s2").returncode, 2)
        self.assertTrue((self.work / ".loop" / "session-s1" / "checks.log").exists())


class GatePython(unittest.TestCase):
    def test_an_incomplete_interpreter_is_reported_not_trusted(self):
        sys.path.insert(0, str(REPO / "scripts" / "ai"))
        import gate_python
        os.environ["RLM_GATE_PYTHON"] = "/nonexistent/python"
        try:
            python, problems = gate_python.problems(REPO)
        finally:
            del os.environ["RLM_GATE_PYTHON"]
        self.assertEqual(str(python), "/nonexistent/python")
        self.assertIn("does not exist", problems[0])

    def test_the_matrix_probed_is_the_worktrees_not_the_main_checkouts(self):
        # The interpreter is shared, but a worktree's branch may need more of it.
        sys.path.insert(0, str(REPO / "scripts" / "ai"))
        import gate_python
        with tempfile.TemporaryDirectory() as tmp:
            work = make_repo(Path(tmp))
            ai = work / "scripts" / "ai"
            ai.mkdir(parents=True)
            (ai / "pr_gate.py").write_text(FAKE_GATE)
            sh(work, "git", "add", "-A")
            sh(work, "git", "commit", "-q", "-m", "fixture")
            tree = Path(tmp) / "tree"
            sh(work, "git", "worktree", "add", "-q", str(tree), "-b", "wt")
            (tree / "scripts" / "ai" / "pr_gate.py").write_text(
                FAKE_GATE.replace("CHECKS = []", "CHECKS = [{'min_python': (99, 0)}]"))
            os.environ["RLM_GATE_PYTHON"] = sys.executable
            try:
                self.assertEqual(gate_python.problems(work)[1], [])
                self.assertTrue(any("needs 99.0+" in p for p in gate_python.problems(tree)[1]))
            finally:
                del os.environ["RLM_GATE_PYTHON"]

    def test_carry_over_lists_what_a_rebuild_must_put_back(self):
        # update-toolchain.sh reinstalls this after `venv --clear`. Read from site-packages, not
        # from the venv's Python, which is usually gone by then.
        sys.path.insert(0, str(REPO / "scripts" / "ai"))
        import gate_python

        def dist(site, name, version, requires=(), direct=None):
            info = site / f"{name}-{version}.dist-info"
            info.mkdir()
            (info / "METADATA").write_text(
                f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
                + "".join(f"Requires-Dist: {r}\n" for r in requires))
            if direct:
                (info / "direct_url.json").write_text(json.dumps(direct))

        with tempfile.TemporaryDirectory() as tmp:
            venv = Path(tmp) / ".venv"
            site = venv / "lib" / "python3.9" / "site-packages"
            site.mkdir(parents=True)
            dist(site, "top", "1.0", ["dep_one>=1", 'only-extra; extra == "x"'])
            dist(site, "dep-one", "2.0")
            dist(site, "only_extra", "3.0")
            dist(site, "local", "0.1",
                 direct={"url": "file:///some%20dir/local", "dir_info": {"editable": True}})
            dist(site, "fromgit", "0.2", direct={"url": "https://example.com/o/fromgit",
                                                 "vcs_info": {"vcs": "git", "commit_id": "abc123"}})
            dist(site, "cyc-a", "1", ["cyc-b"])
            dist(site, "cyc-b", "1", ["cyc-a"])
            dist(site, "pip", "24.0")
            self.assertEqual(gate_python.carry_over(venv), [
                "cyc-a==1",                                        # a cycle nothing requires: one member
                "fromgit @ git+https://example.com/o/fromgit@abc123",
                "-e /some dir/local",
                "only_extra==3.0",                                 # required only through an extra
                "top==1.0",
            ])                                                     # dep-one is top's; pip is never listed
            self.assertEqual(gate_python.carry_over(Path(tmp) / "absent"), [])

    def test_carry_over_survives_one_unreadable_distribution(self):
        # A half-written direct_url.json must cost only its own provenance, not the whole list.
        sys.path.insert(0, str(REPO / "scripts" / "ai"))
        import gate_python
        with tempfile.TemporaryDirectory() as tmp:
            venv = Path(tmp) / ".venv"
            site = venv / "lib" / "python3.13" / "site-packages"
            for name in ("good", "torn"):
                info = site / f"{name}-1.0.dist-info"
                info.mkdir(parents=True)
                (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n")
            (site / "torn-1.0.dist-info" / "direct_url.json").write_text('{"url": "file:///x", "dir_')
            self.assertEqual(gate_python.carry_over(venv), ["good==1.0", "torn==1.0"])

    def test_carry_over_usage_errors_never_print_an_interpreter(self):
        script = REPO / "scripts" / "ai" / "gate_python.py"
        for args in (["--carry-over"], ["--carry-over", ""], ["--carry-over", "a", "b"], ["--bogus"]):
            run = subprocess.run([sys.executable, str(script), *args], cwd=REPO,
                                 capture_output=True, text=True)
            self.assertEqual((run.returncode, run.stdout), (2, ""), args)


if __name__ == "__main__":
    unittest.main()
