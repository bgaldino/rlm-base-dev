#!/usr/bin/env python3
"""write_connector_config.py — write a folder's .mcp.json so an agent opened there
gets the org's MCP servers with no hand-wiring.

    python3 "<skill_dir>/scripts/write_connector_config.py" --target-org <sf-alias>              # into $PWD
    python3 "<skill_dir>/scripts/write_connector_config.py" --target-org <sf-alias> <dir> [dir…] # into each
    python3 "<skill_dir>/scripts/write_connector_config.py" --target-org <sf-alias> --prime      # …and warm the cache

Org access: reads.
It writes the .mcp.json of each folder you name, and mcp_org.py's file in your home folder.

Exit 0 when done, 1 when the org could not be read, a file was left unwritten or --prime failed, 2 for wrong options, no
`sf` CLI or an org that nobody is signed in to.

WHY A PROJECT-SCOPED FILE AT ALL
    A .mcp.json auto-loads for the directory the agent opens, so there is no scope or
    directory mismatch to fight. But it needs an ABSOLUTE path to the proxy plus the
    org's resolved environment, and hand-writing that is the most error-prone step in
    the whole setup — a wrong path fails as a silent "no MCP server" rather than an
    error. Everything here is derived instead: the proxy path from this file's location,
    and the org's address (the proxy's --instance), SF_CID and RLM_MCP_AUTH_DIR from mcp_org.py.

AUTH MODE
    PKCE by default, which needs `mcp_auth.py login --instance <address>` once per
    workstation. With
    SF_AUTH_MODE=client_credentials exported AND a consumer secret available (SF_CSEC, or
    cached in the org profile), the file is written for client_credentials instead: no
    browser login, no Keychain, no cached refresh token. That is opt-in because the
    shipped ECA has the client credentials flow off; enable it in Setup first.

    The gateway base is the org-pinned form derived from the instance URL
    (mcp_org.gateway_bases), so the file targets exactly one org.

ONE SERVER, NO PROXY
    The proxy exists to fan the hosted server and the custom one into a single
    connector. With the custom server off (RLM_MCP_CUSTOM_SERVER=0, or SF_MCP_SERVERS
    naming one server) and PKCE auth, the file instead points the client straight at
    that server over HTTP with the ECA's consumer key, and the client runs the OAuth
    login itself on localhost:8080 (a callback the ECA registers). No proxy, no
    `mcp_auth.py login`, no --prime. client_credentials still goes through the proxy,
    which is what mints those tokens.

    .mcp.json is gitignored on purpose. With a secret in it, that matters more, not less.
    Never commit one.
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    import mcp_org  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode
PROXY = str(HERE / "mcp_multiplex_proxy.py")

# One connector name, because the proxy is what fans several upstream servers into it.
CONNECTOR_NAME = "revenue-cloud"
# Direct (no-proxy) mode: the ECA registers http://localhost:8080/callback exactly.
DIRECT_CALLBACK_PORT = 8080


def resolve(alias):
    """Resolve in-process (not via `mcp_org.py json`): the secret is never printed, so it
    cannot be read from a subprocess's stdout -- ask mcp_org for it directly."""
    resolved = mcp_org.resolve(alias)
    resolved["consumer_secret"] = mcp_org.get_consumer_secret(alias)
    return resolved


def build_env(resolved):
    env = {
        "RLM_MCP_SETTINGS_FOR": resolved["instance"],
        "SF_CID": resolved["consumer_key"],
        "SF_USER_ID": resolved["user_id"],
        "SF_MCP_BASES": resolved["bases"],
        "SF_MCP_SERVERS": resolved["servers"],
        "RLM_MCP_AUTH_DIR": resolved["auth_dir"],
        # Blank out a singular override from the launching shell: the proxy prefers it to
        # SF_MCP_BASES, and it may belong to another org. When it applied to this one,
        # SF_MCP_BASES above already carries it (mcp_org.gateway_bases).
        "SF_MCP_BASE": "",
    }
    if resolved.get("client_credentials") and resolved.get("consumer_secret"):
        env["SF_CSEC"] = resolved["consumer_secret"]
        env["SF_AUTH_MODE"] = "client_credentials"
    return env


def _write_private(path, text):
    """Create `path` as 0600 from the first byte (mkstemp temp in the same dir + atomic
    os.replace), so a secret in it is never readable at the process umask and an existing
    looser-mode file is replaced rather than rewritten in place."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".mcp-", suffix=".part")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def servers(resolved):
    return [s.strip() for s in resolved["servers"].split(",") if s.strip()]


def is_direct(resolved, env):
    """One upstream and PKCE: connect the client to it directly, without the proxy."""
    return len(servers(resolved)) == 1 and "SF_CSEC" not in env


def sign_in(resolved):
    """The two commands that sign in to this org from any shell."""
    resolver, auth = (shlex.quote(str(HERE / name)) for name in ("mcp_org.py", "mcp_auth.py"))
    return (f'eval "$(python3 {resolver} env --target-org {shlex.quote(resolved["alias"])})", then '
            f'python3 {auth} login --instance {resolved["instance"]}')


def proxy_entry(instance, env):
    """The two empty values keep out a secret and a mode that the client's shell has for another org."""
    return {"command": sys.executable, "args": [PROXY, "--instance", instance],
            "env": {"SF_CSEC": "", "SF_AUTH_MODE": "", **env}}


def direct_entry(resolved):
    """HTTP entry for the single server. The first gateway base is the most specific one
    (mcp_org.gateway_bases); a multi-base org has no proxy here to probe the others."""
    base = resolved["bases"].split(",")[0].strip().rstrip("/")
    return {"type": "http", "url": f"{base}/{servers(resolved)[0]}",
            "oauth": {"clientId": resolved["consumer_key"],
                      "callbackPort": DIRECT_CALLBACK_PORT}}


def _existing_config(path):
    """The current .mcp.json, so only this connector's entry is replaced and other
    connectors and settings survive. Refuses a file it cannot parse rather than drop it."""
    try:
        with open(path) as handle:
            text = handle.read()
    except FileNotFoundError:
        text = ""
    except OSError as e:
        raise SystemExit(f"FATAL: cannot read {path}: {e.strerror}. It was left unchanged.")
    if not text.strip():
        return {"mcpServers": {}}
    try:
        config = json.loads(text)
    except ValueError:
        config = None
    if not isinstance(config, dict) or not isinstance(config.setdefault("mcpServers", {}), dict):
        raise SystemExit(f"FATAL: {path} is not a JSON object with an mcpServers object;\n"
                         f"       fix or move it, then re-run. It was left unchanged.")
    return config


def write_config(directory, entry):
    target = os.path.abspath(directory)
    if not os.path.isdir(target):
        raise SystemExit(f"FATAL: not a directory: {target}")

    path = os.path.join(target, ".mcp.json")
    config = _existing_config(path)
    before = config["mcpServers"].get(CONNECTOR_NAME)
    before = before.get("env") if isinstance(before, dict) else None
    secret = before.get("SF_CSEC") if isinstance(before, dict) else None
    if secret and secret != entry.get("env", {}).get("SF_CSEC"):
        raise SystemExit(
            f"FATAL: {path} holds a consumer secret, maybe the only copy, and this run would write over it.\n"
            f"       The file was left unchanged. For the same org: in a new shell, export\n"
            f"       SF_AUTH_MODE=client_credentials and SF_CSEC=<that secret>, and run this again. For another\n"
            f"       org, a new secret or a browser sign-in: take the {CONNECTOR_NAME} entry out of the file first."
        )
    config["mcpServers"][CONNECTOR_NAME] = entry
    try:
        _write_private(path, json.dumps(config, indent=2))
    except PermissionError:
        # Some agent harnesses specifically forbid an agent from writing any .mcp.json,
        # as a guard against an agent rewiring its own connectors. A human running the
        # same command in a normal shell writes it fine.
        raise SystemExit(
            f"FATAL: cannot write {path} — the agent harness blocks agents from writing\n"
            f"       .mcp.json. Run this same command yourself in a normal terminal, then\n"
            f"       reopen the agent on that folder."
        )
    return path


def main(argv):
    parser = argparse.ArgumentParser(prog="write_connector_config.py", description=__doc__, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target-org", metavar="ALIAS", required=True, action=mcp_org.OneOrg,
                        help="the org: an sf CLI alias or username")
    parser.add_argument("folders", nargs="*", metavar="folder", help="where to write .mcp.json (default: the current folder)")
    parser.add_argument("--prime", action="store_true", help="fetch each server's tool list into the proxy's cache too")
    args = parser.parse_args(argv[1:])

    alias = args.target_org
    print(f"org: {alias}", file=sys.stderr)
    directories = args.folders or [os.getcwd()]

    resolved = resolve(alias)
    env = build_env(resolved)
    direct = is_direct(resolved, env)
    if not direct and not os.path.exists(PROXY):
        raise SystemExit(f"FATAL: proxy not found at {PROXY}")
    entry = direct_entry(resolved) if direct else proxy_entry(resolved["instance"], env)

    print(f"  org {resolved['alias']} ({resolved['org_id']})  ->  {resolved['instance']}")
    if direct:
        print(f"  server {entry['url']}  (direct, no proxy)")
        if "," in resolved["bases"]:
            print(f"  NOTE: this org has fallback gateway bases ({resolved['bases']}); without\n"
                  f"        the proxy only the first is used. If the client cannot connect,\n"
                  f"        export SF_MCP_BASES=<the base that works> and re-run.")
    else:
        print(f"  gateway {resolved['bases']}")
        print(f"  servers {resolved['servers']}")
    if "SF_CSEC" in env:
        auth = "client_credentials (no login needed)"
    elif direct:
        auth = f"PKCE, the client logs in on first use (callback localhost:{DIRECT_CALLBACK_PORT})"
    else:
        auth = f"PKCE (needs one sign-in: {sign_in(resolved)})"
    print(f"  auth: {auth}")
    written = []
    for directory in directories:   # one line each, at once: a later folder may stop the run
        written.append(write_config(directory, entry))
        print(f"  wrote {written[-1]}")

    if args.prime and direct:
        print("  --prime skipped: it warms the proxy's cache, and there is no proxy here.")
    elif args.prime:
        print("  priming tool-list cache…")
        proxy_env = dict(os.environ, **env)
        if "SF_CSEC" not in env:
            proxy_env.pop("SF_CSEC", None)
            proxy_env.pop("SF_AUTH_MODE", None)
        code = subprocess.run(
            [sys.executable, PROXY, "--prime", "--instance", resolved["instance"]], env=proxy_env
        ).returncode
        if code != 0:
            print(
                f"  prime FAILED — sign in first: {sign_in(resolved)}. Then check the gateway."
            )
            return code

    print(
        f"""
  Next: QUIT the agent and REOPEN it on {os.path.dirname(written[0])}
  Connectors do not hot-reload, and a folder without a .mcp.json loads none at all."""
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
