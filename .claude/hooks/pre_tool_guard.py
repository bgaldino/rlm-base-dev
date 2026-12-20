#!/usr/bin/env python3
"""PreToolUse guard: refuse, before it happens, what AGENTS.md says an agent must not do.

These rules are enforced here because by the time a gate sees the diff the damage is done
(a push to a protected branch) or the context is gone (which edit flipped an operation).
They bind Claude Code only. The required CI check is the layer every tool hits, so a rule
that can be checked from a diff belongs in `scripts/ai/pr_gate.py` as well.

1. Push target (DO NOT 8). Detection is an allowlist. The command is read once, as bash reads
   it (Lexer), for the syntax agents write. Syntax outside that subset (brace expansion,
   `$'…'`, quotes inside `${…}`, nested backticks, zsh's `=command`, a `case` word, a `#`
   straight after an operator) isn't modelled: a command that uses it is refused if a word of
   it runs git or its letters spell a push anywhere, and otherwise allowed. A
   simple command is a push when it runs git (a word named `git` or `git-…`, wherever it
   sits) and names `push`, `send-pack` or `http-push` (except as the data of a git command
   that never runs its arguments: `git log -S push`), when it names one after a program the
   shell computes (`"$GIT" push`), or when its git subcommand is computed by the shell, is an
   alias that pushes, follows a git option the guard doesn't know, or may be autocorrected
   (help.autocorrect). Every push must then be exactly
   `git [-C <dir>] [-c <key>=<value>] push [<options>] [<remote> [<refspec>…]]`: run directly,
   literal paths and values, options spelled in full, after at most one leading `cd <dir> &&`
   (or `(cd <dir> && …)`). A push the cd reaches through `&&` and pipes runs there; one after
   a `;`, newline, `||` or `&` may run in either directory, so both are checked. Anything
   else that pushes is refused, whatever its target, with a message naming the accepted form.
   That trades a refusal for an unusual spelling (`env git push`, `--forc`, `echo git push`)
   for a guard with no next case to find. An accepted push is resolved to its destinations:
   explicit refspecs, configured `remote.<name>.push` (with the command's own `-c`, and as
   the mapping for a branch named alone), `remote.<name>.mirror`, `push.default`, `@{push}`,
   `@{upstream}` and the configured upstream, `--tags`, deletions. A destination of `main`,
   `preview/*` or `release/*` (matched by prefix, never by number), `--mirror`/`--all`, a
   wildcard refspec and `push.default=matching` are denied. The `Bash(git push origin …)` deny
   rules in settings.json only catch the literal spelling.
   The private artifacts repo (`rlm-base-artifacts`, cloned at `.agents/artifacts`) takes
   direct commits on its `main` by design, so a push whose remote is that repository isn't
   refused for its target (a force push or a deletion of `main`, `preview/*` or `release/*`
   there asks); every other repository is.
   Adapter policy, not a DO NOT 8 rule: a force push to any other branch asks the person.
2. SFDMU destructive operation (CRITICAL rule). An edit to a `datasets/` plan that makes any
   object newly destructive asks the person: `deleteOldData` turning on, or an `Upsert`
   object becoming `Insert`. Objects are compared one by one, keyed by the object their
   query reads (`scripts/sfdmu_export.py`'s parsers), so moving `deleteOldData` from one
   object to another, or swapping Upsert and Insert between two objects, still asks. The
   agent cannot approve it for itself.
3. Stop files, for loop agents only (`LOOP_ROLE` set; interactive sessions are not affected):
   `$LOOP_RUN_DIR/STOP` refuses every tool call of that one run (a remote cancel of one run);
   `<main checkout>/.loop/STOP` refuses every loop agent on the workstation (`make stop`).
   Either takes effect at the agent's next tool call; neither aborts a tool already running.
4. Private artifacts placement (`.cursor/rules/analysis-artifacts.mdc`), for Write, Edit,
   MultiEdit and NotebookEdit, judged on the path as spelled (absolute and normalised, as Claude
   Code hands it to hooks; anything else is resolved the same way). The private tree is
   `.agents/artifacts/` at a work-tree root, a clone with its own `.git` (or a link to one), and
   everything under it, nested `.agents/` folders included, is just part of it.
   - Deny, inside a git work tree: a name under `.agents/` that starts with `artifacts` but is
     not exactly `artifacts` (siblings such as `artifacts.old`, case or Unicode variants); a
     `.agents/artifacts` below the repository root, not cloned, or not a clone; and a new
     top-level entry of the clone (not in ARTIFACTS_ROOT, not already on disk).
   - Ask: a write under the clone's `archive/` (frozen history) or into its own tooling
     (ARTIFACTS_TOOLING: `.git/`, `.githooks/`, `tools/`), or a case variant of either that
     the disk resolves to the existing entry; a write a link inside the clone resolves to a
     location outside it (the one check that follows links, on the final location only); and
     any event or path the guard fails to judge.
   Existing top-level entries keep accepting writes until the reorg moves them.

What this guard does not catch, and what backs it up:
- A push the command text doesn't spell: a string another program runs as shell (`bash -c`,
  `eval`, `xargs sh -c`, `ssh host '…'`), a `push` word assembled at run time from pieces
  (`$A$B`) outside git's subcommand slot or after a program that is itself computed
  (`G=git; P=pu; $G ${P}sh origin main`), a script or other non-git program that pushes, and
  shell state the hook can't see (an `export HOME=…` or `GIT_CONFIG_*`, or a shell alias or
  function, left by an earlier command or the session's shell snapshot). Command
  substitutions are read, including inside double quotes, `${…}` and unquoted heredoc bodies,
  and a push there is refused. The model is bash; Claude Code may run commands in zsh, whose
  other expansions (glob qualifiers, `alias -g`) the guard doesn't know. Nor does it follow a
  variable whose value is itself expanded as code: zsh's `${(e)x}`, bash's `${x@P}` and an
  array subscript in arithmetic (`$(( a[$x] ))`), in the class of `eval`.
- Shell state another tool call left behind (above). Within one call a push (or a git
  command that may be an alias) may run only beside other accepted pushes and an allowlist of
  companions (`git [-C <dir>] add/commit/status/log/diff/show/rev-parse`, `gh pr`, `echo`,
  `cat`, output filters, none writing a file) after at most one leading `cd <dir> &&`,
  so nothing else in the command can change the branch, config or environment it resolves
  against.
- For both push cases above the server is the backstop: the "Approvals" branch ruleset on
  `main`, `preview/*` and `release/*` requires a PR and blocks force-pushes and deletion,
  and its admin bypass applies to pull-request merges only, so a direct push with the
  owner's credentials is rejected. This guard refuses it earlier and says why.
- Artifacts writes made through Bash (`>`, `cp`, `mv`, a script) rather than Edit/Write, and
  writes whose path does not spell `.agents/artifacts`: a link into the clone, a
  linked clone addressed at its real location, a clone link that points at another checkout
  or at a directory above it (`-> ..`), an inode path (macOS `/.vol`) or a hard link. Rule 4 catches the misplaced write an agent
  spells out; the private repository's pre-commit hook (`tools/check_layout.py`, once enabled as
  its README describes) is the backstop for layout, and `.gitignore` ignores every
  `.agents/artifacts*` path, so a copy is not staged by accident.
- SFDMU edits made through Bash (`sed -i`, a script) rather than Edit/Write. No diff-level
  check for destructive operations exists in `pr_gate.py` yet; adding one is planned with the
  defect registry work, and until then a person reviewing the diff is the only backstop.

Stdlib only, Python 3.9-safe: it runs under whatever `python3` the shell provides.
Exit 0 = allow (or a JSON `ask` decision on stdout) · exit 2 = deny, reason on stderr.
Fails closed: any error while judging an event asks (main()), because a crashed or timed-out
hook lets the tool call through unchecked.
"""
from __future__ import annotations

import fnmatch
import json
import os
from itertools import accumulate
import re
import shlex
import stat
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

PROTECTED = ("main",)
# The one repository whose protected-looking branches are pushed to directly by design: the
# private artifacts repo (`.agents/artifacts`, the todo tracker) takes commits on its `main`.
# Matched on the push URL's host *and* path (see is_artifacts_url), so every other repository,
# on any host or local path, stays protected by default. GitHub names are case-insensitive.
ARTIFACTS_HOST = "github.com"
ARTIFACTS_PATH = re.compile(r"/?bgaldino/rlm-base-artifacts(?:\.git)?/?", re.IGNORECASE)
URL_FORMS = (
    re.compile(r"https://(?:[^@/]+@)?(?P<host>[^/:@]+)/(?P<path>.+)"),
    re.compile(r"ssh://(?:[^@/]+@)?(?P<host>[^/:@]+)(?::\d+)?/(?P<path>.+)"),
    re.compile(r"(?:[^@/:]+@)?(?P<host>[^/:@]+):(?P<path>[^/].*)"),  # scp-like, git@host:path
)
SAFE_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
PROTECTED_PREFIXES = ("preview/", "release/")
FORCE_LONG = ("--force", "--force-with-lease", "--force-if-includes")
# A cluster of `git push`'s short flags: no-value ones, optionally ending in `-o` (whose value
# is glued on, or is the next word). `-f` in it is a force: `-uf`, `-fu`, `-fo ci.skip`.
SHORT_CLUSTER = re.compile(r"-([46dfnquv]*)(?:o(.*))?")
EVERYTHING_FLAGS = ("--mirror", "--all", "--branches")

DELETE_OLD_DATA = re.compile(r'"deleteOldData"\s*:\s*true')
OP_INSERT = re.compile(r'"operation"\s*:\s*"Insert"')
OP_UPSERT = re.compile(r'"operation"\s*:\s*"Upsert"')
CHECKOUT = Path(__file__).resolve().parents[2]  # the checkout this hook ships in


def ssh_hostname(alias: str) -> Optional[str]:
    """The host an SSH alias connects to (`github.com-me` -> `github.com`), per `ssh -G`."""
    if not SAFE_HOST.fullmatch(alias):  # never let a host be read as an ssh option
        return None
    try:
        out = subprocess.run(["ssh", "-G", alias], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.stdout.splitlines() if out.returncode == 0 else []:
        key, _, value = line.partition(" ")
        if key == "hostname":
            return value.strip().lower()
    return None


def is_artifacts_url(url: str) -> bool:
    """Whether a push URL is the private artifacts repo on GitHub: https://github.com/…, or SSH
    to github.com directly or through an alias that resolves to it."""
    for form in URL_FORMS:
        found = form.fullmatch(url)
        if found:
            break
    else:
        return False  # a local path or another scheme is never the artifacts repo
    if not ARTIFACTS_PATH.fullmatch(found.group("path")):
        return False
    host = found.group("host").lower()
    if host == ARTIFACTS_HOST:
        return True
    return not url.startswith("https://") and ssh_hostname(host) == ARTIFACTS_HOST


def is_protected(ref: str) -> bool:
    """git resolves a push destination by trying `refs/<dst>` and `refs/heads/<dst>`, so
    `main`, `heads/main` and `refs/heads/main` all name the same branch."""
    name = ref
    for prefix in ("refs/", "heads/"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name in PROTECTED or name.startswith(PROTECTED_PREFIXES)


def git(cwd: str, *args: str, opts: Sequence[str] = ()) -> Optional[str]:
    try:
        out = subprocess.run(["git", *opts, "-C", cwd, *args], capture_output=True, text=True,
                             timeout=10)
    except (OSError, ValueError, subprocess.TimeoutExpired):  # ValueError: a NUL in an argument
        return None
    return out.stdout.strip() if out.returncode == 0 else None


class Unparsable(Exception):
    """The command uses shell syntax the lexer does not follow (an unterminated quote, …)."""


class Word:
    """One shell word after quote removal. `dynamic`: the shell computes part of it when the
    command runs (`$…`, a command substitution, an unquoted glob or leading `~`), so `text`
    is not necessarily what runs."""

    def __init__(self, text: str = "") -> None:
        self.text, self.dynamic, self.quoted = text, False, False
        self.bare = ""  # its unquoted characters, to spot brace expansion


class Simple:
    """One simple command: its words (redirections and their targets excluded). `broken`: a
    redirection had no target. `writes`: a redirection may write a file (not `2>&1`)."""

    def __init__(self) -> None:
        self.words: List[Word] = []
        self.broken = False
        self.writes = False


# Control and redirection operators, longest first so `&&` is never read as two `&`.
OPERATORS = ("&>>", "<<<", "<<-", "&&", "||", "|&", ";;", "&>", ">>", ">&", ">|", "<<", "<&",
             "<>", "&", "|", ";", "(", ")", "<", ">")
# `{a,b}` and `{1..3}` (bash and zsh): a word that becomes several. Unquoted characters only.
BRACE_EXPANSION = re.compile(r"\{[^{}]*(?:,|\.\.)[^{}]*\}")
FD_PREFIX = re.compile(r"\d+|\{[A-Za-z_][A-Za-z0-9_]*\}")  # `2>`, `{fd}>`
PARAMETER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!-]")


class Lexer:
    """Splits a bash command into simple commands and control operators, reading it once, the
    way bash does, for the syntax agents write: quotes, backslash escapes, line continuations,
    comments, redirections and heredocs. Command substitutions (`$(…)` and backticks, inside
    double quotes or not, and in the body of a heredoc whose delimiter is unquoted) are lexed
    too, into `nested`; a backtick body after bash's own unescaping of it. A quoted heredoc's
    body is data and is skipped. Syntax it does not model (`case` statements, brace expansion,
    `$'…'` escapes, `${…}` operators) is either kept as a dynamic word or raises Unparsable, and
    a push that uses any of it fails the grammar."""

    def __init__(self, text: str, nested: Optional[List[list]] = None) -> None:
        self.s = text
        self.nested: List[list] = [] if nested is None else nested

    def lex(self, i: int = 0, stop: str = "") -> Tuple[list, int]:
        """(items, end): items are Simple commands and operator strings ("\n" for a newline),
        read from `i` up to the end, or up to the `)` that closes a `$(…)` when `stop` is `)`."""
        s, items, heredocs = self.s, [], []
        cmd, word, operand, depth = Simple(), None, False, 0
        if i == 0:
            # Two things the lexer would misread, refused wherever they sit: bash joins
            # `$\<newline>(…)` into a command substitution, and a `<<` inside `((…))` is a
            # shift, not a heredoc that swallows the lines after it.
            if "$\\\n" in s:
                raise Unparsable("a line continuation after `$`")
            if re.search(r"(?<!\$)\(\(", s):
                raise Unparsable("an arithmetic command `((…))`")
            if "$[" in s or re.search(r"\[[^\]\n]*<<", s):
                raise Unparsable("arithmetic in brackets (`$[…]`, or a `<<` inside `[…]`)")

        def end_word() -> None:
            nonlocal word, operand
            if word is not None and BRACE_EXPANSION.search(word.bare):
                raise Unparsable("brace expansion")
            if word is not None and word.text == word.bare == "case" and not operand:
                # A `case` pattern's `)` would read as the end of a `$(…)` or a subshell, and
                # the rest of the statement as something it isn't. Too many words put the
                # next one in command position (`time -p`, `coproc`, zsh's `repeat 1`), and
                # too many spellings end the statement, to tell the keyword from an argument,
                # so every unquoted `case` word counts.
                raise Unparsable("a `case` word")
            if word is not None:
                if operand:
                    operand = False  # a redirection's target, not a word of the command
                else:
                    cmd.words.append(word)
            word = None

        def end_command() -> None:
            nonlocal cmd, operand
            end_word()
            if operand:
                cmd.broken, operand = True, False
            if cmd.writes and not cmd.words:
                # `(…) > file`, `{ …; } > file`: the file is written before the group runs,
                # and the group may push. Not read: put the redirection on a command.
                raise Unparsable("a redirection to a file on a group of commands")
            if cmd.words or cmd.broken:
                items.append(cmd)
            cmd = Simple()

        def current() -> Word:
            nonlocal word
            if word is None:
                word = Word()
            return word

        while i < len(s):
            c = s[i]
            if c == "\\":
                if s.startswith("\n", i + 1):  # a line continuation is deleted
                    i += 2
                    continue
                current().text += s[i + 1:i + 2] or "\\"
                current().quoted = True
                i += 2
            elif c in " \t":
                end_word()
                i += 1
            elif c == "#" and word is None and i and s[i - 1] in "()|<>":
                raise Unparsable("a `#` straight after an operator, a pattern character in zsh")
            elif c == "#" and word is None:  # a comment runs to the end of the line
                while i < len(s) and s[i] != "\n":
                    i += 1
            elif c == "'":
                end = s.find("'", i + 1)
                if end < 0:
                    raise Unparsable("an unterminated quote")
                current().text += s[i + 1:end]
                current().quoted = True
                i = end + 1
            elif c == '"':
                current().quoted = True
                i = self.double(i + 1, current())
            elif c == "$":
                i = self.dollar(i, current(), quoted=False)
            elif c == "`":
                current().dynamic = True
                i = self.backtick(i + 1)
            elif c == "\n":
                end_command()
                items.append("\n")
                i += 1
                for delimiter, tabs, literal in heredocs:
                    i = self.heredoc(i, delimiter, tabs, literal)
                heredocs = []
            else:
                op = next((o for o in OPERATORS if s.startswith(o, i)), None)
                if op is None:
                    w = current()
                    if c == "=" and not w.text and not w.quoted:
                        raise Unparsable("zsh's `=command` expansion")
                    if c in "*?[" or (c == "~" and not w.text):
                        w.dynamic = True
                    w.text += c
                    w.bare += c
                    i += 1
                    continue
                i += len(op)
                if op[0] in "<>" or op.startswith("&>"):
                    # `2>&1`: digits (or `{fd}`) written against the operator name the
                    # descriptor; they are not a word.
                    if (word is not None and not operand and not word.dynamic
                            and not word.quoted and FD_PREFIX.fullmatch(word.text)):
                        word = None
                    end_word()
                    if ">" in op and not re.match(
                            r"[ \t]*(?:(?:\d+|-)(?=\Z|[\s;&|()])|/dev/null(?=\Z|[\s;&|()]))" if op == ">&"
                            else r"[ \t]*/dev/null(?=\Z|[\s;&|()])", s[i:]):
                        cmd.writes = True  # a file write; not `2>&1` or `> /dev/null`
                    if op in ("<<", "<<-"):
                        delimiter, literal, i = self.delimiter(i)
                        heredocs.append((delimiter, op == "<<-", literal))
                        continue
                    if operand:
                        cmd.broken = True
                    operand = True
                    continue
                if op == ")" and stop == ")" and depth == 0:
                    end_command()
                    return items, i
                if stop == ")":
                    depth += (op == "(") - (op == ")")
                end_command()
                items.append(op)
        if stop:
            raise Unparsable("an unterminated command substitution")
        end_command()
        return items, i

    def double(self, i: int, w: Word) -> int:
        """Read a double-quoted string from just after its `"`; returns the index after it."""
        s = self.s
        while i < len(s):
            c = s[i]
            if c == '"':
                return i + 1
            if c == "\\" and s[i + 1:i + 2] in ("$", "`", '"', "\\", "\n"):
                if s[i + 1] != "\n":
                    w.text += s[i + 1]
                i += 2
            elif c == "$":
                i = self.dollar(i, w, quoted=True)
            elif c == "`":
                w.dynamic = True
                i = self.backtick(i + 1, in_double=True)
            else:
                w.text += c
                i += 1
        raise Unparsable("an unterminated quote")

    def dollar(self, i: int, w: Word, quoted: bool) -> int:
        """Read an expansion starting at `$`; returns the index after it."""
        s, nxt = self.s, self.s[i + 1:i + 2]
        if nxt == "(":  # `$(…)`, and `$((…))`, whose inner `(…)` the lexer pairs
            w.dynamic = True
            inner, i = self.lex(i + 2, ")")
            self.nested.append(inner)
            return i
        if nxt == "{":  # `${…}`, whose operators can hold substitutions (`${x:-$(…)}`)
            j, depth = i + 2, 1
            while j < len(s) and depth:
                if s[j] == "\\":
                    j += 1
                elif s.startswith("${", j):
                    depth, j = depth + 1, j + 1
                elif s[j] == "}":
                    depth -= 1
                j += 1
            if depth:
                raise Unparsable("an unterminated `${`")
            if any(q in s[i + 2:j - 1] for q in "'\"`"):
                raise Unparsable("quotes inside `${…}`")
            w.dynamic = True
            self.substitutions(s[i + 2:j - 1])
            return j
        if nxt == "'" and not quoted:  # `$'…'`, whose escapes can spell anything
            raise Unparsable("`$'…'` quoting")
        if nxt == '"' and not quoted:  # `$"…"`, a translated string
            w.dynamic = True
            return self.double(i + 2, w)
        name = PARAMETER.match(s, i + 1)
        if name:
            w.dynamic = True
            return name.end()
        w.text += "$"
        return i + 1

    def backtick(self, i: int, in_double: bool = False) -> int:
        """Read a backtick substitution from just after its opening backtick; returns the index
        after the closing one. bash first removes the backslash before `\\`, a backtick and `$`
        in the body, then parses what is left (so `g\\\\` + newline + `it` is `git`), so the
        body is decoded the same way and lexed again; a nested backtick, written with a
        backslash, is lexed in turn. Inside double quotes `\\"` is decoded by rules the guard
        doesn't model."""
        s, body, j = self.s, [], i
        while j < len(s):
            c = s[j]
            if c == "`":
                inner, _ = Lexer("".join(body), self.nested).lex()
                self.nested.append(inner)
                return j + 1
            if c == "\\" and j + 1 < len(s):
                if s[j + 1] in "\\`$":
                    body.append(s[j + 1])
                elif in_double and s[j + 1] == '"':
                    raise Unparsable('an escaped `"` in a backtick substitution inside quotes')
                else:
                    body.append(s[j:j + 2])
                j += 2
                continue
            body.append(c)
            j += 1
        raise Unparsable("an unterminated backtick substitution")

    def delimiter(self, i: int) -> Tuple[str, bool, int]:
        """A heredoc's delimiter word: (text, whether any of it was quoted, index after it)."""
        s = self.s
        while i < len(s) and s[i] in " \t":
            i += 1
        text, literal = "", False
        while i < len(s) and s[i] not in " \t\n;&|()<>":
            if s[i] in "'\"":
                end = s.find(s[i], i + 1)
                if end < 0:
                    raise Unparsable("an unterminated quote")
                text, literal, i = text + s[i + 1:end], True, end + 1
            else:
                text, i = text + s[i], i + 1
        # Only a plain delimiter (`EOF`, `'EOF'`, `"EOF"`) is read: backslashes (escapes and
        # continuations) and expansions in it are decoded by rules the guard doesn't model.
        if not text or any(c in text for c in "\\$`"):
            raise Unparsable("a heredoc delimiter that isn't a plain word")
        return text, literal, i

    def heredoc(self, i: int, delimiter: str, tabs: bool, literal: bool) -> int:
        """Skip a heredoc body starting at `i`; returns the index after its delimiter line. An
        unquoted delimiter lets the body run command substitutions, so those are lexed."""
        s, start = self.s, i
        while True:
            newline = s.find("\n", i)
            end = len(s) if newline < 0 else newline
            line = s[i:end]
            if not literal and line.endswith("\\"):
                # bash joins continued lines of an unquoted body before it looks for the
                # delimiter, so the body may end elsewhere than its physical lines say.
                raise Unparsable("a continued line in an unquoted heredoc")
            if (line.lstrip("\t") if tabs else line) == delimiter:
                body, i = s[start:i], min(end + 1, len(s))
                break
            if newline < 0:
                # No closing line. A real heredoc would take the rest as its body, but so
                # would a `<<` that isn't one (a shift in `$[…]` or `a[…]`), hiding it.
                raise Unparsable("a heredoc with no closing line")
            i = newline + 1
        if not literal:
            self.substitutions(body)
        return i

    def substitutions(self, text: str) -> None:
        """Lex the command substitutions in `text` (a heredoc body, a `${…}`) into nested."""
        j = 0
        while j < len(text):
            if text[j] == "\\":
                j += 2
            elif text.startswith("$(", j):
                inner, j = Lexer(text, self.nested).lex(j + 2, ")")
                self.nested.append(inner)
            elif text[j] == "`":
                j = Lexer(text, self.nested).backtick(j + 1)
            else:
                j += 1


# The git commands that update a remote, and their exec-path programs (`git-push` run directly).
PUSHERS = {"push", "send-pack", "http-push"}
GIT_PUSHERS = {f"git-{name}" for name in PUSHERS}
GIT_PROGRAMS = {"git", *GIT_PUSHERS}
# git's global options that take a separate argument, so `git -C dir push` is still a push.
GIT_GLOBAL_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env",
                       "--shallow-file", "--attr-source", "--super-prefix"}
# The rest of git's global options (`git -h`), which take no separate argument. Any other option
# before the subcommand leaves the subcommand unknown, so the command is refused.
GIT_GLOBAL_FLAGS = {"-p", "-P", "--paginate", "--no-pager", "--bare", "--no-replace-objects",
                    "--no-lazy-fetch", "--no-optional-locks", "--no-advice", "--literal-pathspecs",
                    "--glob-pathspecs", "--noglob-pathspecs", "--icase-pathspecs", "--exec-path",
                    "--html-path", "--man-path", "--info-path", "--version", "-v", "--help", "-h",
                    "--list-cmds"}
# Global options replayed into an alias lookup, so `-c alias.p=push` means to the guard what
# it means to git.
GIT_GLOBAL_REPLAYED = {"-c", "--git-dir", "--work-tree", "--namespace"}
# Commands git runs as themselves: it never lets an alias replace one, so they need no lookup.
NOT_ALIASES = frozenset(
    "add am apply archive bisect blame branch cat-file check-ignore checkout cherry cherry-pick "
    "clean clone commit config count-objects describe diff diff-index diff-tree fetch "
    "for-each-ref format-patch fsck gc grep hash-object help init log ls-files ls-remote "
    "ls-tree merge merge-base merge-tree mv name-rev notes pull range-diff rebase reflog remote "
    "repack reset restore rev-list rev-parse revert rm shortlog show show-ref sparse-checkout "
    "stash status submodule switch symbolic-ref tag update-index update-ref var version "
    "worktree".split())
# git commands that never run their arguments, so a `push` among them is data: `git log -S
# push`, `git grep push`, `git help push`. (Not `submodule`, `bisect` or `rebase`: they can.)
ARGS_ARE_DATA = frozenset(
    "add blame branch cat-file checkout commit config describe diff for-each-ref grep help "
    "log ls-files ls-tree mv name-rev notes reflog reset restore rev-list rev-parse rm "
    "shortlog show show-ref stash status switch tag version".split())
SUBCOMMAND = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
CONFIG_LOCATION = {"HOME", "XDG_CONFIG_HOME"}  # where git finds its global configuration
ENV_ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=")
MOVES = {"cd", "pushd", "popd"}

# The accepted push (see push_shape): literal words only, from these characters.
LITERAL_PATH = re.compile(r"[A-Za-z0-9._/-]+")  # a `cd` or `-C` target
LITERAL_REF = re.compile(r"[A-Za-z0-9._/:@+-]+")  # a remote (name, URL or path) or refspec
LITERAL_VALUE = re.compile(r"[A-Za-z0-9._/:@=+,%-]+")  # a `-c key=value` or an option's value
# `git push`'s long options, by their full names only (an abbreviation is refused).
PUSH_FLAGS = frozenset(
    "--all --atomic --branches --delete --dry-run --follow-tags --force --force-if-includes "
    "--force-with-lease --ipv4 --ipv6 --mirror --no-atomic --no-delete --no-follow-tags "
    "--no-force --no-force-if-includes --no-force-with-lease --no-progress --no-prune "
    "--no-tags --no-thin --no-verify --porcelain --progress --prune --quiet --set-upstream "
    "--tags --thin --verbose --verify".split())
PUSH_VALUED = frozenset({"--push-option", "--force-with-lease"})  # as `--name=value`
ACCEPTED = ("the push guard accepts a push only as `git [-C <dir>] [-c <key>=<value>] push "
            "[<options>] [<remote> [<refspec>…]]`, run directly (no wrapper, assignment, alias or "
            "substitution), optionally after one leading `cd <dir> &&`, with literal paths and "
            "values (letters, digits and `._/:@+-`) and options spelled in full")


BRACE_GROUP = re.compile(r"\{([^{}]*)\}")


def brace_variants(text: str, limit: int = 256) -> Optional[List[str]]:
    """Every way the shell may expand `text`'s brace groups (`git {pu,zz}sh` is `git push
    zzsh`), innermost first; None when there would be more than `limit` or a sequence the
    guard doesn't read. Quoting is ignored, so this may list more than the shell runs."""
    done, todo = [], [text]
    while todo:
        t = todo.pop()
        group = next((m for m in BRACE_GROUP.finditer(t)
                      if "," in m.group(1) or ".." in m.group(1)), None)
        if group is None:
            done.append(t)
            continue
        body = group.group(1)
        if "," in body:
            alternatives = body.split(",")
        else:
            seq = re.fullmatch(r"(-?\d+|[A-Za-z])\.\.(-?\d+|[A-Za-z])(?:\.\.-?\d+)?", body)
            if not seq:
                return None
            a, b = seq.group(1), seq.group(2)
            if a.isalpha() and b.isalpha():
                lo, hi = sorted((ord(a), ord(b)))
                alternatives = [chr(c) for c in range(lo, hi + 1)]
            else:  # digits are not letters, so one stands for all
                alternatives = [a]
        todo += [t[:group.start()] + alt + t[group.end():] for alt in alternatives]
        if len(done) + len(todo) > limit:
            return None
    return done


ANSI_C_SIMPLE = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n",
                 "r": "\r", "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}
ANSI_C_NUMBER = re.compile(r"x([0-9A-Fa-f]{1,2})|u([0-9A-Fa-f]{1,4})|U([0-9A-Fa-f]{1,8})"
                           r"|([0-7]{1,3})")


def decode_ansi_c(text: str) -> str:
    r"""`text` with each `$'…'` replaced by what bash decodes it to (`$'\x70ush'` is `push`):
    `\xH`, `\uH`, `\UH` and `\NNN` take as few digits as are there, `\cX` is a control
    character, and the fragment ends at its first NUL (`$'git\0x'`, `$'git\x0x'` and
    `$'git\c@x'` are all `git`)."""
    def ansi_c(m: "re.Match[str]") -> str:
        body, out, i = m.group(1), [], 0
        while i < len(body):
            c, nxt = body[i], body[i + 1:i + 2]
            if c != "\\" or not nxt:
                out.append(c)
                i += 1
            elif nxt in ANSI_C_SIMPLE:
                out.append(ANSI_C_SIMPLE[nxt])
                i += 2
            elif nxt == "c" and body[i + 2:i + 3]:
                out.append(chr((ord(body[i + 2].upper()) ^ 0x40) & 0x7F))
                i += 3
            else:
                number = ANSI_C_NUMBER.match(body, i + 1)
                if not number:
                    out.append(c)  # bash keeps the backslash of an escape it doesn't know
                    i += 1
                    continue
                digits = number.group(1) or number.group(2) or number.group(3)
                value = int(digits, 16) if digits else int(number.group(4), 8)
                out.append(chr(min(value, 0x10FFFF)))
                i = number.end()
            if out[-1] == "\0":
                out.pop()
                break
        return "".join(out)
    return re.sub(r"\$'((?:[^'\\]|\\.)*)'", ansi_c, text)


def spells_push(text: str) -> bool:
    """Whether `text` spells a push however its letters are split up (`pu''sh`, `{pu,}sh`,
    `{pu,zz}sh`): the check for a command the lexer can't read. With too many brace
    expansions to list, a text that names git or holds a glob or expansion counts too."""
    text = decode_ansi_c(text)
    variants = brace_variants(text)
    if variants is None:
        # Too many expansions to check one by one: assume the worst wherever git or a push
        # could be spelled other than in letters (a glob, an expansion).
        if names_git(text) or re.search(r"[*?\[$`]", text):
            return True
        variants = []
    for variant in [text, *variants]:
        letters = re.sub(r"[^a-z]", "", variant.lower())
        if any(name.replace("-", "") in letters for name in PUSHERS):
            return True
    return False


def names_git(text: str) -> bool:
    """Whether a word of `text` may run git: one that, with its quotes and backslashes taken
    out and its braces expanded (`g''it`, `g\\it`, `{g,}it`, `$'\x67it'`, `/usr/bin/git`,
    `=git`, `git-push`), names `git` or a `git-*` command. A path that merely contains the
    letters (`~/GitHub/repo`) doesn't."""
    # Bash joins a word across a backslash-newline before it reads it: `g\<newline>it`.
    for token in re.split(r"[\s;&|()<>`]+", decode_ansi_c(text.replace("\\\n", ""))):
        token = re.sub(r"^[=$]+", "", re.sub(r"[\"'\\]", "", token))
        variants = brace_variants(token, limit=64)
        if variants is None:  # too many to list: any of them may be git
            if "git" in token.lower():
                return True
            continue
        for variant in [token, *variants]:
            base = variant.rsplit("/", 1)[-1].lower()
            if base == "git" or base.startswith("git-"):
                return True
            # A word the shell may pick by pattern (`g?t`, `[g]it-pus*`), as in pushes().
            if re.search(r"[*?\[]", base) and any(fnmatch.fnmatchcase(name, base)
                                                   for name in GIT_PROGRAMS):
                return True
    return False


# A `$'…'` that spells characters by number (`\\x67`, `\\147`, `\\u67`, `\\cG`): shells differ
# in how they read these (digits taken, wrapping, NUL), so one may spell git or a push.
ENCODED_ANSI_C = re.compile(r"\$'(?:[^'\\]|\\[^xuUc0-7])*\\[xuUc0-7]")


def unreadable_pushes(text: str) -> bool:
    """Whether a command the lexer can't read may push: it runs git, whose subcommand may be
    computed, an alias or autocorrected, none of which can be checked without reading it; or
    it spells a push (a git spelled as a glob or an expansion, `/usr/bin/g?t push`); or a
    `$'…'` in it spells characters by number, which may spell either."""
    return bool(names_git(text) or spells_push(text) or ENCODED_ANSI_C.search(text))


def gitlike(word: Word) -> bool:
    name = os.path.basename(word.text)
    return name == "git" or name.startswith("git-")


def pushes(cmd: Simple, directory: Optional[str], depth: int = 0) -> str:
    """Why this simple command may push, or "" if it can't. It may when it runs git (a word
    named `git` or `git-…`, wherever it sits) and names `push`, `send-pack` or `http-push`
    anywhere, or when a git subcommand is computed by the shell or is an alias that pushes.
    `directory` is where its aliases are looked up; None when that can't be known."""
    words = cmd.words
    for w in words:
        if w.dynamic and any(fnmatch.fnmatchcase(name, os.path.basename(w.text))
                             for name in GIT_PROGRAMS):
            # `g?t`, `…/git-pus?`, `timeout 9 …/[g]it-push`: a word the shell picks by pattern
            # may be git, wherever it sits (a wrapper may run it).
            return f"it may run `{w.text}`, which the shell may expand to git"
    runs_git = any(gitlike(w) for w in words)
    data = data_from(words)
    for n, w in enumerate(words):
        if w.text in PUSHERS or os.path.basename(w.text) in GIT_PUSHERS:
            if n > data:
                continue  # an argument of `git log`, `git grep`, … (`git log -S push`)
            if runs_git:
                return f"it runs git and names `{w.text}`"
            # A program the shell computes (`$(which git) push`, `"$GIT" push`) may be git.
            computed = [v.text for v in words[:n] if v.dynamic and not ENV_ASSIGNMENT.match(v.text)]
            if computed:
                return f"it runs `{computed[0]}`, which the shell computes, and names `{w.text}`"
    if not runs_git:
        return ""
    override = any(m and (m.group(1).startswith("GIT_") or m.group(1) in CONFIG_LOCATION)
                   for m in (ENV_ASSIGNMENT.match(w.text) for w in words))
    for k, w in enumerate(words):
        if os.path.basename(w.text) == "git":
            why = invocation(words, k, directory, override, depth)
            if why:
                return why
    return ""


def data_from(words: List[Word]) -> int:
    """For `git [globals] <sub> …` run directly, with <sub> one of ARGS_ARE_DATA: the index of
    <sub>, after which every word is that command's data. Otherwise len(words)."""
    if not words or words[0].text != "git" or words[0].dynamic:
        return len(words)
    i = 1
    while i < len(words) and words[i].text.startswith("-") and not words[i].dynamic:
        if words[i].text in GIT_GLOBAL_WITH_ARG:
            i += 2
        elif words[i].text.split("=", 1)[0] in GIT_GLOBAL_WITH_ARG | GIT_GLOBAL_FLAGS:
            i += 1
        else:
            return len(words)
    if i < len(words) and not words[i].dynamic and words[i].text in ARGS_ARE_DATA:
        return i
    return len(words)


def invocation(words: List[Word], k: int, directory: Optional[str], override: bool,
               depth: int) -> str:
    """Why the git run at words[k] may push through its subcommand, or ""."""
    i, chdirs, opts, opaque = k + 1, [], [], override or directory is None
    while i < len(words) and words[i].text.startswith("-"):
        flag = words[i]
        opaque = opaque or flag.dynamic or flag.text.startswith("--config-env")
        name = flag.text.split("=", 1)[0]
        if name not in GIT_GLOBAL_WITH_ARG and name not in GIT_GLOBAL_FLAGS:
            return f"git's option `{flag.text}` is not one the guard reads"
        if flag.text in GIT_GLOBAL_WITH_ARG and i + 1 < len(words):
            value = words[i + 1]
            opaque = opaque or value.dynamic
            if flag.text == "-C":
                chdirs.append(value.text)
            elif flag.text in GIT_GLOBAL_REPLAYED:
                opts += [flag.text, value.text]
            i += 2
        else:
            if flag.text.split("=", 1)[0] in GIT_GLOBAL_REPLAYED:
                opts.append(flag.text)
            i += 1
    if i >= len(words):
        return ""
    sub = words[i]
    if sub.dynamic or not SUBCOMMAND.fullmatch(sub.text):
        return f"git's subcommand `{sub.text}` is computed by the shell or isn't a plain name"
    if sub.text in NOT_ALIASES:
        return ""
    if opaque:
        return (f"`git {sub.text}` may be an alias, and where git reads its aliases from can't "
                "be resolved here (a `GIT_*`, `HOME` or `--config-env` override, a computed "
                "option, or a change of directory)")
    where = os.path.join(directory or ".", *chdirs)
    alias = git(where, "config", "--get", f"alias.{sub.text}", opts=opts)
    if alias is None:
        # No alias: a command of git's own, an external `git-<name>`, or a typo, which
        # help.autocorrect may run as the command it resembles (`psuh` as `push`).
        autocorrect = (git(where, "config", "--get", "help.autocorrect", opts=opts) or "0")
        if autocorrect.lower() not in ("0", "false", "no", "off", "never", "show"):
            return (f"`git {sub.text}` is no alias, and help.autocorrect={autocorrect} may run "
                    "it as another command, `push` included")
        return ""
    if depth >= 10:  # git refuses alias loops; the bound only stops this one
        return ""
    why = f"the git alias `{sub.text}` runs a push"
    if alias.startswith("!"):  # a shell command: any push it names, quoted (`sh -c '…'`) or not
        if re.search(r"\b(?:push|send-pack|http-push)\b", alias):
            return why
        # The alias's shell runs in the repository `where` names and inherits this command's
        # `-c` options, which the reading below doesn't replay: with any, a git in it may push.
        if opts and names_git(alias[1:]):
            return why
        return why if command_pushes(alias[1:], where, depth + 1) else ""
    try:
        expansion = [Word(t) for t in shlex.split(alias)]
    except ValueError:
        return f"the git alias `{sub.text}` can't be read"
    # An alias can start with global options or name another alias, so its expansion is read
    # as part of the command line.
    expanded = words[:i] + expansion + words[i + 1:]
    if any(w.text in PUSHERS for w in expansion) or invocation(expanded, k, directory,
                                                               override, depth + 1):
        return why
    return ""


def command_pushes(text: str, directory: Optional[str], depth: int) -> bool:
    """Whether any simple command in `text` (a shell alias's body) may push."""
    lexer = Lexer(text)
    try:
        items, _ = lexer.lex()
    except Unparsable:
        return unreadable_pushes(text)
    return any(pushes(cmd, directory, depth) for part in [items, *lexer.nested]
               for cmd in part if isinstance(cmd, Simple))


def push_shape(cmd: Simple) -> Union[str, Tuple[List[str], List[str], List[str]]]:
    """(the -C directories, the -c options, the push's arguments) when the command is the one
    accepted form, `git [-C <dir>] [-c <key>[=<value>]] push [<options>] [<remote> [<refspec>…]]`;
    else why it isn't."""
    words = cmd.words
    if cmd.broken:
        return "a redirection in it has no target"
    computed = [w.text for w in words if w.dynamic]
    if computed:
        return f"the shell computes `{computed[0]}`"
    if words[0].text != "git":
        return f"it starts with `{words[0].text}`, not `git`"
    i, chdirs, opts = 1, [], []
    while i < len(words) and words[i].text.startswith("-"):
        flag, value = words[i].text, words[i + 1].text if i + 1 < len(words) else ""
        if flag == "-C" and LITERAL_PATH.fullmatch(value):
            chdirs.append(value)
        elif flag == "-c" and LITERAL_VALUE.fullmatch(value):
            opts += ["-c", value]
        else:
            return f"git's `{flag}` isn't `-C <dir>` or `-c <key>=<value>` with a literal value"
        i += 2
    if i >= len(words) or words[i].text != "push":
        return "its git subcommand isn't `push`"
    args = [w.text for w in words[i + 1:]]
    j, positional = 0, False
    while j < len(args):
        arg = args[j]
        if positional or not arg.startswith("-"):
            if not LITERAL_REF.fullmatch(arg):
                return f"`{arg}` isn't a literal remote or refspec"
        elif arg == "--":
            positional = True
        elif arg.startswith("--"):
            name, eq, value = arg.partition("=")
            if not (name in PUSH_VALUED and eq and LITERAL_VALUE.fullmatch(value)
                    or name in PUSH_FLAGS and not eq):
                return f"`{arg}` isn't a push option the guard accepts"
        else:
            cluster = SHORT_CLUSTER.fullmatch(arg)
            if not cluster or not (cluster.group(1) or cluster.group(2) is not None):
                return f"`{arg}` isn't a push option the guard accepts"
            if cluster.group(2) == "":  # `-o <value>`
                j += 1
                if j >= len(args) or not LITERAL_VALUE.fullmatch(args[j]):
                    return "`-o` needs a literal value"
            elif cluster.group(2) is not None and not LITERAL_VALUE.fullmatch(cluster.group(2)):
                return f"`{arg}` has a value that isn't literal"
        j += 1
    return chdirs, opts, args


def leading_cd(items: list, cwd: str) -> Tuple[int, Optional[str]]:
    """(the index of a leading `cd <dir> &&`, or `(cd <dir> && …`, and its directory), or
    (-1, None). Followed only when the target is a literal path (letters, digits and `._/-`)
    to a directory that exists: the lexer has removed the quoting that decides how the shell
    expands a word, and CDPATH would redirect a relative name. `cd -L` cancels `..` against the
    path as typed, as normpath does; under `-P`, or with neither (the shell may run with `set -o
    physical`), `..` applies after symlinks, which the guard doesn't model, so a `..` is
    followed only under `-L`."""
    k = 1 if items[:1] == ["("] else 0
    if len(items) < k + 2 or not isinstance(items[k], Simple) or items[k + 1] != "&&":
        return -1, None
    words, physical = items[k].words, None
    # Any computed word (`-L$(printf P)`) may be an option or target other than it reads.
    if items[k].broken or not words or words[0].text != "cd" or any(w.dynamic for w in words):
        return -1, None
    j = 1
    while j < len(words) and re.fullmatch(r"-[LPe@]+", words[j].text):
        modes = [c for c in words[j].text if c in "LP"]
        if modes:
            physical = modes[-1] == "P"  # the last of -L / -P wins
        j += 1
    if j < len(words) and words[j].text == "--":
        j += 1
    if j != len(words) - 1:
        return -1, None
    raw = words[j]
    target = os.path.normpath(os.path.join(cwd, raw.text))
    if (raw.dynamic or not LITERAL_PATH.fullmatch(raw.text) or raw.text.startswith("-")
            or (physical is not False and ".." in raw.text.split("/"))
            or (os.environ.get("CDPATH") and not raw.text.startswith(("/", "./", "../")))
            or not os.path.isdir(target)):
        return -1, None
    return k, target


def bash_decision(command: str, cwd: str) -> Tuple[str, str]:
    """Rule 1 for a Bash command."""
    lexer = Lexer(command)
    try:
        items, _ = lexer.lex()
    except Unparsable as exc:
        if unreadable_pushes(command):
            return "deny", (f"the push guard doesn't read this command's syntax ({exc}), and it "
                            "runs git, mentions a push or spells characters by number, so whether it "
                            "pushes can't be checked; "
                            f"run the git command on its own, without that syntax; {ACCEPTED}")
        return "allow", ""
    lead, target = leading_cd(items, cwd)
    # Any other change of directory, anywhere (a `cd` word counts wherever it sits, so no prefix
    # such as `time` or `command` can hide one), makes where a push runs unresolvable.
    moves = sum(w.text in MOVES for part in [items, *lexer.nested] for cmd in part
                if isinstance(cmd, Simple) for w in cmd.words) - (lead >= 0)
    # Where each top-level command may run. Without a leading cd: the starting directory. With
    # one: its directory while every operator since it, at its own level, is `&&` or a pipe (a
    # failed cd skips those too); either directory once another operator (`;`, a newline, `||`,
    # `&`) lets a command run after a failed cd; the starting one once the cd's own subshell has
    # closed. A newline straight after `&&`, `||` or a pipe continues the list, as in bash.
    commands, state, level, previous = [], "chained", 0, ""
    for n, item in enumerate(items):
        if isinstance(item, Simple):
            if moves:
                dirs: Optional[List[str]] = None
            elif lead < 0 or state == "outside":
                dirs = [cwd]
            else:
                dirs = [target] if state == "chained" else [target, cwd]
            commands.append((item, dirs, n == lead))
            previous = ""
        elif lead >= 0 and n > lead and state != "outside":
            if item == "\n" and previous in ("&&", "||", "|", "|&"):
                continue
            level += (item == "(") - (item == ")")
            if level < 0:
                state = "outside"
            elif level == 0 and item not in ("&&", "|", "|&", "(", ")"):
                state = "either"
            previous = item
    nested_dirs = None if moves or lead >= 0 else [cwd]
    commands += [(cmd, nested_dirs, None) for part in lexer.nested for cmd in part
                 if isinstance(cmd, Simple)]
    worst = ("allow", "")
    # Config, the branch and the environment are read when the hook runs, so a command beside a
    # push that may change them (`git config alias.p push && git p origin main`, a write to
    # .git/config, `export GIT_CONFIG_…`, `git checkout main`) could change what the push does
    # unseen. Beside a push, only the commands agents chain with one may run: an allowlist.
    pushing = []
    for cmd, dirs, top in commands:
        if top:
            continue
        try:
            why = pushes(cmd, (dirs or [None])[0]) or may_be_new_alias(cmd)
        except Exception:  # noqa: BLE001  any doubt is a push here
            why = "the guard could not tell"
        if why:
            pushing.append((cmd, why))
    if pushing and len([1 for _, _, top in commands if not top]) > 1:
        # Every command must be a companion or a push of the accepted shape; a risky command
        # gets no exemption (`git -C . config alias.p push && git p origin main`).
        other = next((cmd for cmd, _, top in commands
                      if not top and not companion(cmd) and not isinstance(push_shape(cmd), tuple)),
                     None)
        if other is not None:
            return "deny", (f"this command pushes ({pushing[0][1]}) beside "
                            f"`{' '.join(w.text for w in other.words)}`, which may change what the "
                            "push does before it runs; run the push as its own command, or beside "
                            "only `git [-C <dir>] add/commit/status/log/diff/show/rev-parse`, "
                            "`gh pr create/view/list/edit/comment/checks`, `echo`, `cat` and output "
                            f"filters (`tail`, `head`, `grep`, `wc`). {ACCEPTED}")
    # Each command is judged on its own, so an error in one cannot hide a later deny.
    for cmd, dirs, top in commands:
        if top:  # the leading cd itself
            continue
        for directory in dirs or [None]:
            decision = command_decision(cmd, directory, top is None)
            if decision[0] == "deny":
                return decision
            if decision[0] == "ask":
                worst = decision
    return worst


# What may run in the same command as a push: nothing that changes config, the branch or the
# environment, and no file writes.
COMPANION_GIT = {"add", "commit", "status", "log", "diff", "show", "rev-parse"}
COMPANION_GH_PR = {"create", "view", "list", "edit", "comment", "checks"}
COMPANION_PROGRAMS = {"echo", "cat", "tail", "head", "grep", "wc", "true", "sleep"}


def may_be_new_alias(cmd: Simple) -> str:
    """Why a git run in this command (any path or wrapper) may run an alias the same command
    defines first (`git config alias.p push && command git p origin main`): its subcommand,
    after git's own options, isn't one of git's commands, or can't be told."""
    words = cmd.words
    for k, w in enumerate(words):
        if os.path.basename(w.text) != "git":
            continue
        i = k + 1
        while i < len(words) and words[i].text.startswith("-"):
            i += 2 if words[i].text in GIT_GLOBAL_WITH_ARG else 1
        if i >= len(words):
            continue
        sub = words[i]
        if sub.dynamic or sub.text not in NOT_ALIASES:
            return f"`git {sub.text}` may be an alias the command defines before it runs"
    return ""


def companion(cmd: Simple) -> bool:
    """Whether this simple command may run beside a push: a literal `git [-C <dir>] <add|commit|
    status|log|diff|show|rev-parse>` with no `--output`, a `gh pr` read or write, or a harmless
    program; none writing a file (`2>&1` and `> /dev/null` aside) or computed."""
    words = cmd.words
    if not words or cmd.writes or cmd.broken or any(w.dynamic for w in words[:3]):
        return False
    if words[0].text == "git":
        i = 1
        while i + 1 < len(words) and words[i].text == "-C" and LITERAL_PATH.fullmatch(words[i + 1].text):
            i += 2
        if i >= len(words) or words[i].text not in COMPANION_GIT:
            return False
        # A computed word may be an option (`--$(echo output=.git/HEAD)`): only the message
        # of a commit may be computed (`-m` takes no value on the other subcommands).
        message = re.compile(r"-[A-Za-z]*m|--message") if words[i].text == "commit" else None
        if any(w.dynamic and not (message and message.fullmatch(words[n - 1].text))
               for n, w in enumerate(words)):
            return False
        # `--output`, which git also takes shortened (`--out=…`).
        return not any(len(w.text.split("=", 1)[0]) > 2
                       and ("--output".startswith(w.text.split("=", 1)[0])
                            or w.text.startswith("--output")) for w in words)
    if words[0].text == "gh":
        return len(words) > 2 and words[1].text == "pr" and words[2].text in COMPANION_GH_PR
    return words[0].text in COMPANION_PROGRAMS


def command_decision(cmd: Simple, directory: Optional[str], nested: bool) -> Tuple[str, str]:
    """Rule 1 for one simple command run in `directory` (None: unknown)."""
    try:
        why = pushes(cmd, directory)
        if not why:
            return "allow", ""
        if nested:
            return "deny", f"this runs a push inside a command substitution ({why}); {ACCEPTED}"
        if directory is None:
            return "deny", (f"this command pushes ({why}) after changing directory in a way the "
                            "guard can't follow; only one leading `cd <dir> &&` to a literal "
                            f"path is followed. {ACCEPTED}")
        shape = push_shape(cmd)
        if isinstance(shape, str):
            return "deny", f"this command pushes ({why}) but {shape}; {ACCEPTED}"
        chdirs, opts, args = shape
        return push_decision(Push(os.path.join(directory, *chdirs), args, opts))
    except Exception as exc:  # noqa: BLE001  recorded as an ask; a deny elsewhere still wins
        word = cmd.words[0].text if cmd.words else "?"
        return "ask", (f"the push check could not judge `{word}` ({type(exc).__name__}); "
                       "confirm it")


class Push:
    """One accepted `git push`, with what is needed to resolve where it goes."""

    def __init__(self, directory: str, args: List[str], opts: List[str]) -> None:
        self.directory, self.args, self.opts = directory, args, opts


def strip_heads(ref: str) -> str:
    """`refs/heads/main` → `main`."""
    return ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref


def strip_remote(ref: str) -> str:
    """`origin/release/x` → `release/x`: only the first segment is the remote."""
    return ref.split("/", 1)[1] if "/" in ref else ref


def push_decision(push: Push) -> Tuple[str, str]:
    """('deny' | 'ask' | 'allow', reason) for one `git push`."""
    d, opts = push.directory, push.opts
    force, tags, delete, positional, i = False, False, False, [], 0
    while i < len(push.args):
        arg = push.args[i]
        if arg == "--":  # everything after it is the repository and refspecs, never an option
            positional += push.args[i + 1:]
            break
        name = arg.partition("=")[0]
        if name in EVERYTHING_FLAGS:
            return "deny", f"`git push {arg}` updates protected branches too"
        cluster = SHORT_CLUSTER.fullmatch(arg)
        if cluster:
            force = force or "f" in cluster.group(1)
            delete = delete or "d" in cluster.group(1)
            if cluster.group(2) == "":  # `-o value` / `-fo value`: skip the value
                i += 1
        elif name in FORCE_LONG:
            force = True
        elif name in ("--delete", "--no-delete"):
            delete = name == "--delete"
        elif name in ("--tags", "--no-tags"):
            tags = name == "--tags"  # the last one wins
        elif not arg.startswith("-"):
            positional.append(arg)
        i += 1
    current = git(d, "rev-parse", "--abbrev-ref", "HEAD", opts=opts)
    remote = (positional[0] if positional
              else (current and git(d, "config", "--get", f"branch.{current}.pushRemote", opts=opts))
              or git(d, "config", "--get", "remote.pushDefault", opts=opts)
              or (current and git(d, "config", "--get", f"branch.{current}.remote", opts=opts))
              or "origin")
    refspecs = positional[1:]
    configured = False
    # remote.<name>.mirror makes every push to that remote a mirror push.
    if (git(d, "config", "--bool", "--get", f"remote.{remote}.mirror", opts=opts) or "") == "true":
        return "deny", (f"remote.{remote}.mirror is set, so this is a mirror push, which updates "
                        "protected branches too")
    mapping = (git(d, "config", "--get-all", f"remote.{remote}.push", opts=opts) or "").split()
    upstream_mode = (git(d, "config", "--get", "push.default", opts=opts) or "").lower() in (
        "upstream", "tracking")
    # `--tags` is itself a refspec (refs/tags/*): with no other on the command line, git
    # pushes only tags and uses neither remote.<name>.push nor push.default.
    tags_only = tags and not refspecs
    if not refspecs and not tags_only:
        # With no refspec on the command line, git uses `remote.<remote>.push` if set (from
        # the repo config or this command's `-c`), and only otherwise push.default.
        listed = git(d, "config", "--get-all", f"remote.{remote}.push", opts=opts)
        if listed:
            refspecs, configured = listed.splitlines(), True
    targets: List[str] = []
    deletions: List[str] = []  # `:dst` refspecs, or every target under --delete
    if refspecs:
        for spec in refspecs:
            if spec.startswith("+"):
                force, spec = True, spec[1:]
            if spec == ":":
                return "deny", "the `:` refspec pushes every matching branch, including protected ones"
            if "*" in spec:
                return "deny", f"the wildcard refspec `{spec}` can't be resolved to concrete branches"
            src, _, dst = spec.partition(":")
            if not src and dst:
                deletions.append(dst)
            if not dst and src in ("HEAD", "@"):
                dst = current or src
            if not dst and not configured and not delete:
                # A source named alone goes where a remote.<name>.push entry for that source
                # maps it, or, under push.default=upstream, to that branch's upstream.
                branch = strip_heads(src if src not in ("HEAD", "@") else current or "")
                for entry in mapping:
                    from_, _, to = entry.lstrip("+").partition(":")
                    # git matches the entry's source as written: `HEAD:…` maps `HEAD`, not
                    # the branch it points at.
                    if from_ in ("HEAD", "@"):
                        if to and src in ("HEAD", "@"):
                            targets.append(to)
                        continue
                    from_ = strip_heads(from_)
                    head, star, tail = from_.partition("*")
                    if not to:
                        continue
                    if not star and from_ == branch:
                        targets.append(to)
                    elif star and branch.startswith(head) and branch.endswith(tail):
                        targets.append(to.replace("*", branch[len(head):len(branch) - len(tail)]))
                if upstream_mode and branch:
                    targets.append(strip_heads(git(d, "config", "--get", f"branch.{branch}.merge",
                                                   opts=opts) or ""))
            targets.append(dst or src)
    elif not tags_only:
        # A bare push goes to @{push} (the same-named branch or the upstream, by push.default),
        # so check both @{push} and @{upstream}: `git -c push.default=upstream push` reaches
        # the upstream even where the plain config makes @{push} unresolvable. A feature
        # branch that tracks main is refused here; plain git would refuse that push anyway.
        if (git(d, "config", "--get", "push.default", opts=opts) or "").lower() == "matching":
            return "deny", ("push.default=matching pushes every branch that exists on both "
                            "ends, protected ones included")
        for spec in ("@{push}", "@{upstream}"):
            where = git(d, "rev-parse", "--abbrev-ref", "--symbolic-full-name", spec, opts=opts)
            if where and "/" in where:
                targets.append(strip_remote(where))
        if current and current != "HEAD":
            targets.append(current)
            # The configured upstream, even when it was never fetched (no tracking ref, so
            # @{upstream} doesn't resolve).
            targets.append(strip_heads(git(d, "config", "--get", f"branch.{current}.merge",
                                           opts=opts) or ""))
    # Exempt only a configured remote, every one of whose push URLs (after insteadOf and
    # pushInsteadOf rewriting) is the artifacts repo; a raw URL or path is never exempt.
    urls = (git(d, "remote", "get-url", "--push", "--all", remote, opts=opts) or "").split()
    exempt = bool(urls) and all(is_artifacts_url(u) for u in urls)
    hit = [] if exempt else [t for t in targets if is_protected(t)]
    if delete:
        deletions += targets
    gone = sorted({t for t in deletions if is_protected(t)})
    if exempt and gone:
        # The exemption is for direct commits; deleting a protected-looking branch there asks,
        # like a force push.
        return "ask", (f"this deletes {', '.join(gone)} in the artifacts repo; deleting a "
                       "branch asks a person first (adapter policy)")
    if hit:
        how = f" (via the configured remote.{remote}.push refspec)" if configured else ""
        return "deny", (f"this push updates {', '.join(sorted(set(hit)))}{how}. AGENTS.md DO NOT "
                        "8: changes reach main, preview/* and release/* only through a pull request")
    if force:
        return "ask", ("force push rewrites a branch other PRs may be stacked on; this adapter "
                       "asks a person first (adapter policy, not a DO NOT 8 rule)")
    return "allow", ""


# Over ten times the largest SFDMU plan in the repo. Plans are parsed only up to this size,
# before and after the edit, so the parse stays well inside the hook's timeout.
MAX_PLAN_BYTES = 1 << 20


class Unreadable(Exception):
    """The current plan exists but cannot be judged (not a regular UTF-8 file, or too large)."""


def current_text(path: str) -> str:
    """The text of `path` ("" if there is no such file), with line endings read as read_text()
    reads them (Claude Code matches edits against LF text). Raises Unreadable for a file that is
    there but cannot be judged. Never blocks: a FIFO or device would hold the hook past its
    timeout, which lets the tool call through unchecked."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0))
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as exc:  # ValueError: a NUL byte, or a lone surrogate
        raise Unreadable(type(exc).__name__) from exc
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Unreadable("not a regular file")
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(MAX_PLAN_BYTES + 1)
        if len(data) > MAX_PLAN_BYTES:
            raise Unreadable(f"larger than {MAX_PLAN_BYTES} bytes")
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, ValueError) as exc:  # UnicodeDecodeError is a ValueError
        raise Unreadable(type(exc).__name__) from exc
    finally:
        os.close(fd)


def text_change(tool: str, tool_input: dict, path: str) -> Tuple[str, Optional[str], str, str]:
    """(whole file before, whole file after or None, snippet before, snippet after) for a Write,
    Edit or MultiEdit of `path`. `after` is None when the edit cannot be replayed: the snippets
    are then compared instead. Raises Unreadable when the result would exceed MAX_PLAN_BYTES,
    predicting a replay's size before building it."""
    before = current_text(path)
    utf8 = lambda s: len(s.encode("utf-8"))  # noqa: E731
    too_large = Unreadable(f"the edited plan would be larger than {MAX_PLAN_BYTES} bytes")
    if tool == "Write":
        after: Optional[str] = tool_input.get("content") or ""
        if utf8(after) > MAX_PLAN_BYTES:
            raise too_large
        return before, after, before, after
    edits = [tool_input] if tool == "Edit" else (tool_input.get("edits") or [])
    after, size = before, utf8(before)
    for edit in edits:
        old, new = edit.get("old_string") or "", edit.get("new_string") or ""
        if after is None or not old or old not in after:
            after = None  # the edit can't be replayed here; fall back to the snippets
            continue
        times = after.count(old) if edit.get("replace_all") else 1
        size += times * (utf8(new) - utf8(old))
        if size > MAX_PLAN_BYTES:
            raise too_large
        after = after.replace(old, new) if edit.get("replace_all") else after.replace(old, new, 1)
    return (before, after, "".join(e.get("old_string") or "" for e in edits),
            "".join(e.get("new_string") or "" for e in edits))


def destructive_objects(text: str) -> Optional[Dict[Tuple[str, int], Tuple[bool, Optional[str]]]]:
    """{(object, nth occurrence): (deleteOldData on, operation)} for an SFDMU plan, or None."""
    sys.path.insert(0, str(CHECKOUT / "scripts"))
    try:
        import sfdmu_export as sfdmu  # noqa: PLC0415  (the checkout's own parsers)
    except Exception:  # noqa: BLE001  any failure falls back to the text comparison, which asks
        return None
    finally:
        if str(CHECKOUT / "scripts") in sys.path:
            sys.path.remove(str(CHECKOUT / "scripts"))
    try:
        return _objects(sfdmu, json.loads(text))
    except Exception:  # noqa: BLE001  a plan shape the parsers choke on: same fallback
        return None


def _objects(sfdmu, plan) -> Optional[Dict[Tuple[str, int], Tuple[bool, Optional[str]]]]:
    if not isinstance(plan, dict):
        return None
    seen: Dict[str, int] = {}
    out: Dict[Tuple[str, int], Tuple[bool, Optional[str]]] = {}
    for object_set in sfdmu.normalize_object_sets(plan):
        objects = object_set.get("objects") if isinstance(object_set, dict) else None
        for obj in objects if isinstance(objects, list) else []:
            if not isinstance(obj, dict):
                continue
            name = sfdmu.extract_object_name(obj.get("query")) or "?"
            nth = seen[name] = seen.get(name, -1) + 1
            out[(name, nth)] = (sfdmu.is_js_truthy(obj.get("deleteOldData")),
                                sfdmu.resolve_operation(obj.get("operation")))
    return out


def is_sfdmu_plan(path: str) -> bool:
    return "datasets/" in path.replace(os.sep, "/") and path.endswith(".json")


def sfdmu_decision(before: str, after: Optional[str], old: str, new: str) -> Tuple[str, str]:
    now = destructive_objects(after) if after is not None else None
    was = (destructive_objects(before) if before else {}) if now else None
    # A document that parses but declares no objects isn't a plan the parsers understand, so
    # it gets the conservative text comparison below rather than a vacuous "nothing changed".
    if was is not None and now:
        prior = lambda key: was.get(key, (False, None))  # noqa: E731
        newly_deleting = [k[0] for k, (deletes, _) in now.items()
                          if deletes and not prior(k)[0]]
        flipped = [k[0] for k, (_, op) in now.items()
                   if op == "insert" and prior(k)[1] == "upsert"]
        if newly_deleting:
            return "ask", (f'this edit turns on "deleteOldData" for {", ".join(newly_deleting)}, '
                           "which deletes every existing record before inserting. AGENTS.md "
                           "CRITICAL rule: explain why Upsert cannot work and get explicit "
                           "approval")
        if flipped:
            return "ask", (f"this edit flips {', '.join(flipped)} from Upsert to Insert. "
                           "AGENTS.md CRITICAL rule: on SFDMU 5.6.4+ Upsert works; explicit "
                           "approval is required")
        return "allow", ""
    # The plan doesn't parse (mid-edit), has no objects, or the edit can't be replayed: compare
    # the edited text itself, and ask whenever it adds a destructive marker or an Insert where
    # an Upsert was.
    count = lambda rx, s: len(rx.findall(s))  # noqa: E731
    if count(DELETE_OLD_DATA, new) > count(DELETE_OLD_DATA, old) or (
            count(OP_INSERT, new) > count(OP_INSERT, old) and count(OP_UPSERT, old)):
        return "ask", ("this SFDMU plan edit can't be compared object by object (the plan "
                       "doesn't parse, or the edit can't be replayed), and it adds deleteOldData "
                       "or an Insert where an Upsert was. AGENTS.md CRITICAL rule: explicit "
                       "approval is required")
    return "allow", ""


# Top-level names the private artifacts repo allows (its README and tools/check_layout.py are
# authoritative; this copy only has to stop agents creating new top-level entries).
ARTIFACTS_ROOT = frozenset({
    "README.md", "MOVED.tsv", ".gitignore", ".ignore", ".githooks", "tools", "inbox", "topics",
    "archive", "reports", "todos", "todo-audit", "memory",
})
# The private repository's own machinery: its git dir, the hooks it runs (core.hooksPath) and the
# layout check they call. A write there can switch that backstop off, so it asks.
ARTIFACTS_TOOLING = (".git", ".githooks", "tools")
ARTIFACTS_HINT = ("file it under todos/attachments/<id>/, an existing topics/<slug>/, or else "
                  "inbox/<yyyy-mm-dd>-<name>; do not invent a topic "
                  "(.cursor/rules/analysis-artifacts.mdc)")
# An implementation limit, not part of the contract: Linux PATH_MAX (4096 bytes) allows no deeper
# path, and it keeps every scan below short.
MAX_JUDGED_COMPONENTS = 4096


def resolve_path(path: str, cwd: str) -> str:
    """`path` as Claude Code hands it to hooks: absolute, `~` expanded, normalised. It already
    is; anything else is resolved the same way, lexically (links are not followed)."""
    return os.path.abspath(os.path.join(cwd, os.path.expanduser(path)))


def artifacts_decision(path: str, cwd: str) -> Tuple[str, str]:
    """Rule 4."""
    if not path:
        return "allow", ""
    resolved = resolve_path(path, cwd)
    if resolved.count(os.sep) > MAX_JUDGED_COMPONENTS:
        return "ask", (f"`{path}` is deeper than {MAX_JUDGED_COMPONENTS} components, so the "
                       "private-tree check does not judge it; confirm where it lands")
    parts = Path(resolved).parts
    # Every `.agents/artifacts*` pair the path names (casefold(): a case or Unicode case-fold
    # variant is the tree on a case-insensitive disk and a different folder on a sensitive one).
    pairs = [i for i in range(len(parts) - 1) if parts[i].casefold() == ".agents"
             and parts[i + 1].casefold().startswith("artifacts")]
    if not pairs:
        return "allow", ""
    # Only inside a git work tree can a misplaced folder reach a commit: find the shallowest
    # directory with a `.git`.
    repo = next((k for k, d in enumerate(accumulate(parts[:pairs[-1]], os.path.join), 1)
                 if os.path.exists(os.path.join(d, ".git"))), None)
    if repo is None:
        return "allow", ""
    i = next(i for i in pairs if i >= repo)  # the outermost: a tree inside the clone is a folder
    name = parts[i] + "/" + parts[i + 1]
    if name != ".agents/artifacts":
        return "deny", (f"`{name}` is not `.agents/artifacts` exactly, so it is not the private "
                        "repository: nothing written there is versioned, and a forced add would "
                        "publish it. Write inside `.agents/artifacts/` itself, and keep backups "
                        "outside the repository")
    tree = Path(*parts[:i + 2])
    if not os.path.exists(tree.parent.parent / ".git"):
        return "deny", (f"`{tree}` is below the repository root; only the repo-root "
                        "`.agents/artifacts/` is the private tree, so nothing written there is "
                        "versioned with it")
    if not os.path.isdir(tree):  # a public contributor's checkout, or a worktree without one
        return "deny", ("`.agents/artifacts/` (the private repository) is not cloned in this "
                        "checkout; do not create it. Maintainers clone it here (todo-tracker "
                        "skill, First run); otherwise use $TMPDIR for scratch, or say where the "
                        "content should live")
    if not os.path.exists(tree / ".git"):  # a clone is a repository of its own
        return "deny", (f"`{tree}` is not the private clone (a git repository of its own), so "
                        "nothing written there is versioned; replace it with a clone "
                        "(todo-tracker skill, First run), or use $TMPDIR for scratch")
    placement = _placement(parts[i + 2:], tree)
    # Where the write finally lands, links resolved: a link inside the clone can lead out of it,
    # into the public checkout. Only the end state is judged, so it asks rather than refuses.
    clone = os.path.realpath(tree)
    if placement[0] != "deny" and os.path.commonpath([os.path.realpath(resolved), clone]) != clone:
        reason = ("this path is spelled inside `.agents/artifacts/` but a link resolves it outside "
                  "the private clone, so the file would not be private. Confirm where it lands")
        return "ask", reason + (f". Also: {placement[1]}" if placement[0] == "ask" else "")
    return placement


def _placement(rest: Tuple[str, ...], tree: Path) -> Tuple[str, str]:
    """Where a write lands in the clone, by the top-level entry it names: the name itself, or
    a case variant that the disk resolves to an existing entry (`ARCHIVE/` on a
    case-insensitive disk). A variant that does not exist would be a new entry."""
    if not rest:
        return "allow", ""
    top = rest[0]
    # Fold only to classify an existing entry: an existing `README.md` stays itself below.
    known = top.casefold() if os.path.lexists(tree / top) else top
    if known in ARTIFACTS_TOOLING:
        return "ask", ("this changes the private repository's own tooling (`.git/`, `.githooks/` "
                       "or `tools/`), which runs its pre-commit layout check. Confirm it is "
                       "deliberate")
    if known == "archive":
        return "ask", ("this writes under `.agents/artifacts/archive/`, which is frozen history "
                       "(moves and per-entry READMEs only). Confirm it is a deliberate archive "
                       "edit")
    if top not in ARTIFACTS_ROOT and not os.path.lexists(tree / top):
        return "deny", (f"`{top}` would be a new top-level entry of `.agents/artifacts/`, whose "
                        f"top level is closed; {ARTIFACTS_HINT}")
    return "allow", ""


def stop_file(cwd: str) -> Optional[str]:
    """Why a loop agent must stop now, or None. Interactive sessions never stop here."""
    if not os.environ.get("LOOP_ROLE"):
        return None
    run_dir = os.environ.get("LOOP_RUN_DIR")
    if run_dir and (Path(run_dir) / "STOP").exists():
        return f"this run's stop file is set ({run_dir}/STOP): a cancel was requested for this run"
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if common and (Path(common).parent / ".loop" / "STOP").exists():
        return "the workstation's kill switch is on (.loop/STOP)"
    return None


def respond(decision: str, reason: str) -> int:
    if decision == "deny":
        print(f"Blocked: {reason}.", file=sys.stderr)
        return 2
    if decision == "ask":
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }}))
    return 0


def decide(event: dict) -> Tuple[str, str]:
    tool = event.get("tool_name") or ""
    tool_input = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    stop = stop_file(cwd)
    if stop:
        return "deny", f"{stop}. Make no more tool calls; say where you got to and stop"
    if tool == "Bash":
        return bash_decision(tool_input.get("command") or "", cwd)
    if tool == "NotebookEdit":
        return artifacts_decision(tool_input.get("notebook_path") or "", cwd)
    if tool not in ("Write", "Edit", "MultiEdit"):
        return "allow", ""
    path = tool_input.get("file_path") or ""
    placement = artifacts_decision(path, cwd)
    if placement[0] == "deny":
        return placement
    # Rule 2 reads the current file only for an SFDMU plan, the one case it judges, and only
    # through current_text(), which cannot block.
    try:
        plan = resolve_path(path, cwd)
        sfdmu = (sfdmu_decision(*text_change(tool, tool_input, plan)) if is_sfdmu_plan(plan)
                 else ("allow", ""))
    except Unreadable as exc:
        sfdmu = ("ask", f"the SFDMU plan check cannot compare this edit ({exc}); confirm it adds "
                        "no deleteOldData and no Insert where an Upsert was")
    asks = [reason for decision, reason in (placement, sfdmu) if decision == "ask"]
    return ("ask", ". Also: ".join(asks)) if asks else ("allow", "")


def main() -> int:
    # Bytes decoded as UTF-8, whatever the locale: Claude Code sends UTF-8 JSON, and a locale
    # codec (cp1252 on a Windows pipe) can fail on it and skip every rule.
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if not isinstance(event, dict):
            raise ValueError("not a JSON object")
        decision = decide(event)
    except Exception as exc:  # an unreadable event or a guard bug: ask, never fail open
        decision = ("ask", f"the guard hook could not judge this tool call "
                           f"({type(exc).__name__}); confirm it")
    return respond(*decision)


if __name__ == "__main__":
    sys.exit(main())
