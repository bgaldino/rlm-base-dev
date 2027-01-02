#!/usr/bin/env python3
"""
Offline security invariants for the scripts of the mcp-integration skill (no org, no network, no real secrets).

    python tests/test_mcp_scripts_security.py

Covers: secret-bearing files are created 0600 (even over a pre-existing 0644 file),
no command prints a consumer secret, a repointed alias drops the old org's cached secret,
a new org id (a refreshed sandbox) re-resolves the cached user id and consumer key,
refresh is lock-serialised and re-reads the stored token, a transient refresh failure
keeps the cache and starts no sign-in, `login` fails when no refresh token was cached,
`logout`, `login` and `token` exit 1 with one exact FAIL line, naming no command output, when the
store cannot be read or changed or the token file is a link (left unchanged), `logout` waits for a refresh,
the proxy returns a JSON-RPC error (not a doomed tools/call) after a failed upstream initialize or a non-JSON-RPC
upstream answer, reopens an upstream once on a session 404, and picks the response out of an SSE stream; the host probe
prefers a base that serves the first upstream, falls back to later upstreams, re-mints once on 401, reports a dead token as an auth error (not unreachable hosts), backs
off after a failure, and a cold-cache upstream that fails contributes no tools; a stale
tool-list cache is refetched, kept when the refetch fails (once per process), and never
replaced by an empty list.
"""
import io
import contextlib
import importlib
import json
import os
import shlex
import stat
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MCP = REPO / "skills" / "mcp-integration" / "scripts"
sys.path.insert(0, str(MCP))

SECRET = "SUPERSECRET-consumer-value-123"
SUITE_HOME = None   # the temporary HOME main() pins for the whole suite


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("mcp scripts security")
check = harness.check


def mode(p):
    return stat.S_IMODE(os.stat(p).st_mode)


def capture(fn, *a, **k):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rv = fn(*a, **k)
        except SystemExit as e:
            rv = e.code
    return rv, out.getvalue(), err.getvalue()


# A successful MCP initialize answer; the proxy opens or picks nothing without one.
INIT_OK = json.dumps({"jsonrpc": "2.0", "id": 0, "result": {"protocolVersion": "2025-06-18"}})
INIT_ERR = json.dumps({"jsonrpc": "2.0", "id": 0, "error": {"code": -32602, "message": "Unsupported protocol version"}})


def load(name, env, instance=None):
    for k in ("RLM_MCP_SETTINGS_FOR", "SF_INSTANCE", "SF_CID", "SF_USER_ID", "SF_CSEC", "SF_AUTH_MODE", "SF_MCP_BASES", "SF_MCP_BASE", "SF_MCP_SERVERS",
              "RLM_MCP_CUSTOM_SERVER", "RLM_MCP_ORG", "RLM_MCP_ECA", "RLM_MCP_PROFILES", "RLM_MCP_STATE", "RLM_MCP_AUTH_DIR"):
        os.environ.pop(k, None)
    os.environ.update(env)
    sys.modules.pop(name, None)
    for dep in ("mcp_org", "mcp_auth"):  # imported by the others; reload under this env too
        sys.modules.pop(dep, None)
    module = importlib.import_module(name)
    if instance:  # what the scripts take from --instance
        sys.modules["mcp_auth"].INSTANCE = instance
    return module


def test_mcp_org(tmp):
    prof = os.path.join(tmp, "orgs.json")
    Path(prof).write_text("{}")
    os.chmod(prof, 0o644)
    ro = load("mcp_org", {"RLM_MCP_PROFILES": prof, "SF_CSEC": SECRET})
    umask = os.umask(0o022)
    try:
        # sf CLI + metadata retrieve stubbed out
        state = {"inst": "https://a.example.com", "id": "00DA"}
        state.update(user="005U", username="u")
        user_calls = []
        ro._sf_json = lambda args: (
            user_calls.append(1) or {"status": 0, "result": {
                "id": state["user"], "username": state["username"], "accessToken": "CLI-TOKEN"}}
            if "user" in args else {"status": 0, "result": {
                "instanceUrl": state["inst"], "id": state["id"], "username": state["username"],
                "apiVersion": "68.0"}})
        ro._retrieve_consumer_key = lambda alias: "KEY-" + state["id"]
        r = ro.resolve("al")
        check("mcp_org profile file is 0600 (replaced a 0644 file)", mode(prof) == 0o600, oct(mode(prof)))
        check("resolve() carries the alias's user id and keys the Keychain on it",
              r["user_id"] == "005U" and r["keychain_account"].endswith("|005U"), str(r))
        ro.resolve("al")
        check("the user id is cached, not looked up on every resolve", user_calls == [1], str(user_calls))
        real_sf = ro._sf_json
        ro._sf_json = lambda args: {"status": 1, "result": {}}
        rv, _, _ = capture(ro._user_id, "al")
        ro._sf_json = real_sf
        check("an unreadable user id fails the resolve", isinstance(rv, str) and "user id" in rv, str(rv))
        _, out, _ = capture(ro.main, ["mcp_org.py", "env", "--target-org", "al"])
        check("env exports SF_USER_ID", "export SF_USER_ID='005U'" in out, out)
        printed = "".join("".join(capture(ro.main, ["mcp_org.py", c, "--target-org", "al"])[1:]) for c in ("json", "show", "env"))
        check("the CLI's access token is never printed or saved",
              "CLI-TOKEN" not in printed + Path(prof).read_text())
        # The alias re-pointed at another user of the same org: a new lookup and a new key.
        state.update(user="005V", username="v")
        rv = ro.resolve("al")
        check("an alias re-pointed at another user of the org gets that user's key",
              rv["user_id"] == "005V" and rv["keychain_account"].endswith("|005V")
              and json.load(open(prof))["al"]["user_id"] == "005V", str(rv))
        # A renamed username (same user) is saved, so it is looked up once, not every time.
        state.update(username="v2")
        ro.resolve("al"); user_calls.clear(); ro.resolve("al")
        check("a renamed username is saved and not looked up again",
              user_calls == [] and json.load(open(prof))["al"]["username"] == "v2", str(user_calls))
        # A refreshed sandbox: same username and host, a new org id and new user ids.
        state.update(id="00DB", user="005W")
        rv = ro.resolve("al")
        check("a refreshed sandbox (new org id, same username) looks the user and key up again",
              rv["user_id"] == "005W" and rv["consumer_key"] == "KEY-00DB"
              and json.load(open(prof))["al"]["org_id"] == "00DB", str(rv))
        state.update(id="00DA", user="005U", username="u")
        ro.resolve("al")
        user_calls.clear()
        ro2 = load("mcp_org", {"RLM_MCP_PROFILES": "rel/orgs.json", "SF_CSEC": SECRET})
        check("a relative RLM_MCP_PROFILES resolves against the repo root",
              ro2.PROFILES == os.path.join(ro2.REPO_ROOT, "rel", "orgs.json"), ro2.PROFILES)
        os.environ["RLM_MCP_PROFILES"] = prof
        os.environ["RLM_MCP_STATE"] = "rel/state"
        check("a relative RLM_MCP_STATE gives an absolute state dir under the repo root",
              ro.resolve("al")["auth_dir"] == os.path.join(ro.REPO_ROOT, "rel", "state", "00DA"))
        os.environ.pop("RLM_MCP_STATE")
        check("resolve() result carries no secret", SECRET not in json.dumps(r) and "consumer_secret" not in r)
        check("no temp files left behind", [f for f in os.listdir(tmp) if f.startswith(".tmp-")] == [])
        for cmd in ("json", "show", "env"):
            _, out, err = capture(ro.main, ["mcp_org.py", cmd, "--target-org", "al"])
            check(f"mcp_org {cmd} does not print the secret (env var set)", SECRET not in out + err)
        os.environ.pop("SF_CSEC")
        _, out, err = capture(ro.main, ["mcp_org.py", "env", "--target-org", "al"])
        check("env WITHOUT SF_AUTH_MODE=client_credentials emits no jq secret line and unsets SF_CSEC",
              SECRET not in out + err and "jq -r" not in out and "unset SF_CSEC" in out, out)
        check("env does not pin the server list (RLM_MCP_CUSTOM_SERVER stays effective)",
              "SF_MCP_SERVERS" not in out, out)
        os.environ["SF_AUTH_MODE"] = "client_credentials"
        _, out, err = capture(ro.main, ["mcp_org.py", "env", "--target-org", "al"])
        check("env (secret only in profile, client_credentials opted in) emits jq read, not the value",
              SECRET not in out + err and "jq -r" in out and "client_credentials" in out)
        os.environ.pop("SF_AUTH_MODE")
        check("get_consumer_secret reads the cached secret", ro.get_consumer_secret("al") == SECRET)
        # An SF_CSEC eval'd for another org must not be handed out for this one.
        os.environ.update(RLM_MCP_SETTINGS_FOR="https://other.example.com", SF_CSEC="OTHER-ORG-SECRET")
        check("get_consumer_secret ignores an SF_CSEC exported for another org",
              ro.get_consumer_secret("al") == SECRET)
        os.environ["RLM_MCP_SETTINGS_FOR"] = state["inst"]
        check("get_consumer_secret honours an SF_CSEC exported for this org",
              ro.get_consumer_secret("al") == "OTHER-ORG-SECRET")
        os.environ.pop("SF_CSEC")
        # Overrides left over from another org's eval are unset on a switch, not inherited.
        os.environ.update(SF_MCP_SERVERS="x/y", SF_MCP_BASE="https://gw.invalid/a")
        _, out, _ = capture(ro.main, ["mcp_org.py", "env", "--target-org", "al"])
        check("env for the same org keeps its server and base overrides", "unset SF_MCP" not in out, out)
        os.environ["RLM_MCP_SETTINGS_FOR"] = "https://other.example.com"
        _, out, _ = capture(ro.main, ["mcp_org.py", "env", "--target-org", "al"])
        check("env switching orgs unsets the other org's SF_MCP_SERVERS and SF_MCP_BASE",
              "unset SF_MCP_SERVERS SF_MCP_BASE" in out, out)
        os.environ.pop("RLM_MCP_SETTINGS_FOR"); os.environ.pop("SF_MCP_SERVERS"); os.environ.pop("SF_MCP_BASE")
        # alias repointed to another org: old secret must be discarded
        state.update(inst="https://b.example.com", id="00DB")
        r2 = ro.resolve("al")
        check("repointed alias drops the old org's cached secret",
              not r2["has_secret"] and ro.get_consumer_secret("al") is None
              and "consumer_secret" not in json.load(open(prof))["al"])

        # A key cached for another ECA is re-retrieved, then reused.
        pulls = []
        ro._retrieve_consumer_key = lambda alias: pulls.append(ro.ECA_NAME) or "KEY-" + ro.ECA_NAME
        ro.ECA_NAME = "Other_Eca"
        real_update, updates = ro._update_profiles, []
        ro._update_profiles = lambda m: (updates.append(1), real_update(m))[1]
        r3 = ro.resolve("al")
        ro._update_profiles = real_update
        check("resolve() saves the profile through the locked update", updates == [1], str(updates))
        ro.resolve("al")
        check("changing RLM_MCP_ECA re-retrieves the key once",
              pulls == ["Other_Eca"] and r3["consumer_key"] == "KEY-Other_Eca"
              and json.load(open(prof))["al"]["eca"] == "Other_Eca", f"{pulls} {r3['consumer_key']}")
        # A secret another process caches for this alias (same instance + key) while this one
        # is retrieving the key survives: the carry-over reads the map under the lock.
        def racing_retrieve(alias):
            ro._update_profiles(lambda p: p["al"].update(consumer_secret="LATE"))
            return "KEY-" + ro.ECA_NAME
        ro._retrieve_consumer_key = racing_retrieve
        ro.resolve("al", refresh=True)
        check("refresh keeps a secret cached under the lock for the same key",
              json.load(open(prof))["al"].get("consumer_secret") == "LATE")

        # Concurrent resolves for two aliases: B's update waits for A's, so neither is lost.
        if ro.fcntl is not None:
            import threading, time as _t
            done, started = [], threading.Event()
            w = threading.Thread(target=lambda: (
                started.set(), ro._update_profiles(lambda p: p.__setitem__("b", {"x": 1})),
                done.append(1)))
            try:
                with ro._profiles_lock():
                    data = ro._load_profiles()
                    w.start()
                    began = started.wait(5)
                    _t.sleep(0.3)
                    blocked = began and not done
                    data["a"] = {"x": 2}
                    ro._save_profiles(data)
            finally:
                if w.ident is not None:
                    w.join()                # never leave a writer running into the next test
            both = json.load(open(prof))
            check("profile update waits for the profile lock", blocked and done == [1], str(done))
            check("concurrent profile writers keep both aliases",
                  both.get("a") == {"x": 2} and both.get("b") == {"x": 1} and "al" in both, str(both))
    finally:
        os.umask(umask)


def test_gateway_bases():
    ro = load("mcp_org", {})
    g = ro.GATEWAY
    gb = ro.gateway_bases
    check("gateway_bases: prod my-domain -> single pinned base",
          gb("https://acme.my.salesforce.com") == f"{g}/d/acme")
    for host in ("acme--uat.sandbox.my.salesforce.com", "x.scratch.my.salesforce.com"):
        pre = host.split(".")[0]
        check(f"gateway_bases: {host} -> pinned + /sandbox",
              gb("https://" + host) == f"{g}/d/{pre},{g}/sandbox", gb("https://" + host))
    for host in ("x.develop.my.salesforce.com", "x.demo.my.salesforce.com"):
        check(f"gateway_bases: {host} -> pinned + plain",
              gb("https://" + host) == f"{g}/d/x,{g}", gb("https://" + host))
    check("gateway_bases: pre-enhanced sandbox host -> sandbox fallback",
          gb("https://acme--uat.my.salesforce.com") == f"{g}/d/acme--uat,{g}/sandbox")
    check("gateway_bases: pre-enhanced sandbox with instance label -> sandbox fallback",
          gb("https://acme--uat.cs42.my.salesforce.com") == f"{g}/d/acme--uat,{g}/sandbox")
    check("gateway_bases: pre-enhanced Developer Edition -> pinned + plain",
          gb("https://acme-dev-ed.my.salesforce.com") == f"{g}/d/acme-dev-ed,{g}")
    check("gateway_bases: non-my-domain -> legacy base", gb("https://a.example.com") == g)
    # An override exported for org A (with RLM_MCP_SETTINGS_FOR=A) must not follow the shell to org B.
    os.environ["RLM_MCP_SETTINGS_FOR"] = "https://a.my.salesforce.com"
    os.environ["SF_MCP_BASES"] = f"{g}/d/a"
    check("gateway_bases: inherited override for another org is ignored",
          gb("https://b.my.salesforce.com") == f"{g}/d/b")
    check("gateway_bases: override for the same org still wins",
          gb("https://a.my.salesforce.com/") == f"{g}/d/a")
    os.environ.pop("RLM_MCP_SETTINGS_FOR"); os.environ.pop("SF_MCP_BASES")
    os.environ["SF_MCP_BASES"] = "https://override.invalid/x"
    check("gateway_bases: SF_MCP_BASES override wins",
          gb("https://acme.my.salesforce.com") == "https://override.invalid/x")
    os.environ["SF_MCP_BASE"] = "https://single.invalid/y/"
    check("gateway_bases: SF_MCP_BASE wins over SF_MCP_BASES, as in the proxy",
          gb("https://acme.my.salesforce.com") == "https://single.invalid/y")
    os.environ.pop("SF_MCP_BASES")
    check("gateway_bases: SF_MCP_BASE alone is honored",
          gb("https://acme.my.salesforce.com") == "https://single.invalid/y")
    os.environ["RLM_MCP_SETTINGS_FOR"] = "https://a.my.salesforce.com"
    check("gateway_bases: SF_MCP_BASE for another org is ignored",
          gb("https://b.my.salesforce.com") == f"{g}/d/b")
    os.environ.pop("RLM_MCP_SETTINGS_FOR")
    # A shell that eval'd `env` before RLM_MCP_SETTINGS_FOR existed has an SF_CID and nothing that names the org.
    os.environ.update(SF_CID="KEY-A", SF_MCP_SERVERS="a/one")
    check("a shell set up for another org by the older `env`: neither its gateway nor its servers are taken",
          (gb("https://b.my.salesforce.com"), ro.servers_for("https://b.my.salesforce.com")) == (f"{g}/d/b", ro.DEFAULT_SERVERS))
    os.environ.pop("SF_CID")
    check("overrides set by hand, without an SF_CID: taken",
          (gb("https://a.my.salesforce.com"), ro.servers_for("https://a.my.salesforce.com")) == ("https://single.invalid/y", "a/one"))
    for name in ("SF_MCP_BASE", "SF_MCP_SERVERS"):
        os.environ.pop(name)


def test_write_connector_config(tmp):
    wc = load("write_connector_config", {})
    d = os.path.join(tmp, "proj")
    os.mkdir(d)
    target = os.path.join(d, ".mcp.json")
    Path(target).write_text("{}")
    os.chmod(target, 0o644)
    os.umask(0o022)
    path = wc.write_config(d, wc.proxy_entry("https://a.example.com", {"SF_CSEC": SECRET}))
    check(".mcp.json is 0600 (replaced a 0644 file)", mode(path) == 0o600, oct(mode(path)))
    check(".mcp.json content correct", json.load(open(path))["mcpServers"]["revenue-cloud"]["env"]["SF_CSEC"] == SECRET)
    check(".mcp.json no temp leftovers", [f for f in os.listdir(d) if f != ".mcp.json"] == [])
    Path(target).write_text(json.dumps({"mcpServers": {"other": {"command": "x"},
                                                       "revenue-cloud": {"command": "old"}},
                                        "setting": 1}))
    cfg = json.load(open(wc.write_config(d, {"command": "new"})))
    check(".mcp.json keeps other connectors and settings, replaces only ours",
          cfg == {"mcpServers": {"other": {"command": "x"}, "revenue-cloud": {"command": "new"}},
                  "setting": 1}, str(cfg))
    for bad in ("not json", "[]", '{"mcpServers": []}'):
        Path(target).write_text(bad)
        try:
            wc.write_config(d, {"command": "new"}); refused = False
        except SystemExit:
            refused = True
        check(f".mcp.json {bad!r} is refused and left unchanged",
              refused and Path(target).read_text() == bad)
    os.unlink(target)
    os.mkdir(target)
    try:
        wc.write_config(d, {"command": "new"}); msg = ""
    except SystemExit as e:
        msg = str(e.code)
    check("an unreadable .mcp.json is refused with a FATAL message", msg.startswith("FATAL: cannot read"), msg)
    os.rmdir(target)

    # Custom server off: one upstream, so PKCE goes direct (no proxy); cc keeps the proxy.
    A, B = "https://a.my.salesforce.com", "https://b.my.salesforce.com"
    mo = load("mcp_org", {})
    check("default server list has the custom server", mo.servers_for(A).endswith(mo.CUSTOM_SERVER))
    for off in ("0", "false", "OFF"):
        mo = load("mcp_org", {"RLM_MCP_CUSTOM_SERVER": off})
        check(f"RLM_MCP_CUSTOM_SERVER={off} drops the custom server", mo.servers_for(A) == mo.HOSTED_SERVER)
    mo = load("mcp_org", {"RLM_MCP_CUSTOM_SERVER": "0", "SF_MCP_SERVERS": "a/b,c/d"})
    check("explicit SF_MCP_SERVERS wins over RLM_MCP_CUSTOM_SERVER", mo.servers_for(A) == "a/b,c/d")
    mo = load("mcp_org", {"SF_MCP_SERVERS": "a/b", "RLM_MCP_SETTINGS_FOR": A})
    check("SF_MCP_SERVERS for org A does not follow the shell to org B",
          mo.servers_for(A) == "a/b" and mo.servers_for(B) == mo.DEFAULT_SERVERS)
    mo = load("mcp_org", {"SF_MCP_SERVERS": ""})
    check("empty SF_MCP_SERVERS falls back to the default", mo.servers_for(A) == mo.DEFAULT_SERVERS)
    px = load("mcp_multiplex_proxy", {"RLM_MCP_CUSTOM_SERVER": "0"})
    check("proxy follows RLM_MCP_CUSTOM_SERVER", px.SERVERS == ["industries/revenue-cloud"], px.SERVERS)

    wc = load("write_connector_config", {})
    one = {"servers": "industries/revenue-cloud", "consumer_key": "KEY",
           "bases": "https://gw.invalid/v1/d/acme,https://gw.invalid/v1"}
    check("one server + PKCE is direct", wc.is_direct(one, {}))
    check("one server + client_credentials keeps the proxy", not wc.is_direct(one, {"SF_CSEC": SECRET}))
    check("two servers keep the proxy",
          not wc.is_direct(dict(one, servers="industries/revenue-cloud,custom/X"), {}))
    e = wc.direct_entry(one)
    check("direct entry is HTTP to the first base with the ECA key",
          e == {"type": "http", "url": "https://gw.invalid/v1/d/acme/industries/revenue-cloud",
                "oauth": {"clientId": "KEY", "callbackPort": 8080}}, e)
    path = wc.write_config(d, e)
    check("direct .mcp.json has no command/env (no proxy)",
          "command" not in json.load(open(path))["mcpServers"]["revenue-cloud"] and mode(path) == 0o600)

    resolved = dict(one, alias="al", org_id="00D", instance="https://acme.my.salesforce.com",
                    user_id="005U", auth_dir=tmp, client_credentials=False, consumer_secret=None)
    check("proxy env carries the user the token cache is keyed on",
          wc.build_env(resolved)["SF_USER_ID"] == "005U")
    os.environ["SF_MCP_BASE"] = "https://other-org.invalid"
    os.environ["RLM_MCP_SETTINGS_FOR"] = resolved["instance"]
    px = load("mcp_multiplex_proxy", dict(os.environ, **wc.build_env(resolved)))
    check("an SF_MCP_BASE inherited from the shell does not override the written bases",
          px._BASES == [b.rstrip("/") for b in resolved["bases"].split(",")], px._BASES)
    inherited = {"SF_CSEC": SECRET, "SF_AUTH_MODE": "client_credentials", "RLM_MCP_SETTINGS_FOR": "https://other-org.invalid"}
    ra = load("mcp_auth", {**inherited, **wc.proxy_entry(resolved["instance"], wc.build_env(resolved))["env"]})
    capture(ra.use_instance, resolved["instance"])
    check("a client started from another org's shell hands the proxy neither its secret nor its mode",
          ra._cid_csec() == ("KEY", None) and not ra.CLIENT_CREDENTIALS and ra.INSTANCE == resolved["instance"], str(ra._cid_csec()))
    cc = wc.proxy_entry(resolved["instance"], wc.build_env(dict(resolved, client_credentials=True, consumer_secret=SECRET)))
    for entry in (cc, cc):
        path = wc.write_config(d, entry)
    kept = Path(path).read_text()
    b = dict(resolved, instance="https://b.my.salesforce.com", client_credentials=True, consumer_secret="SECRET-OF-B")
    for what, other in (("a browser sign-in", wc.proxy_entry(resolved["instance"], wc.build_env(resolved))),
                        ("a direct connection", wc.direct_entry(one)), ("another org's secret", wc.proxy_entry(b["instance"], wc.build_env(b)))):
        try:
            said = str(wc.write_config(d, other))
        except SystemExit as stop:
            said = str(stop)
        check(f"a file that holds a secret is not written over with {what}; the message prints no secret",
              "left unchanged" in said and SECRET not in said and "SECRET-OF-B" not in said
              and SECRET in kept and Path(path).read_text() == kept, said)
    empty = os.path.join(tmp, "first")
    os.mkdir(empty)
    wc.resolve, out = (lambda alias: resolved), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            wc.main(["x", "--target-org", "al", empty, d])
        except SystemExit:
            pass
    check("a run that stops at the second folder has said that it wrote the first", "wrote " in out.getvalue()
          and os.path.exists(os.path.join(empty, ".mcp.json")) and Path(path).read_text() == kept, out.getvalue())
    os.remove(path)
    check("the proxy gets the org as an argument",
          wc.proxy_entry(resolved["instance"], wc.build_env(resolved))["args"] == [wc.PROXY, "--instance", resolved["instance"]])
    wc.resolve = lambda alias: resolved
    ran = []
    real_run = wc.subprocess.run
    wc.subprocess.run = lambda *a, **k: ran.append(a)
    try:
        rv, out, _ = capture(wc.main, ["x", "--target-org", "al", d, "--prime"])
    finally:
        wc.subprocess.run = real_run
    check("direct main: writes, skips --prime, never runs the proxy",
          rv == 0 and ran == [] and "--prime skipped" in out and "NOTE" in out, f"{rv} {out!r}")
    both = dict(resolved, servers="industries/revenue-cloud,custom/RLMSalesTransactions")
    wc.resolve = lambda alias: both
    wc.subprocess.run = lambda *a, **k: ran.append(a[0]) or type("Done", (), {"returncode": 1})
    try:
        rv, out, _ = capture(wc.main, ["x", "--target-org", "al", d, "--prime"])
    finally:
        wc.subprocess.run = real_run
    check("--prime names the org to the proxy, and the advice after a failure names it too",
          rv == 1 and ran == [[sys.executable, wc.PROXY, "--prime", "--instance", both["instance"]]]
          and out.count(f"python3 {shlex.quote(str(MCP / 'mcp_org.py'))} env --target-org al)\", then python3 "
                        f"{shlex.quote(str(MCP / 'mcp_auth.py'))} login --instance {both['instance']}") == 2, f"{rv} {ran} {out!r}")


def test_mcp_auth(tmp):
    env = {"SF_CID": "KEY", "RLM_MCP_AUTH_DIR": tmp}
    ra = load("mcp_auth", env, "https://a.example.com")
    ra._is_macos = lambda: False            # exercise the file backend on every platform
    os.umask(0o022)
    fp = ra._file_path()
    Path(fp).write_text("{}")
    os.chmod(fp, 0o644)
    ra._store_set("acct", {"refresh_token": "RT0"})
    check("token cache file is 0600 (replaced a 0644 file)", mode(fp) == 0o600, oct(mode(fp)))
    real_root, ra.REPO_ROOT = ra.REPO_ROOT, tmp
    os.environ["RLM_MCP_AUTH_DIR"] = "rel/auth"
    check("relative RLM_MCP_AUTH_DIR resolves against the repo root, as in the proxy",
          ra._file_path() == os.path.join(tmp, "rel", "auth", "refresh-tokens.json"), ra._file_path())
    ra.REPO_ROOT = real_root
    os.environ["RLM_MCP_AUTH_DIR"] = tmp
    ra._store_set("gone", {"refresh_token": "RTG"})
    os.chmod(fp, 0o644)
    check("delete rewrite removes the account", ra._store_del("gone") is True)
    check("token cache is 0600 after delete rewrite (replaced a 0644 file)", mode(fp) == 0o600, oct(mode(fp)))

    # Every account shares the one file: a writer for B waits while A's read-modify-replace
    # holds the file lock, so neither replaces the file with a copy missing the other.
    if ra.fcntl is not None:
        import threading, time as _t
        done, started = [], threading.Event()
        w = threading.Thread(target=lambda: (started.set(), ra._raw_set("B", "vb"), done.append(1)))
        try:
            with ra._file_lock():
                data = json.loads(Path(fp).read_text())
                w.start()
                began = started.wait(5)
                _t.sleep(0.3)               # the thread is at _raw_set; give it time to finish if unlocked
                blocked = began and not done
                data["A"] = "va"
                ra._write_private(fp, json.dumps(data))
        finally:
            if w.ident is not None:
                w.join()                    # never leave a writer running into the next test
        both = json.loads(Path(fp).read_text())
        check("file-backend write waits for the file lock", blocked and done == [1], str(done))
        check("concurrent writers for two accounts keep both entries",
              both.get("A") == "va" and both.get("B") == "vb", str(both))
        ra._store_del("B")
        check("delete keeps the other accounts' entries",
              "B" not in json.loads(Path(fp).read_text()) and json.loads(Path(fp).read_text()).get("A") == "va")

    # refresh omits client_secret when SF_CSEC is absent
    posted = []
    ra._post_form = lambda url, form: (posted.append(form), {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 7200})[1]
    ra._refresh("https://a.example.com", "KEY", None, "RT0")
    check("refresh grant omits client_secret when no secret", "client_secret" not in posted[0])

    # lock + re-read: another process rotated RT0->RT_other while we waited for the lock
    acct = ra._account("https://a.example.com", "KEY")
    ra._store_set(acct, {"refresh_token": "RT0"})
    used, locked = [], []
    real_lock = ra._account_lock

    import contextlib as cl

    @cl.contextmanager
    def lock_spy(a):
        with real_lock(a):
            locked.append(a)
            # simulate the competing process finishing its refresh before we got the lock
            ra._store_set(a, {"refresh_token": "RT_other", "access_token": "AT_other",
                              "access_expiry": __import__("time").time() + 3600})
            yield
    ra._account_lock = lock_spy
    ra._refresh = lambda *a: used.append(a[3]) or ({"access_token": "X"}, False)
    at = ra.get_access_token(interactive=False)
    check("refresh happens under the account lock", locked == [acct])
    check("re-read after lock reuses the other process's fresh access token",
          at == "AT_other" and used == [], f"at={at} refreshed_with={used}")

    # if the other process's access token is expired, we refresh with the RE-READ (rotated) token
    used.clear()
    def lock_spy2(a):
        @cl.contextmanager
        def c():
            with real_lock(a):
                ra._store_set(a, {"refresh_token": "RT_rotated", "access_token": "old", "access_expiry": 0})
                yield
        return c()
    ra._account_lock = lock_spy2
    ra._store_set(acct, {"refresh_token": "RT0"})
    ra.get_access_token(interactive=False)
    check("refresh uses the re-read rotated token, not the stale one", used == ["RT_rotated"], str(used))

    # A transient refresh failure keeps the cache and exits; it never starts a sign-in.
    browsed = []
    ra._refresh = lambda *a: (None, False)
    ra._browser_login = lambda *a: browsed.append(1) or {"access_token": "AT"}
    ra._account_lock = real_lock
    ra._store_set(acct, {"refresh_token": "RT0"})
    rv, _, err = capture(ra.get_access_token, True)
    check("a transient refresh failure (interactive) exits 4, keeps the cache, starts no sign-in",
          rv == 4 and browsed == [] and ra._store_get(acct).get("refresh_token") == "RT0",
          f"{rv} {browsed} {err!r}")

    # a login response without an access token must not echo the refresh token
    ra._browser_login = lambda *a: {"error": "x", "refresh_token": SECRET}
    ra._store_get = lambda a: {}
    _, out, err = capture(ra.get_access_token, True)
    check("failed login does not echo token response", SECRET not in out + err)

    # Two users of one org: separate cache entries, and a login as the wrong user caches nothing.
    os.environ["SF_USER_ID"] = "005AAAAAAAAAAAAAAA"
    a_key = ra._account("https://a.example.com", "KEY")
    os.environ["SF_USER_ID"] = "005BBBBBBBBBBBBBBB"
    check("the token cache key differs per user of one org",
          a_key != ra._account("https://a.example.com", "KEY") and a_key.endswith("|005AAAAAAAAAAAAAAA"))
    stored, kept = [], {}
    ra._store_set = lambda a, b: (stored.append(a), kept.update({a: b}))
    ra._store_get = lambda a: dict(kept.get(a, {}))
    ra._browser_login = lambda *a: {"access_token": "AT", "refresh_token": "RT",
                                    "id": "https://login.example.com/id/00DX/005AAAAAAAAAAAAAAA"}
    rv, _, err = capture(ra.get_access_token, True)
    check("a browser login as another user fails and caches nothing",
          rv == 1 and stored == [] and "005BBBBBBBBBBBBBBB" in err, f"{rv} {stored} {err!r}")
    check("the address to sign in to is on stderr before the browser login",
          "org to sign in to: https://a.example.com\n" in err.split("FATAL")[0], err)
    ra._browser_login = lambda *a: {"access_token": "AT", "refresh_token": "RT",
                                    "id": "https://login.example.com/id/00DX/005BBBBBBBBBBBBBBB"}
    rv, _, _ = capture(ra.get_access_token, True)
    check("a browser login as the alias's user is cached under its key",
          rv == "AT" and stored == [ra._account("https://a.example.com", "KEY")], f"{rv} {stored}")
    kept.clear()
    check("a 15-character id in the token matches the 18-character SF_USER_ID",
          ra._token_user_matches({"id": "https://x/id/00DX/005BBBBBBBBBBBB"}))
    check("a token response without an id fails closed", not ra._token_user_matches({}))
    # `login` succeeds only if a refresh token was actually cached.
    ra._browser_login = lambda *a: {"access_token": "AT",
                                    "id": "https://login.example.com/id/00DX/005BBBBBBBBBBBBBBB"}
    A = "https://a.example.com"
    asked, real_token = [], ra.get_access_token
    os.environ["SF_INSTANCE"], ra.INSTANCE = "https://b.example.com", ""  # left in the shell: it stands in for nothing
    rv, _, err = capture(real_token, False)
    check("get_access_token without a named org: exit 2, says so", rv == 2 and "--instance" in err, f"{rv} {err}")
    ra.get_access_token = lambda **k: asked.append(k) or "AT"
    for what, args, says in (
            ("no address", [], "name the org with --instance"),
            ("a blank address", ["--instance", " "], "takes the org's address"),
            ("an alias in place of the address", ["--instance", "beta"], "takes the org's address"),
            ("an address with a user in it", ["--instance", "https://a.example.com@b.example.com"], "takes the org's address"),
            ("an address that is not https", ["--instance", "http://a.example.com"], "takes the org's address"),
            ("two addresses", ["--instance", A, f"--instance={A}"], "given twice"),
            ("a shortened option", ["--inst", A], "unrecognized arguments")):
        for command in ("login", "token", "status", "logout"):
            rv, out, err = capture(ra.main, [command, *args])
            check(f"mcp_auth.py {command} with {what}: exit 2 and one line that says so, no token asked for",
                  rv == 2 and says in err.splitlines()[-1] and not asked and not out, f"{rv} {err} {asked}")
    rv, out, err = capture(ra.main, ["token", "--instance", A + "/"])
    check("mcp_auth.py token: prints the org on standard error, the token alone on standard output, and uses the address given",
          rv == 0 and out == "AT\n" and err == f"org: {A}\n" and len(asked) == 1 and ra._inst() == A, f"{rv} {out} {err}")
    asked.clear()
    os.environ.update(RLM_MCP_SETTINGS_FOR="https://b.example.com", SF_CSEC=SECRET)
    for command in ("login", "token", "status", "logout"):
        rv, out, err = capture(ra.main, [command, "--instance", A])
        check(f"mcp_auth.py {command} with another org's settings: exit 2, names both orgs and the command to run, sends nothing",
              rv == 2 and not out and not asked and SECRET not in err and all(w in err for w in (A, "https://b.example.com", "mcp_org.py env")),
              f"{rv} {out} {err}")
    os.environ["RLM_MCP_SETTINGS_FOR"] = "https://A.example.com/"
    rv, _, err = capture(ra.main, ["token", "--instance", A])
    check("mcp_auth.py with that org's own settings, written another way: runs",
          rv == 0 and len(asked) == 1 and ra.INSTANCE == A, err)
    rv, _, err = capture(ra.main, ["token", "--instance", "https://A.Example.com/"])
    capture(ra.use_instance, "https://A.Example.com/")   # as a library call
    check("an address with capitals and a slash is the same org, under one spelling", rv == 0 and ra.INSTANCE == A, err)
    for name in ("SF_INSTANCE", "RLM_MCP_SETTINGS_FOR", "SF_CSEC"):
        os.environ.pop(name)
    ra.get_access_token = real_token

    rv, out, err = capture(ra.main, ["login", "--instance", A])
    check("login with no refresh token in the response fails instead of claiming one was cached",
          rv == 1 and "LOGIN OK" not in out and "no refresh token" in err, f"{rv} {out!r} {err!r}")
    ra._store_get = lambda a: {"refresh_token": "RT", "access_token": "AT",
                               "access_expiry": __import__("time").time() + 3600}
    rv, out, _ = capture(ra.main, ["login", "--instance", A])
    check("login with a cached refresh token reports LOGIN OK", rv == 0 and "LOGIN OK" in out, f"{rv} {out!r}")
    ra._store_get = lambda a: {"access_token": "AT", "access_expiry": __import__("time").time() + 3600}
    rv, out, err = capture(ra.main, ["login", "--instance", A])
    check("login with a valid cached access token but no refresh token: one FAIL line, exit 1, no LOGIN OK",
          rv == 1 and "LOGIN OK" not in out and sum("FAIL" in l for l in err.splitlines()) == 1
          and "no refresh token" in err, f"{rv} {out!r} {err!r}")
    reads = iter(({"refresh_token": "RT"},
                  {"access_token": "AT2", "access_expiry": __import__("time").time() + 3600}))
    ra._store_get = lambda a: next(reads)   # another process left a new access token and no refresh token
    rv, out, err = capture(ra.main, ["login", "--instance", A])
    check("login whose re-read under the lock holds an access token and no refresh token: "
          "one FAIL line, exit 1",
          rv == 1 and "LOGIN OK" not in out and sum("FAIL" in l for l in err.splitlines()) == 1
          and "no refresh token" in err, f"{rv} {out!r} {err!r}")
    ra._store_get = lambda a: {"access_token": "AT", "access_expiry": __import__("time").time() + 3600}
    rv, out, _ = capture(ra.main, ["token", "--instance", A])
    check("token with a valid cached access token and no refresh token still prints it",
          rv == 0 and out == "AT\n", f"{rv} {out!r}")
    os.environ.pop("SF_USER_ID")


def test_proxy():
    px = load("mcp_multiplex_proxy", {"SF_CID": "KEY"}, "https://a.example.com")
    px._route = {"tool_a": "srv/a"}
    px._merged_toollist = lambda: None
    px._pick_base = lambda: "https://gw.invalid"
    px._opened.clear()
    calls = []
    px._http = lambda url, body, sid=None, **k: (calls.append(body.get("method")) or (500, None, ""))
    out = json.loads(capture(px.handle, {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                         "params": {"name": "tool_a"}})[0])
    check("failed upstream initialize -> JSON-RPC error to client",
          out.get("id") == 7 and out.get("error", {}).get("code") == -32603, str(out))
    check("no tools/call sent upstream after failed initialize", "tools/call" not in calls, str(calls))
    # initialize succeeds but notifications/initialized fails: not opened, retried next call.
    calls.clear()
    px._http = lambda url, body, sid=None, **k: (calls.append(body.get("method")) or (
        (200, "S1", INIT_OK) if body.get("method") == "initialize" else (500, None, "")))
    capture(px._open_upstream, "srv/a")
    capture(px._open_upstream, "srv/a")
    check("a failed notifications/initialized leaves the server unopened and retries the handshake",
          "srv/a" not in px._opened and calls.count("initialize") == 2, str(calls))
    # A 200 whose body is a JSON-RPC error (or no response at all) is a failed initialize.
    for label, body0 in (("a JSON-RPC error", INIT_ERR), ("no JSON-RPC response", ""),
                         ("another id's result", INIT_OK.replace('"id": 0', '"id": 3'))):
        calls.clear()
        px._http = lambda url, body, sid=None, **k: (calls.append(body.get("method")) or (200, "S9", body0))
        capture(px._open_upstream, "srv/a")
        check(f"an initialize 200 with {label} leaves the server unopened, no initialized sent",
              "srv/a" not in px._opened and calls == ["initialize"], str(calls))
    null_err = INIT_ERR.replace('"id": 0', '"id": null')
    check("an initialize error with id null is reported as that error",
          px._init_error(200, null_err).startswith("JSON-RPC error") and "Unsupported" in px._init_error(200, null_err))
    check("an initialize answered as SSE is accepted",
          px._init_error(200, f"event: message\r\ndata: {INIT_OK}\r\n\r\n") is None)
    px._http = lambda url, body, sid=None, **k: (202, "S2", "") if "id" not in body else (200, "S2", INIT_OK)
    capture(px._open_upstream, "srv/a")
    check("a 202 to notifications/initialized opens the server", "srv/a" in px._opened
          and px._sessions.get("srv/a") == "S2", str(px._opened))

    # A 404 on a session the gateway dropped: reopen once, replay on the new session.
    calls.clear()
    def gw(url, body, sid=None, **k):
        calls.append((body.get("method"), sid))
        if body.get("method") == "initialize":
            return 200, "S3", INIT_OK
        if "id" not in body:
            return 202, None, ""
        return (404, None, "") if sid == "S2" else (200, None, json.dumps(
            {"jsonrpc": "2.0", "id": 5, "result": {"content": []}}))
    px._http = gw
    out = json.loads(capture(px.handle, {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                         "params": {"name": "tool_a"}})[0])
    check("a 404 on an expired session reopens the upstream and replays the call once",
          out.get("result") == {"content": []} and px._sessions.get("srv/a") == "S3"
          and calls[0] == ("tools/call", "S2") and calls[-1] == ("tools/call", "S3"), str(calls))
    # A 404 carrying this request's JSON-RPC answer was processed: passed on, not replayed.
    calls.clear()
    tool_err = {"jsonrpc": "2.0", "id": 8, "error": {"code": -32602, "message": "record not found"}}
    px._http = lambda url, body, sid=None, **k: (calls.append(body.get("method")) or (
        404, None, json.dumps(tool_err)))
    out = json.loads(capture(px.handle, {"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                                         "params": {"name": "tool_a"}})[0])
    check("a 404 with this request's JSON-RPC answer is passed on, not replayed",
          out == tool_err and calls == ["tools/call"] and px._sessions.get("srv/a") == "S3", f"{out} {calls}")
    # Same for the live tools/list behind a cold or stale cache.
    calls.clear()
    px._sessions["srv/a"] = "S2"
    real_cache, real_live = px._cache_path, px._LIVE_FETCH
    px._LIVE_FETCH = True
    px._cache_path = lambda server: os.devnull
    def gw_list(url, body, sid=None, **k):
        if body.get("method") == "tools/list" and sid == "S3":
            calls.append(("tools/list", sid))
            return 200, None, json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": [{"name": "t"}]}})
        calls.append((body.get("method"), sid))
        return gw(url, body, sid)
    px._http = gw_list
    rv, _, _ = capture(px._fetch_toollist, "srv/a")
    px._cache_path, px._LIVE_FETCH = real_cache, real_live
    check("a 404 on an expired session during a live tools/list reopens and replays it",
          rv and rv.get("tools") == [{"name": "t"}] and calls[0] == ("tools/list", "S2")
          and calls[-1] == ("tools/list", "S3"), f"{rv} {calls}")
    calls.clear()
    def gone(url, body, sid=None, **k):
        calls.append(body.get("method"))
        return 404, None, ""
    px._http = gone
    out = json.loads(capture(px.handle, {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                                         "params": {"name": "tool_a"}})[0])
    check("a 404 whose reopen fails returns an error with the request id, unopened, not replayed",
          out.get("id") == 6 and "error" in out and "srv/a" not in px._opened
          and calls == ["tools/call", "initialize"], f"{out} {calls}")
    px._opened.clear(); px._sessions.clear()

    # An initialized upstream that answers a call without a JSON-RPC response (empty body,
    # a Salesforce error array, HTML) becomes an error with the request id; a real JSON-RPC
    # response (result or error, JSON or SSE) is passed on as one line with the request id.
    px._opened.add("srv/a")
    call = {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "tool_a"}}
    for st, body in ((500, ""), (403, '[{"message":"no","errorCode":"FORBIDDEN"}]'),
                     (429, "<html>slow down</html>"), (200, '{"unexpected": true}')):
        px._http = lambda url, b, sid=None, _r=(st, None, body), **k: _r
        out = json.loads(capture(px.handle, call)[0])
        check(f"http={st} non-JSON-RPC body -> JSON-RPC error with the request id",
              out.get("id") == 9 and out.get("error", {}).get("code") == -32603
              and f"http={st}" in out["error"]["message"], str(out))
    upstream_err = {"jsonrpc": "2.0", "id": 9, "error": {"code": -32602, "message": "bad args"}}
    upstream_ok = {"jsonrpc": "2.0", "id": 9, "result": {"content": [{"type": "text", "text": "ok"}]}}
    progress = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": 1}}
    cases = (
        ("error, JSON", 400, json.dumps(upstream_err), upstream_err),
        ("error, SSE", 400, "event: message\ndata: " + json.dumps(upstream_err) + "\n", upstream_err),
        ("result, pretty-printed JSON", 200, json.dumps(upstream_ok, indent=2), upstream_ok),
        ("result after a progress notification, SSE", 200,
         "event: message\ndata: " + json.dumps(progress) + "\n\n"
         "event: message\ndata: " + json.dumps(upstream_ok) + "\n\n", upstream_ok),
        ("result split over two data lines, SSE", 200,
         'data: {"jsonrpc": "2.0", "id": 9,\ndata: "result": {"content": []}}\n\n',
         {"jsonrpc": "2.0", "id": 9, "result": {"content": []}}),
        ("error, SSE with CRLF line endings", 400,
         "event: message\r\ndata: " + json.dumps(upstream_err) + "\r\n\r\n", upstream_err),
        ("error with id null gets the request id", 400,
         json.dumps(dict(upstream_err, id=None)), upstream_err),
    )
    for label, st, body, want in cases:
        px._http = lambda url, b, sid=None, _r=(st, None, body), **k: _r
        text = capture(px.handle, call)[0]
        check(f"upstream JSON-RPC response passes through: {label}",
              "\n" not in text and json.loads(text) == want, text)


def test_proxy_toollist_cache(tmp):
    px = load("mcp_multiplex_proxy", {"SF_CID": "KEY",
                                      "RLM_MCP_AUTH_DIR": tmp}, "https://a.example.com")
    px.SERVERS[:] = ["srv/a"]
    old, new = {"tools": [{"name": "old_tool"}]}, {"tools": [{"name": "new_tool"}]}
    p = px._cache_path("srv/a")
    fetched = []
    px._fetch_toollist = lambda s: fetched.append(s) or new

    def names():
        return [t["name"] for t in capture(px._merged_toollist)[0]]

    Path(p).write_text(json.dumps(old))
    check("a fresh tools/list cache is served without a gateway fetch",
          names() == ["old_tool"] and fetched == [], str(fetched))
    aged = px._time.time() - px.TOOLLIST_MAX_AGE - 60
    os.utime(p, (aged, aged))
    check("a stale tools/list cache is refetched", names() == ["new_tool"] and fetched == ["srv/a"])
    px._fetch_toollist = lambda s: fetched.append(s) or None
    check("a stale cache is still served when the refetch fails", names() == ["old_tool"])
    fetched.clear()
    check("a failed refresh is not retried in the same process", names() == ["old_tool"] and fetched == [])

    # The real fetch: a tools/list result is cached (refreshing its age); an empty one is not.
    px2 = load("mcp_multiplex_proxy", {"SF_CID": "KEY",
                                       "RLM_MCP_AUTH_DIR": tmp}, "https://a.example.com")
    px2._open_upstream = lambda s: px2._opened.add(s)
    px2._pick_base = lambda: "https://gw.invalid"
    for body, want in ((new, new), ({"tools": []}, old)):
        Path(p).write_text(json.dumps(old))
        px2._http = lambda url, b, sid=None, _r=body, **k: (200, None, json.dumps(
            {"jsonrpc": "2.0", "id": 1, "result": _r}))
        capture(px2._fetch_toollist, "srv/a")
        check(f"a live tools/list with {len(body['tools'])} tools: cache now holds "
              f"{want['tools'][0]['name']}", json.loads(Path(p).read_text()) == want)


def test_proxy_host_probe():
    px = load("mcp_multiplex_proxy", {"SF_CID": "KEY"}, "https://a.example.com")
    px._BASES[:] = ["https://gw.invalid/d/a", "https://gw.invalid/sandbox"]
    px._base, px._probe_failed = None, None
    # Per base, for every upstream: before the re-mint, then after it.
    mints, codes = [], {"first": [401, 404], "then": [404, 200]}
    state = {"round": "first"}

    def http(url, body, sid=None, timeout=200, _retried=False):
        i = next(n for n, b in enumerate(px._BASES) if url.startswith(b + "/"))
        st = codes[state["round"]][i]
        return st, None, INIT_OK if st == 200 else ""
    px._http = http

    def mint(force=False):
        mints.append(force)
        if force:
            state["round"] = "then"
        return "tok"
    px._token = mint
    base, _, _ = capture(px._pick_base)
    check("probe: a 401 with no 200 re-mints once, then routes", base == "https://gw.invalid/sandbox"
          and mints == [False, True], f"{base} {mints}")

    px._base, px._probe_failed = None, None
    mints.clear()
    px._token = lambda force=False: mints.append(force) or "tok"
    px._http = lambda url, body, sid=None, timeout=200, _retried=False: (401, None, "")
    try:
        capture(px._pick_base)
        raised = None
    except RuntimeError as e:
        raised = str(e)
    check("probe: still 401 after the re-mint -> RuntimeError naming each base and the login hint",
          raised and "-> 401" in raised and "mcp_auth.py login" in raised and [m for m in mints if m] == [True], f"{raised} {mints}")
    mints.clear()
    try:
        capture(px._pick_base)
    except RuntimeError:
        pass
    check("probe: a recent failure is not re-probed (no re-mint storm)", mints == [], str(mints))

    # The first upstream being unserved on a base must not fail every base.
    px._base, px._probe_failed = None, None
    calls = []
    def by_server(url, body, sid=None, timeout=200, _retried=False):
        calls.append(url)
        return (200, None, INIT_OK) if url.endswith("/" + px.SERVERS[1]) else (404, None, "")
    px._http = by_server
    base, _, _ = capture(px._pick_base)
    check("probe: a base routes when a later upstream answers 200 and no base serves the first",
          base == px._BASES[0] and calls == [f"{b}/{px.SERVERS[0]}" for b in px._BASES]
          + [f"{px._BASES[0]}/{px.SERVERS[1]}"], f"{base} {calls}")
    # A base serving only a later upstream must not beat one that serves the first.
    px._base, px._probe_failed = None, None
    def partial(url, body, sid=None, timeout=200, _retried=False):
        first = url.endswith("/" + px.SERVERS[0])
        return (200, None, INIT_OK) if first == url.startswith(px._BASES[1] + "/") else (404, None, "")
    px._http = partial
    base, _, _ = capture(px._pick_base)
    check("probe: a base that serves the first upstream wins over one serving only a later one",
          base == px._BASES[1], str(base))
    # A base whose 200 carries a JSON-RPC error has not negotiated a session: not chosen.
    px._base, px._probe_failed = None, None
    px._http = lambda url, body, sid=None, timeout=200, _retried=False: (
        200, None, INIT_ERR if url.startswith(px._BASES[0] + "/") else INIT_OK)
    base, _, _ = capture(px._pick_base)
    check("probe: a base answering initialize with a JSON-RPC error is skipped", base == px._BASES[1], str(base))
    px._base, px._probe_failed = None, None
    calls.clear()
    def down(url, body, sid=None, timeout=200, _retried=False):
        calls.append(url)
        raise OSError("unreachable")
    px._http = down
    try:
        capture(px._pick_base)
    except RuntimeError:
        pass
    check("probe: an unreachable host is tried once, not once per upstream",
          calls == [f"{b}/{px.SERVERS[0]}" for b in px._BASES], str(calls))

    # A dead token (mcp_auth exits) surfaces as RuntimeError, so serve threads still answer.
    px2 = load("mcp_multiplex_proxy", {"SF_CID": "KEY"}, "https://a.example.com")
    def dead(**k):
        raise SystemExit(3)
    real_get = px2.mcp_auth.get_access_token
    px2.mcp_auth.get_access_token = dead
    try:
        try:
            capture(px2._token, True)
            kind = None
        except RuntimeError:
            kind = "RuntimeError"
        except SystemExit:
            kind = "SystemExit"
        check("_token: mcp_auth SystemExit becomes RuntimeError", kind == "RuntimeError", str(kind))

        # No token at all, two bases, REAL _http: an auth error, not "unreachable" hosts.
        px2._BASES[:] = ["https://gw.invalid/d/a", "https://gw.invalid/sandbox"]
        px2._base, px2._probe_failed, px2._access = None, None, None
        try:
            capture(px2._pick_base)
            raised = None
        except RuntimeError as e:
            raised = str(e)
        check("probe: no token -> auth error naming login, not unreachable hosts",
              raised and "mcp_auth.py login" in raised and "unreachable" not in raised, raised)
        check("probe: the auth failure is remembered for the backoff", px2._probe_failed is not None)
    finally:
        px2.mcp_auth.get_access_token = real_get

    # A cold-cache upstream that cannot be reached contributes nothing instead of failing the list.
    px2._open_upstream = lambda server: (_ for _ in ()).throw(RuntimeError("no gateway host routed"))
    rv, _, _ = capture(px2._fetch_toollist, "srv/x")
    check("_fetch_toollist: unreachable upstream -> None, not an exception", rv is None, str(rv))

    def unrouted():
        raise RuntimeError("no gateway host routed")
    px2._pick_base = unrouted
    rv, out, _ = capture(px2._prime)
    check("--prime: no routed host -> exit 1 with a FATAL line", rv == 1 and "FATAL" in out, f"{rv} {out!r}")
    px2._pick_base = lambda: "https://gw.invalid"
    px2._http = lambda url, body, sid=None, **k: (
        (200, "S", INIT_OK) if body.get("method") == "initialize" else (500, None, ""))
    rv, out, _ = capture(px2._prime)
    check("--prime: a failed notifications/initialized is reported as such",
          rv == 1 and "notifications/initialized HTTP 500" in out, f"{rv} {out!r}")
    def no_token(url, body, sid=None, **k):
        raise RuntimeError("no usable access token (mcp_auth exit 3); re-run mcp_auth.py login")
    px2._http = no_token
    rv, out, _ = capture(px2._prime)
    check("--prime: no usable token mid-run -> exit 1 with a FATAL line, no traceback",
          rv == 1 and out.startswith("FATAL: no usable access token"), f"{rv} {out!r}")
    px2._http = lambda url, body, sid=None, **k: (200, "S", INIT_ERR)
    rv, out, _ = capture(px2._prime)
    check("--prime: an initialize 200 carrying a JSON-RPC error fails, initialized not sent",
          rv == 1 and "initialize failed: JSON-RPC error" in out and "notifications" not in out, f"{rv} {out!r}")


def _run_main(ra, *argv):
    """ra.main(argv) with its output. An exception that escapes main() is returned as rv "raised" with
    its traceback in the error text, so a check on that text sees what a person would see."""
    import traceback
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rv = ra.main(list(argv))
        except SystemExit as e:
            rv = e.code
        except Exception:
            rv = "raised"
            err.write(traceback.format_exc())
    return rv, out.getvalue(), err.getvalue()


def test_mcp_auth_logout(tmp):
    """`logout` says it forgot and exits 0 only when the credential is gone; a failed Keychain call, a
    token file it cannot read, a link or a path it cannot examine is one exact FAIL line and exit 1, and
    no command's output or argument reaches that line. A stand-in `security` command and a temporary token
    file only: no real Keychain entry or token file is read or written."""
    import subprocess as sp
    import threading
    import time as _t
    from unittest import mock
    A = "https://a.example.com"
    ra = load("mcp_auth", {"SF_CID": "KEY", "RLM_MCP_AUTH_DIR": tmp}, A)
    acct = ra._account(A, "KEY")
    real_run = sp.run
    MARK = "MARKER-FROM-SECURITY-OUTPUT"
    check("the suite runs with a temporary HOME",
          SUITE_HOME is not None and os.path.expanduser("~") == SUITE_HOME, os.path.expanduser("~"))

    def keychain(answers):
        """A stand-in `security`: answers maps the subcommand to (exit, stdout, stderr) or an exception, or
        to a list of them, one per call."""
        calls = []

        def fake(cmd, *a, **k):
            if not (isinstance(cmd, list) and cmd[:1] == ["security"]):
                return real_run(cmd, *a, **k)
            calls.append((cmd, k))
            got = answers[cmd[1]]
            if isinstance(got, list):
                got = got.pop(0)
            if isinstance(got, BaseException):
                raise got
            if k.get("check") and got[0]:           # as subprocess.run does
                raise sp.CalledProcessError(got[0], cmd, got[1], got[2])
            return sp.CompletedProcess(cmd, got[0], got[1], got[2])
        return fake, calls

    def logout_fail(why, who=acct):
        return f"org: {A}\nFAIL: logout did not forget the credential for {who}: {why}\n"

    def logout_unknown(why):
        return f"org: {A}\nFAIL: logout could not confirm the credential for {acct} was forgotten: {why}\n"
    UNKNOWN = "the outcome of %s is unknown (%s); the credential may or may not be stored"

    KC_DEL = "the Keychain delete failed (%s); the credential may still be stored"
    KC_ADD = "the Keychain add failed (%s); the credential was not cached"
    ra._is_macos = lambda: True
    for code, err, want_rv, want_out, want_err, what in (
            (0, "", 0, f"forgot cached refresh token for {acct}\n", f"org: {A}\n",
             "a Keychain delete that succeeds: says it forgot, exit 0"),
            (44, "security: SecKeychainSearchCopyNext: The specified item could not be found in the keychain.",
             0, f"no cached refresh token for {acct}; nothing to forget\n", f"org: {A}\n",
             "no Keychain item to delete: says nothing was cached, exit 0"),
            (1, f"security: {MARK}", 1, "", logout_fail(KC_DEL % "security exit 1"),
             "a Keychain delete that fails: the exit code only, exit 1, never says it forgot"),
            (-9, "", 1, "", logout_unknown(UNKNOWN % ("the Keychain delete", "signal 9")),
             "a Keychain delete ended by a signal: may or may not be stored, exit 1")):
        fake, calls = keychain({"delete-generic-password": (code, MARK, err)})
        with mock.patch.object(ra.subprocess, "run", fake):
            rv, out, errout = _run_main(ra, "logout", "--instance", A)
        ran = [c[0][:2] for c in calls]
        check(f"mcp_auth.py logout, {what}",
              rv == want_rv and out == want_out and errout == want_err
              and ran == [["security", "delete-generic-password"]], f"{rv} {out!r} {errout!r} {ran}")

    # A failure of the `security` command itself: its class, never its text, and never a traceback.
    bad_bytes = UnicodeDecodeError("utf-8", MARK.encode() + b"\xff", len(MARK), len(MARK) + 1,
                                   "invalid start byte")
    # A delete that ran but gave no exit code to read may have removed the item: never "did not forget".
    for exc, name, what, want in (
            (FileNotFoundError(2, "No such file or directory: 'security'"), "FileNotFoundError",
             "a missing security command", logout_fail(KC_DEL % "FileNotFoundError")),
            (bad_bytes, "UnicodeDecodeError", "security output that cannot be decoded",
             logout_unknown(UNKNOWN % ("the Keychain delete", "UnicodeDecodeError"))),
            (sp.TimeoutExpired(["security", MARK], 60), "TimeoutExpired", "a security call that stalls",
             logout_unknown(UNKNOWN % ("the Keychain delete", "TimeoutExpired")))):
        fake, _ = keychain({"delete-generic-password": exc})
        with mock.patch.object(ra.subprocess, "run", fake):
            rv, out, errout = _run_main(ra, "logout", "--instance", A)
        check(f"mcp_auth.py logout with {what}: one exact FAIL line naming {name}, exit 1",
              rv == 1 and out == "" and errout == want, f"{rv} {out!r} {errout!r}")

    # `status` when the store cannot be read: one FAIL line with the class name, never a traceback.
    fake, _ = keychain({"find-generic-password": sp.TimeoutExpired(["security", MARK], 60)})
    with mock.patch.object(ra.subprocess, "run", fake):
        rv, out, errout = _run_main(ra, "status", "--instance", A)
    check("mcp_auth.py status when the Keychain lookup times out: one exact FAIL line, exit 1",
          rv == 1 and out == "" and errout == f"org: {A}\nFAIL: status could not read the credential store: "
          "the Keychain lookup failed (TimeoutExpired); nothing was read\n", f"{rv} {out!r} {errout!r}")

    # Keychain add: a non-zero exit is one FAIL line with the exit code, never a traceback that shows the
    # command line (it holds both tokens); every Keychain call is given a timeout.
    real_login = ra._browser_login
    ra._browser_login = lambda *a: {"access_token": "AT-" + MARK, "refresh_token": "RT-" + MARK,
                                    "expires_in": 3600}
    # A timeout is not a failure to cache: the add may have finished. Only a read-back that finds the
    # credential after an add that exited 0 earns the success line.
    could_not = "FAIL: %s could not confirm the credential was cached: "
    stall = sp.TimeoutExpired(["security", MARK], 60)
    for add, finds, name, says in (
            ((1, "", f"security: {MARK}"), [(44, "", "")], "an add that exits 1",
             "FAIL: %s did not cache the credential: " + KC_ADD % "security exit 1"),
            ((-9, "", ""), [(44, "", "")], "an add ended by a signal",
             could_not + UNKNOWN % ("the Keychain add", "signal 9")),
            (sp.TimeoutExpired(["security", "-w", "RT-" + MARK], 60), [(44, "", "")], "an add that times out",
             could_not + UNKNOWN % ("the Keychain add", "TimeoutExpired")),
            ((0, "", ""), [(44, "", ""), stall], "a read-back that times out",
             could_not + "reading it back failed: the Keychain lookup failed (TimeoutExpired); nothing was "
                         "read; the credential may or may not be stored"),
            ((0, "", ""), [(44, "", ""), (44, "", "")], "a read-back that finds nothing",
             could_not + "reading it back did not find it; the credential may or may not be stored")):
        for cmd in ("login", "token"):
            fake, calls = keychain({"find-generic-password": list(finds), "add-generic-password": add})
            with mock.patch.object(ra.subprocess, "run", fake):
                rv, out, errout = _run_main(ra, cmd, "--instance", A)
            want = says % cmd
            rest = errout.replace(want, "")
            check(f"mcp_auth.py {cmd} when caching ends in {name}: one exact FAIL line, exit 1, "
                  "no token shown, no success line",
                  rv == 1 and errout.splitlines().count(want) == 1 and errout.count("FAIL") == 1
                  and "cached auth" not in out + errout
                  and all(w not in rest for w in ("did not", "not cached"))
                  and MARK not in out + errout and "Traceback" not in errout, f"{rv} {out!r} {errout!r}")
            untimed = [c[0][1] for c in calls if not (k := c[1].get("timeout")) or k <= 0]
            check(f"every Keychain call during {cmd} has a timeout", calls and not untimed, f"{untimed}")
    fake, calls = keychain({"delete-generic-password": (0, "", "")})
    with mock.patch.object(ra.subprocess, "run", fake):
        _run_main(ra, "logout", "--instance", A)
    check("the Keychain delete has a timeout", calls and (calls[0][1].get("timeout") or 0) > 0, str(calls))

    # A dead refresh token whose Keychain delete fails: the warning carries the exit code, not the output.
    fake, _ = keychain({"find-generic-password": (0, json.dumps({"refresh_token": "RT0"}), ""),
                        "delete-generic-password": (1, MARK, f"security: {MARK}"),
                        "add-generic-password": (0, "", "")})
    real_refresh = ra._refresh
    ra._refresh = lambda *a: (None, True)
    with mock.patch.object(ra.subprocess, "run", fake):
        rv, out, errout = _run_main(ra, "token", "--instance", A)
    ra._refresh = real_refresh
    check("a failed delete of a dead refresh token warns with the exit code only",
          f"  WARNING: could not remove it: {KC_DEL % 'security exit 1'}\n" in errout and MARK not in errout,
          f"{rv} {errout!r}")
    # login through a refresh that rotates the refresh token: the success line only when the read-back
    # finds the new token, not the old one the rotation made dead.
    old, new = json.dumps({"refresh_token": "RT0"}), json.dumps({"refresh_token": "RT-" + MARK})
    ra._refresh = lambda *a: ({"access_token": "AT-" + MARK, "refresh_token": "RT-" + MARK,
                               "expires_in": 3600}, False)
    for finds, what, good in (([old, old, old], "finds the old token", False),
                              ([old, old, new, new], "finds the new token", True)):
        fake, _ = keychain({"find-generic-password": [(0, f, "") for f in finds],
                            "add-generic-password": (0, "", "")})
        with mock.patch.object(ra.subprocess, "run", fake):
            rv, out, errout = _run_main(ra, "login", "--instance", A)
        want = ((could_not % "login")
                + "reading it back did not find it; the credential may or may not be stored")
        check(f"mcp_auth.py login after a rotating refresh whose read-back {what}: "
              + ("LOGIN OK, exit 0" if good else "one exact FAIL line, exit 1, no success line"),
              (rv == 0 and "LOGIN OK" in out and "FAIL" not in errout) if good else
              (rv == 1 and errout.splitlines().count(want) == 1 and "LOGIN OK" not in out
               and "cached auth" not in out + errout),
              f"{rv} {out!r} {errout!r}")
    # login through a refresh that returns no new refresh token: the kept one is read back.
    ra._refresh = lambda *a: ({"access_token": "AT-" + MARK, "expires_in": 3600}, False)
    for third, what, good in (((0, old, ""), "finds the kept token", True),
                              (stall, "times out", False), ((44, "", ""), "finds nothing", False)):
        fake, _ = keychain({"find-generic-password": [(0, old, ""), (0, old, ""), third],
                            "add-generic-password": (0, "", "")})
        with mock.patch.object(ra.subprocess, "run", fake):
            rv, out, errout = _run_main(ra, "login", "--instance", A)
        check(f"mcp_auth.py login after a refresh with no new refresh token whose read-back {what}: "
              + ("LOGIN OK, exit 0" if good else "the may-or-may-not FAIL, exit 1, no success line"),
              (rv == 0 and "LOGIN OK" in out and "FAIL" not in errout) if good else
              (rv == 1 and errout.count("FAIL") == 1 and "may or may not be stored" in errout
               and "LOGIN OK" not in out), f"{rv} {out!r} {errout!r}")
    # login's last word comes from its own write and read-back only: a later lookup that stalls, exits 1
    # or finds an older entry must not change it. The list's third answer is for any lookup after that.
    mine = (0, json.dumps({"refresh_token": "RT-" + MARK}), "")
    for later, what in ((stall, "times out"), ((1, "", ""), "exits 1"), ((0, old, ""), "finds an older entry")):
        fake, _ = keychain({"find-generic-password": [(44, "", ""), mine, later],
                            "add-generic-password": (0, "", "")})
        with mock.patch.object(ra.subprocess, "run", fake):
            rv, out, errout = _run_main(ra, "login", "--instance", A)
        check(f"mcp_auth.py login whose write is confirmed, then a lookup that {what}: LOGIN OK, exit 0",
              rv == 0 and "cached auth" in out and "LOGIN OK" in out and "FAIL" not in errout
              and "nothing was cached" not in errout, f"{rv} {out!r} {errout!r}")
    # A dead refresh token whose delete timed out, then a sign-in with no refresh token: nothing was cached
    # by this run, whatever the older entry still holds.
    ra._refresh = lambda *a: (None, True)
    ra._browser_login = lambda *a: {"access_token": "AT-" + MARK, "expires_in": 3600}
    fake, _ = keychain({"find-generic-password": [(0, old, "")] * 3,
                        "delete-generic-password": sp.TimeoutExpired(["security", MARK], 60),
                        "add-generic-password": (0, "", "")})
    with mock.patch.object(ra.subprocess, "run", fake):
        rv, out, errout = _run_main(ra, "login", "--instance", A)
    want = ("FAIL: login got an access token but no refresh token; nothing was cached by this run. "
            "Check the ECA's refresh-token policy.")
    check("mcp_auth.py login after a dead token's delete timed out and a response with no refresh token: "
          "one exact FAIL line, exit 1, no success line",
          rv == 1 and errout.splitlines().count(want) == 1 and errout.count("FAIL") == 1
          and "could not confirm it was removed" in errout and "LOGIN OK" not in out
          and MARK not in out + errout, f"{rv} {out!r} {errout!r}")
    ra._refresh = real_refresh
    ra._browser_login = real_login

    ra._is_macos = lambda: False            # file backend, in the temporary directory only
    fp = ra._file_path()
    check("logout test token file is under the temporary directory", fp.startswith(tmp), fp)
    other = ra._account("https://b.example.com", "KEY")
    refused = ("cannot read the token file %s (%%s); left it unchanged so the other accounts in it are kept. "
               "Repair or move the file, then run this again." % fp)
    # A file that cannot be read is named by the error's class only: its text can quote the file.
    cases = [("a corrupt token file", "{not json " + MARK, False, "JSONDecodeError"),
             ("a token file that is not UTF-8", '{"' + MARK + '\xff', False, "UnicodeDecodeError"),
             ("a token file that is not a map", json.dumps([acct, other]), False, "it is not a JSON map")]
    if not (hasattr(os, "geteuid") and os.geteuid() == 0):   # root reads a 000 file
        cases.append(("an unreadable token file", json.dumps({acct: "RT", other: "RTB"}), True,
                      "PermissionError"))
    for what, body, lock, problem in cases:
        body = body.encode("latin-1")
        Path(fp).write_bytes(body)
        os.chmod(fp, 0o000 if lock else 0o600)
        try:
            rv, out, err = _run_main(ra, "logout", "--instance", A)
            os.chmod(fp, 0o600)
            after_logout = Path(fp).read_bytes()
            os.chmod(fp, 0o000 if lock else 0o600)
            try:
                ra._raw_set(acct, "RT2")
                raised = None
            except ra.StoreError as e:
                raised = str(e)
        finally:
            os.chmod(fp, 0o600)
        check(f"mcp_auth.py logout with {what}: the exact FAIL line, exit 1, file untouched",
              rv == 1 and out == "" and err == logout_fail(refused % problem) and after_logout == body
              and MARK not in err and "0xff" not in err, f"{rv} {out!r} {err!r} {after_logout!r}")
        check(f"caching a credential over {what}: refused, file untouched",
              raised == refused % problem and Path(fp).read_bytes() == body,
              f"{raised!r} {Path(fp).read_bytes()!r}")

    # `status` when the cache folder cannot be created: one FAIL line with the class name.
    if not (hasattr(os, "geteuid") and os.geteuid() == 0):
        shut = os.path.join(tmp, "shut")
        os.mkdir(shut, 0o000)
        try:
            with mock.patch.dict(os.environ, {"RLM_MCP_AUTH_DIR": os.path.join(shut, "cache")}):
                rv, out, err = _run_main(ra, "status", "--instance", A)
        finally:
            os.chmod(shut, 0o700)
        check("mcp_auth.py status when the cache folder cannot be created: one exact FAIL line, exit 1",
              rv == 1 and out == "" and err == f"org: {A}\nFAIL: status could not read the credential store: "
              "the token file lookup failed (PermissionError); nothing was read\n", f"{rv} {out!r} {err!r}")

    # A token file that is a link is refused by logout, login and token, whatever the link points at:
    # a readable file, a missing one, or one in a folder that cannot be searched.
    # Compared as bytes, with a CRLF in the file: a text read turns it into LF and would hide a change.
    both = (json.dumps({acct: "RT", other: "RTB"}) + "\r\n").encode()
    locked = os.path.join(tmp, "locked")
    os.mkdir(locked)
    real_login = ra._browser_login
    ra._browser_login = lambda *a: {"access_token": "AT2", "refresh_token": "RT2", "expires_in": 3600}
    link_refused = refused % "it is a symbolic link"
    for what, target, unsearchable in (("a readable file", os.path.join(tmp, "elsewhere.json"), False),
                                       ("a missing file", os.path.join(tmp, "missing.json"), False),
                                       ("a file in a folder it cannot search", os.path.join(locked, "t.json"),
                                        True)):
        if unsearchable and hasattr(os, "geteuid") and os.geteuid() == 0:
            continue
        if what != "a missing file":
            Path(target).write_bytes(both)
        os.remove(fp) if os.path.lexists(fp) else None
        os.symlink(target, fp)
        for cmd in ("logout", "login", "token"):
            if unsearchable:
                os.chmod(locked, 0o000)
            try:
                rv, out, err = _run_main(ra, cmd, "--instance", A)
            finally:
                os.chmod(locked, 0o700)
            kept = Path(target).read_bytes() if os.path.exists(target) else None
            still = os.path.islink(fp) and os.readlink(fp) == target
            want_kept = None if what == "a missing file" else both
            if cmd == "logout":
                ok = rv == 1 and out == "" and err == logout_fail(link_refused)
            else:
                want = f"FAIL: {cmd} did not cache the credential: {link_refused}"
                ok = rv == 1 and err.splitlines().count(want) == 1 and err.count("FAIL") == 1
            check(f"mcp_auth.py {cmd} with a token file that is a link to {what}: the exact FAIL line, exit 1, "
                  "link and target untouched", ok and still and kept == want_kept,
                  f"{rv} {out!r} {err!r} {still} {kept!r}")
        os.remove(fp)
    ra._browser_login = real_login

    # A file that becomes a link after any check and before the open is refused by the open itself:
    # here every check of the path reports the regular file the link points at.
    target = os.path.join(tmp, "elsewhere.json")
    Path(target).write_bytes(both)
    os.symlink(target, fp)
    real_lstat = os.lstat

    def lstat_says_regular(p, *a, **k):
        return real_lstat(target if os.fspath(p) == fp else p, *a, **k)
    with mock.patch.object(ra.os, "lstat", lstat_says_regular):
        rv, out, err = _run_main(ra, "logout", "--instance", A)
    check("mcp_auth.py logout with a token file that turns into a link before the open: the exact FAIL line, "
          "exit 1, link and target untouched",
          rv == 1 and out == "" and err == logout_fail(link_refused) and os.path.islink(fp)
          and Path(target).read_bytes() == both, f"{rv} {out!r} {err!r}")
    os.remove(fp)

    # A path that cannot be opened is a failure, not "nothing to forget".
    Path(fp).write_bytes(both)
    real_open = os.open

    def open_refused(p, *a, **k):
        if os.fspath(p) == fp:
            raise PermissionError(13, "Permission denied", fp)
        return real_open(p, *a, **k)
    with mock.patch.object(ra.os, "open", open_refused):
        rv, out, err = _run_main(ra, "logout", "--instance", A)
    check("mcp_auth.py logout when the token file cannot be opened: the exact FAIL line, exit 1",
          rv == 1 and out == "" and Path(fp).read_bytes() == both
          and err == logout_fail(refused % "PermissionError"),
          f"{rv} {out!r} {err!r}")

    # A write or lock error on the file is one FAIL line with the class name, and the file is as it was.
    Path(fp).write_bytes(both)

    def disk_full(*a, **k):
        raise OSError(28, "No space left on device " + MARK)
    with mock.patch.object(ra, "_write_private", disk_full):
        rv, out, err = _run_main(ra, "logout", "--instance", A)
    check("mcp_auth.py logout when the token file cannot be written: the exact FAIL line, exit 1, "
          "file untouched",
          rv == 1 and out == "" and Path(fp).read_bytes() == both
          and err == logout_fail("the token file change failed (OSError); the file was left as it was"),
          f"{rv} {out!r} {err!r}")
    if ra.fcntl is not None:
        with mock.patch.object(ra.fcntl, "flock", disk_full):
            rv, out, err = _run_main(ra, "logout", "--instance", A)
        check("mcp_auth.py logout when a lock cannot be taken: the exact FAIL line, exit 1, file untouched",
              rv == 1 and out == "" and Path(fp).read_bytes() == both
              and err == logout_fail("taking the lock failed (OSError); nothing was changed"),
              f"{rv} {out!r} {err!r}")
        # An error while a lock is released does not undo the outcome: logout still says it forgot.
        real_flock, real_close = ra.fcntl.flock, os.close

        def unlock_fails(fd, op):
            if op == ra.fcntl.LOCK_UN:
                raise OSError(5, "Input/output error " + MARK)
            return real_flock(fd, op)

        def close_fails(fd):
            real_close(fd)
            raise OSError(5, "Input/output error " + MARK)
        for what, target, fake in (("an unlock", ra.fcntl, unlock_fails), ("a close", os, close_fails)):
            Path(fp).write_bytes(both)
            with mock.patch.object(target, "flock" if target is ra.fcntl else "close", fake):
                rv, out, err = _run_main(ra, "logout", "--instance", A)
            check(f"mcp_auth.py logout when {what} of the lock fails afterwards: says it forgot, exit 0",
                  rv == 0 and out == f"forgot cached refresh token for {acct}\n" and err == f"org: {A}\n"
                  and json.loads(Path(fp).read_text()) == {other: "RTB"}, f"{rv} {out!r} {err!r}")

    Path(fp).write_bytes(both)
    rv, out, err = _run_main(ra, "logout", "--instance", A)
    left = json.loads(Path(fp).read_text())
    check("mcp_auth.py logout with a readable file: forgets that account only, exit 0",
          rv == 0 and out == f"forgot cached refresh token for {acct}\n" and left == {other: "RTB"},
          f"{rv} {out!r} {left}")
    rv, out, err = _run_main(ra, "logout", "--instance", A)
    check("mcp_auth.py logout again: says nothing was cached, exit 0, other account kept",
          rv == 0 and out == f"no cached refresh token for {acct}; nothing to forget\n"
          and json.loads(Path(fp).read_text()) == {other: "RTB"}, f"{rv} {out!r}")

    # logout waits for a refresh in flight (the same account lock), so the refresh cannot restore what
    # logout removed.
    if ra.fcntl is not None:
        Path(fp).write_text(json.dumps({acct: json.dumps({"refresh_token": "RT0"}), other: "RTB"}))
        started, go, got, ended = threading.Event(), threading.Event(), {}, {}

        def slow_refresh(*a):
            started.set()
            go.wait(5)
            return {"access_token": "AT-NEW", "refresh_token": "RT-NEW", "expires_in": 3600}, False
        ra._refresh = slow_refresh
        quiet = io.StringIO()
        refresher = threading.Thread(target=lambda: got.update(at=ra.get_access_token(interactive=False)))
        logouter = threading.Thread(target=lambda: ended.update(r=_run_main(ra, "logout", "--instance", A)))
        saved_stderr = sys.stderr   # logouter's redirect ends after this one and would restore `quiet`
        try:
            with contextlib.redirect_stderr(quiet):
                refresher.start()
                began = started.wait(5)
                logouter.start()
                _t.sleep(0.3)
                waited = began and logouter.is_alive()
                go.set()
        finally:
            go.set()
            for w in (refresher, logouter):
                if w.ident is not None:
                    w.join()                # never leave a writer running into the next test
            sys.stderr = saved_stderr
            ra._refresh = real_refresh
        left = json.loads(Path(fp).read_text())
        rv, out, _ = ended.get("r", (None, "", ""))
        check("mcp_auth.py logout waits for a refresh in flight and the credential stays forgotten",
              waited and got.get("at") == "AT-NEW" and rv == 0
              and out == f"forgot cached refresh token for {acct}\n" and left == {other: "RTB"},
              f"{waited} {got} {rv} {out!r} {left}")

    def store_refused(**_k):
        raise ra.StoreError("the token file could not be read")
    with mock.patch.object(ra, "get_access_token", store_refused):
        for cmd in ("login", "token"):
            rv, out, err = _run_main(ra, cmd, "--instance", A)
            check(f"mcp_auth.py {cmd} when the credential cannot be cached: the exact FAIL line, exit 1",
                  rv == 1 and out == ""
                  and err == f"org: {A}\nFAIL: {cmd} did not cache the credential: "
                             "the token file could not be read\n",
                  f"{rv} {out!r} {err!r}")


def main():
    global SUITE_HOME
    saved = dict(os.environ)
    umask = os.umask(0o022)
    home = tempfile.TemporaryDirectory()
    # Pinned before any test and kept to the end: a path that falls back to the home folder (the token
    # file, the profiles) resolves here, never to the real one, even from a late thread.
    SUITE_HOME = os.environ["HOME"] = home.name
    try:
        for fn, wants_tmp in ((test_mcp_org, 1), (test_gateway_bases, 0), (test_write_connector_config, 1),
                              (test_mcp_auth, 1), (test_mcp_auth_logout, 1), (test_proxy, 0), (test_proxy_toollist_cache, 1),
                              (test_proxy_host_probe, 0)):
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    fn(tmp) if wants_tmp else fn()
                except Exception as e:  # report, keep going
                    import traceback
                    check(f"{fn.__name__} ran", False, traceback.format_exc(limit=3))
    finally:
        os.umask(umask)
        os.environ.clear()
        os.environ.update(saved)
        home.cleanup()
    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
