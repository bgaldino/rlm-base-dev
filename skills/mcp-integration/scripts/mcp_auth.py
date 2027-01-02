#!/usr/bin/env python3
"""Portable, one-click-per-workstation OAuth for the Revenue Cloud MCP client tooling.

Org access: signs in.
It signs in to the org that --instance names and mints tokens for it; `token` prints one. It reads and writes none of the
org's records.

Exit 0 when done; 1 when `status` finds no cached sign-in or cannot read the store, the browser sign-in
failed, `login` got no refresh token (that run cached nothing), or `logout`, `login` or `token` could not
change the credential store or could not confirm a change (a timeout, a `security` call ended by a
signal, or a read-back that failed after a write: the FAIL line then says the credential may or may not
be stored); 2 for wrong options, missing settings or settings of another org; 4 when the refresh failed
and the cached sign-in was kept; 5 when the org refused client_credentials.

WHY THIS EXISTS
  The SF MCP gateway rejects the `sf` CLI's own session token (401 "Invalid token" —
  probed 2026-07-31 on both test.api and api hosts): the gateway needs a token minted
  with the `mcp_api` OAuth scope, which the CLI connected app does not carry. So the
  ECA + user-OAuth path is genuinely required — there is no CLI-token shortcut.

  What we CAN remove is repeating the browser dance. A client that keeps the access token
  in memory only re-opens the browser on every run. The ECA's refresh-token policy is
  SpecificLifetime / 365 Days (one year), so a cached refresh token lasts a year, after
  which one fresh browser login is needed. This helper does the PKCE loopback ONCE, caches
  the refresh token, and thereafter mints access tokens silently — scripts and the proxy
  become non-interactive after a single per-workstation login (repeat yearly, when the
  refresh token expires).

STORAGE (portable, no new pip dependency)
  - macOS: the login Keychain via the `security` CLI (generic password).
  - elsewhere (Linux / devcontainer): a 0600 file under $RLM_MCP_AUTH_DIR or ~/.config/rlm-mcp.
  The secrets stored are the REFRESH TOKEN and the short-lived access token + expiry
  (never the consumer secret). Cache key = org instance host + ECA consumer key + the
  user id in SF_USER_ID, so orgs, ECAs and the users of one org don't collide.

TWO MODES
  default                     authorization_code + PKCE, refresh token cached (below).
                              One browser click per workstation, then silent.
  SF_AUTH_MODE=client_credentials + SF_CSEC
                              mint from consumer key + secret. No browser, no refresh
                              token, no Keychain, no disk state — so the same config works
                              on any workstation with nothing to log in to. Needs the ECA's
                              client credentials flow enabled in the OAuth POLICY plus a
                              clientCredentialsFlowUser. See _client_credentials().

USAGE
  One alias resolves the consumer key and the rest of the settings (SF_CSEC optional: PKCE) —
      eval "$(python3 "<skill_dir>/scripts/mcp_org.py" env --target-org <sf-alias>)"
  which also namespaces RLM_MCP_AUTH_DIR per org id, so two orgs never share a tool-list cache.
  Every command then takes the org's address (`mcp_org.py show --target-org <sf-alias>` prints
  it). It is not
  read from the environment: a variable set earlier in the shell would pick the org without a word.
  When the shell's settings are another org's, the command is refused.
  python3 "<skill_dir>/scripts/mcp_auth.py" login --instance <address>    # one-time browser consent, caches refresh token
  python3 "<skill_dir>/scripts/mcp_auth.py" token --instance <address>    # prints a fresh access token (for scripts)
  python3 "<skill_dir>/scripts/mcp_auth.py" status --instance <address>   # is a refresh token cached for this org/ECA?
  python3 "<skill_dir>/scripts/mcp_auth.py" logout --instance <address>   # forget the cached refresh token

  As a library (what scripts import):
      from mcp_auth import get_access_token, use_instance
      use_instance(address)                # the org the person named for this run
      access = get_access_token()          # silent if cached; else prints OPEN_THIS_URL and waits
"""
import argparse, base64, contextlib, hashlib, http.server, json, os, re, secrets, shlex, socket, subprocess
import errno, stat, sys, tempfile, threading, time
from pathlib import Path
try:
    import fcntl                      # POSIX only; the lock degrades to a no-op elsewhere
except ImportError:                   # pragma: no cover (Windows)
    fcntl = None
import urllib.parse, urllib.request, urllib.error

PORT   = int(os.environ.get("SF_PORT", "8080"))
REDIR  = f"http://localhost:{PORT}/callback"
SCOPE  = "mcp_api refresh_token api"
SERVICE = "rlm-mcp"                      # keychain service / file namespace

# Auth mode. "" (default) = authorization_code + PKCE with a cached, rotating refresh token.
# "client_credentials" = mint straight from consumer key + secret: no browser, no refresh
# token, no Keychain, nothing cached on disk — so a config file alone is portable to any
# workstation. Explicit rather than inferred from SF_CSEC's presence, because SF_CSEC is
# also a legitimate (optional) input to the PKCE path and must not silently switch modes.
MODE   = os.environ.get("SF_AUTH_MODE", "").strip().lower().replace("-", "_")
CLIENT_CREDENTIALS = MODE in ("client_credentials", "cc")


HERE = Path(__file__).resolve().parent
SETTINGS_ADVICE = f'Run eval "$(python3 {shlex.quote(str(HERE / "mcp_org.py"))} env --target-org <sf-alias>)" for the org you mean first'
INSTANCE = ""      # the org's address: set by use_instance() from --instance, never read from the environment


class _OneInstance(argparse.Action):
    """An https address, given once."""

    def __call__(self, parser, namespace, value, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"{option_string} was given twice; name one org")
        address = value.strip().rstrip("/").lower()
        if not re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]+)?", address):
            parser.error(f"{option_string} takes the org's address, https://<my-domain>.my.salesforce.com, "
                         f"not {value!r}")
        setattr(namespace, self.dest, address)


def add_instance_option(parser):
    parser.add_argument("--instance", metavar="ADDRESS", action=_OneInstance,
                        help="the org to use, on every run: https://<my-domain>.my.salesforce.com "
                             "(`mcp_org.py show --target-org <sf-alias>` prints it)")


def use_instance(address):
    """Make `address` the org of this process, and print it. Standard error: the proxy's standard
    output carries the protocol, and `token` prints the token there. Exits 2 when the consumer key
    and the other settings here are another org's: they, a secret among them, would go to this one."""
    global INSTANCE
    address = address.rstrip("/").lower()   # one spelling, since the cached sign-in is filed under the host
    settings = os.environ.get("RLM_MCP_SETTINGS_FOR", "").rstrip("/")
    if settings and settings.lower() != address:
        sys.stderr.write(f"FATAL: --instance names {address}, but the settings here (SF_CID and the rest) are for "
                         f"{settings}. {SETTINGS_ADVICE}\n")
        raise SystemExit(2)
    INSTANCE = address
    sys.stderr.write(f"org: {address}\n")


def _inst():
    if not INSTANCE:
        sys.stderr.write("FATAL: no org named (--instance <address>)\n"); raise SystemExit(2)
    return INSTANCE


def _cid_csec():
    """SF_CID is required; SF_CSEC is OPTIONAL.

    The ECA sets `isConsumerSecretOptional=true` and `isSecretRequiredForRefreshToken=false`,
    so authorization_code + PKCE (S256) AND the refresh grant complete with the consumer
    key alone (no client_secret is sent when SF_CSEC is unset; see _drop_none) — verified
    live on 264-upgrade with SF_CSEC unset. Dropping the secret is what lets an org be selected by alias alone
    (see mcp_org.py) with no per-org secret in any config file.
    A secret is still honoured when supplied, for ECAs configured to require one.
    """
    cid, csec = os.environ.get("SF_CID"), os.environ.get("SF_CSEC")
    if not cid:
        sys.stderr.write(f"FATAL: SF_CID (ECA consumer key) must be set. {SETTINGS_ADVICE}\n")
        raise SystemExit(2)
    return cid, (csec or None)


def _drop_none(d):
    """Omit absent form fields. Sending `client_secret=` (empty) is NOT the same as
    omitting it — Salesforce rejects the empty value, so the key must disappear."""
    return {k: v for k, v in d.items() if v is not None}


def _user():
    """SF_USER_ID: the user the token must belong to (exported by `mcp_org.py env`)."""
    return os.environ.get("SF_USER_ID", "").strip() or None


def _account(inst, cid):
    """Cache key: stable per (org host, ECA, user). Keeps orgs, ECAs and the users of one
    org from sharing a credential; without SF_USER_ID it is per (host, ECA) only."""
    host = urllib.parse.urlparse(inst).netloc or inst
    user = _user()
    return f"{host}|{cid}|{user}" if user else f"{host}|{cid}"


def _token_user_matches(tok):
    """True unless SF_USER_ID is set and the token belongs to another user. The token
    response's `id` is the identity URL, .../id/<org id>/<user id>; ids compare on their
    case-sensitive 15-character form."""
    want = _user()
    if not want:
        return True
    got = (tok.get("id") or "").rstrip("/").rsplit("/", 1)[-1]
    return got[:15] == want[:15]


# ---- storage backends -------------------------------------------------------
def _is_macos():
    return sys.platform == "darwin"


REPO_ROOT = str(HERE.parents[2])   # of the clone; a relative path in a setting counts from here


def _file_path():
    """A relative RLM_MCP_AUTH_DIR resolves against the repo root, as the proxy does, so a
    login run from any directory writes where the proxy reads."""
    d = os.path.expanduser(os.environ.get("RLM_MCP_AUTH_DIR") or "~/.config/rlm-mcp")
    if not os.path.isabs(d):
        d = os.path.join(REPO_ROOT, d)
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, "refresh-tokens.json")


def _write_private(path, text):
    """Write `path` as 0600 from creation: mkstemp (O_EXCL, 0600) in the same dir, fsync,
    atomic os.replace. Never a window at the umask mode, and a pre-existing looser file is
    replaced, not rewritten in place."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".part")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class StoreError(Exception):
    """The credential store could not be read or changed; the message says what that left."""


class StoreUnknown(StoreError):
    """A change whose outcome is not known (a timeout, a signal, or a read-back that failed after a write):
    the credential may or may not be stored."""


KEYCHAIN_NOT_FOUND = 44   # security(1) exit for errSecItemNotFound (-25300)
KEYCHAIN_TIMEOUT = 60     # seconds for one `security` call; long enough to answer a Keychain prompt


@contextlib.contextmanager
def _store_errors(what, after):
    """Turn a failure of the store itself (a missing `security` command, output that cannot be decoded,
    a timeout, a lock, read or write error) into StoreError naming the error's class only: the text of
    such an error can hold the command line, and the Keychain add's command line holds the tokens."""
    try:
        yield
    except (OSError, UnicodeError, subprocess.SubprocessError) as e:
        raise StoreError(f"{what} failed ({type(e).__name__}); {after}") from None


# Per `security` subcommand: how a failure names it, and what a failure leaves.
_SECURITY = {"find-generic-password": ("the Keychain lookup", "nothing was read"),
             "add-generic-password": ("the Keychain add", "the credential was not cached"),
             "delete-generic-password": ("the Keychain delete", "the credential may still be stored")}


def _security(*args):
    """Run one `security` subcommand, with a timeout; StoreError when it cannot run. StoreUnknown when an
    add or delete ran and gave no exit code to read (a timeout, or output that cannot be decoded)."""
    what, after = _SECURITY[args[0]]
    with _store_errors(what, after):
        try:
            return subprocess.run(["security", *args], capture_output=True, text=True, timeout=KEYCHAIN_TIMEOUT)
        except (UnicodeError, subprocess.SubprocessError) as e:
            if args[0] == "find-generic-password":
                raise
            raise StoreUnknown(f"the outcome of {what} is unknown ({type(e).__name__}); "
                               "the credential may or may not be stored") from None


def _read_back_failed(e):
    """StoreUnknown for a read-back that failed after a write."""
    return StoreUnknown(f"reading it back failed: {e}; the credential may or may not be stored")


def _confirm_stored(acct, rt):
    """Read the stored refresh token back after a write; StoreUnknown unless it is rt."""
    try:
        kept = _store_get(acct).get("refresh_token")
    except StoreError as e:
        raise _read_back_failed(e) from None
    if kept != rt:
        raise StoreUnknown("reading it back did not find it; the credential may or may not be stored")


def _security_failed(sub, code):
    """StoreError for a `security` exit other than success: the exit code only, never its output.
    StoreUnknown for an add or delete ended by a signal (a negative code): it may have finished."""
    what, after = _SECURITY[sub]
    if code < 0 and sub != "find-generic-password":
        return StoreUnknown(f"the outcome of {what} is unknown (signal {-code}); "
                            "the credential may or may not be stored")
    return StoreError(f"{what} failed (security exit {code}); {after}")


@contextlib.contextmanager
def _flock(name):
    """Exclusive flock on <cache dir>/<name>; a no-op where fcntl is unavailable. StoreError when the
    lock cannot be taken."""
    if fcntl is None:
        yield
        return
    with _store_errors("taking the lock", "nothing was changed"):
        d = os.path.dirname(_file_path())             # also creates the 0700 cache dir
        fd = os.open(os.path.join(d, name), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except BaseException:
            os.close(fd)
            raise
    try:
        yield
    finally:
        # An error while releasing is dropped: the outcome already reached stands, and closing the fd
        # releases the lock in any case.
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(fd)


def _file_lock():
    """Lock for the file backend's read-modify-replace of refresh-tokens.json.

    Every account shares that one file, so per-account locks do not stop two accounts'
    writers from each replacing it with their own stale copy and dropping the other's
    entry. Always taken inside any account lock, never around one, so the order is fixed.
    Not re-entrant (a second flock through a new fd blocks): never nest it, so _raw_set and
    _store_del must not call each other.
    """
    return _flock("refresh-tokens.lock")


def _account_lock(account):
    """Exclusive inter-process lock for one account's read -> refresh -> persist.

    Refresh tokens ROTATE (single-use): two processes (proxy + CLI) crossing expiry together
    would both spend the same token, the loser would get invalid_grant and delete the
    freshly persisted credential. flock on a file under the cache dir serialises them;
    callers must RE-READ the stored blob after acquiring it.
    """
    return _flock("refresh-%s.lock" % hashlib.sha256(account.encode()).hexdigest()[:16])


def _raw_get(account):
    if _is_macos():
        r = _security("find-generic-password", "-s", SERVICE, "-a", account, "-w")
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None
    with _store_errors("the token file lookup", "nothing was read"):
        return _read_file_store(_file_path()).get(account)


def _raw_set(account, value):
    if _is_macos():
        # -U updates if present; label + service + account identify the item. Known limitation: the
        # value (both tokens) is on this command line. Its exit code only is reported, never the line.
        r = _security("add-generic-password", "-U", "-s", SERVICE, "-a", account, "-l", f"{SERVICE} auth",
                      "-w", value)
        if r.returncode != 0:
            raise _security_failed("add-generic-password", r.returncode)
        return
    with _file_lock(), _store_errors("the token file change", "the file was left as it was"):
        p = _file_path()
        data = _read_file_store(p, strict=True)
        data[account] = value
        _write_private(p, json.dumps(data))


def _read_file_store(p, strict=False):
    """The token file as a map; {} when it is absent. A file that cannot be read or is not a JSON
    map reads as {} for a lookup, but raises StoreError when `strict`: a caller about to replace the
    file must not replace other accounts' entries with an empty map; the error names the failure's class
    only, since its text can quote the file. Only a path that is not there
    reads as absent: one that cannot be opened is a failure. A link is refused, not followed:
    replacing it would leave the credential in the file it points at. The open itself refuses it
    (O_NOFOLLOW), so there is no check before the open for the path to change after; a platform
    without O_NOFOLLOW checks first."""
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    try:
        if not nofollow and stat.S_ISLNK(os.lstat(p).st_mode):
            raise OSError(errno.ELOOP, "a symbolic link")
        with os.fdopen(os.open(p, os.O_RDONLY | nofollow)) as f:
            data = json.load(f)
        problem = None if isinstance(data, dict) else "it is not a JSON map"
    except FileNotFoundError:
        return {}
    except OSError as e:
        data = None
        link = e.errno in (errno.ELOOP, errno.EMLINK)   # how O_NOFOLLOW refuses a link (EMLINK: FreeBSD)
        problem = "it is a symbolic link" if link else type(e).__name__
    except Exception as e:
        data, problem = None, type(e).__name__
    if problem is None:
        return data
    if strict:
        raise StoreError(f"cannot read the token file {p} ({problem}); left it unchanged so the "
                         "other accounts in it are kept. Repair or move the file, then run this again.")
    return {}


def _store_get(account):
    """Return the stored auth blob {refresh_token, access_token, access_expiry}.

    Backward-compatible: a bare-string value (old format = just the refresh token) is read as
    {refresh_token: <str>}. Returns {} if nothing stored.
    """
    raw = _raw_get(account)
    if not raw:
        return {}
    try:
        blob = json.loads(raw)
        return blob if isinstance(blob, dict) else {"refresh_token": raw}
    except Exception:
        return {"refresh_token": raw}   # legacy bare token


def _store_set(account, blob):
    _raw_set(account, json.dumps(blob))


def _store_del(account):
    """Remove the account's stored credential. True if one was removed, False if none was stored;
    StoreError if the store could not be changed (the credential may still be stored); StoreUnknown
    if the outcome is not known."""
    if _is_macos():
        r = _security("delete-generic-password", "-s", SERVICE, "-a", account)
        if r.returncode == 0:
            return True
        if r.returncode == KEYCHAIN_NOT_FOUND:
            return False
        raise _security_failed("delete-generic-password", r.returncode)
    with _file_lock(), _store_errors("the token file change", "the file was left as it was"):
        p = _file_path()
        data = _read_file_store(p, strict=True)
        if account not in data:
            return False
        del data[account]
        _write_private(p, json.dumps(data))
        return True


# ---- OAuth ------------------------------------------------------------------
def _token_endpoint(inst):
    return f"{inst}/services/oauth2/token"


def _post_form(url, form):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read())


def _browser_login(inst, cid, csec):
    """PKCE + loopback authorization_code. Returns the token response dict."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    auth_url = f"{inst}/services/oauth2/authorize?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": REDIR,
        "scope": SCOPE, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.update({k: v[0] for k, v in urllib.parse.parse_qs(
                urllib.parse.urlparse(self.path).query).items()})
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            self.wfile.write(b"<h2>Authorized - close this tab.</h2>")
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *a):
            pass

    class DualStack(http.server.HTTPServer):
        # macOS resolves localhost to ::1 first; IPv4-only bind silently never gets the
        # code (cost a round historically — do not regress). Bind dual-stack.
        address_family = socket.AF_INET6

        def server_bind(self):
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            super().server_bind()

    srv = DualStack(("::", PORT), H)
    print(f"OPEN_THIS_URL: {auth_url}", flush=True)
    srv.serve_forever()
    if got.get("state") != state or "code" not in got:
        sys.stderr.write("FAILED: bad OAuth callback\n"); raise SystemExit(1)
    return _post_form(_token_endpoint(inst), _drop_none({
        "grant_type": "authorization_code", "code": got["code"],
        "client_id": cid, "client_secret": csec, "redirect_uri": REDIR,
        "code_verifier": verifier}))


def _refresh(inst, cid, csec, refresh_token):
    """Silent access-token mint from a cached refresh token.

    Returns (token_dict, dead) where:
      - token_dict is the token response on success, else None.
      - dead is True ONLY when the refresh token is definitively invalid (OAuth `invalid_grant`
        — revoked/expired), meaning the cache should be discarded and re-auth is required.
        dead is False for transient failures (network error, 5xx, timeout) — KEEP the cache and
        just retry later; wiping it on a blip would force an unnecessary browser login (that
        aggressive behavior bit us mid-session 2026-07-31).
    """
    try:
        return _post_form(_token_endpoint(inst), _drop_none({
            "grant_type": "refresh_token", "refresh_token": refresh_token,
            "client_id": cid, "client_secret": csec})), False
    except urllib.error.HTTPError as e:
        body = e.read().decode()[:300]
        # SF returns 400 {"error":"invalid_grant"} for a revoked/expired refresh token.
        dead = (e.code == 400 and "invalid_grant" in body)
        sys.stderr.write(f"  refresh failed (HTTP {e.code}): {body}\n")
        return None, dead
    except Exception as e:  # network/timeout/DNS — transient, do NOT wipe the cache
        sys.stderr.write(f"  refresh error ({type(e).__name__}: {e}) — transient, keeping cache\n")
        return None, False


# ---- client_credentials (no browser, no refresh token, no disk state) ----
# Cached for the life of the PROCESS only. Deliberately not persisted: the whole point of
# this mode is that a workstation holds no auth state, so there is nothing to go stale,
# collide between orgs, or need a Keychain prompt. A cold mint costs ~1s.
_cc_cache = {"access_token": None, "expiry": 0.0}


def _client_credentials(inst, cid, csec):
    """Mint an access token from consumer key + secret alone.

    ECA prerequisites (all three, or the token endpoint refuses):
      - isClientCredentialsFlowEnabled=true in ExtlClntAppGlobalOauthSettings, AND
      - isClientCredentialsFlowEnabled=true in ExtlClntAppOauthConfigurablePolicies, AND
      - clientCredentialsFlowUser = the run-as username (needs API Only permission).

    Verified live on a Revenue Cloud org 2026-08-11: returns scopes `sfap_api mcp_api api` as a
    named-user JWT whose `aud` includes api.salesforce.com, and the prod hosted-MCP
    gateway accepts it (initialize -> HTTP 200). Contrary to widely repeated advice that
    hosted MCP requires interactive PKCE, this works — so it is the portable path.
    """
    if not csec:
        sys.stderr.write("FATAL: SF_AUTH_MODE=client_credentials requires SF_CSEC "
                         "(the ECA consumer secret).\n")
        raise SystemExit(2)
    try:
        return _post_form(_token_endpoint(inst), {"grant_type": "client_credentials",
                                                 "client_id": cid, "client_secret": csec})
    except urllib.error.HTTPError as e:
        body = e.read().decode()[:300]
        hint = ""
        if "unsupported_grant_type" in body:
            hint = ("\n       -> the client credentials flow is not fully enabled on the ECA. "
                    "Enable it in the OAuth POLICY (not just the global settings) and set "
                    "clientCredentialsFlowUser.")
        elif "invalid_client" in body:
            hint = "\n       -> SF_CSEC does not match this ECA's consumer secret."
        elif "inactive_user" in body or "user_deleted" in body:
            hint = "\n       -> the run-as user (clientCredentialsFlowUser) is frozen or deleted."
        sys.stderr.write(f"FATAL: client_credentials failed (HTTP {e.code}): {body}{hint}\n")
        raise SystemExit(5)


def _cc_token(inst, cid, csec, force=False):
    now = time.time()
    if not force and _cc_cache["access_token"] and now < _cc_cache["expiry"] - 120:
        return _cc_cache["access_token"]
    tok = _client_credentials(inst, cid, csec)
    at = tok.get("access_token")
    if not at:
        sys.stderr.write("FATAL: client_credentials returned no access token "
                         f"(error={tok.get('error')!r})\n")
        raise SystemExit(5)
    try:
        ttl = int(tok.get("expires_in") or 1800)
    except (TypeError, ValueError):
        ttl = 1800
    _cc_cache.update(access_token=at, expiry=now + ttl)
    return at


def _persist(acct, blob, tok):
    """Merge a token response into the stored blob: rotated refresh token + access token + expiry.

    This ECA ROTATES the refresh token on every refresh grant (single-use) — so we MUST persist
    the new refresh_token each time, and we CACHE the access token + its expiry so we don't do a
    refresh (and thus don't rotate) on every call. Refreshing per-call is what caused
    `invalid_grant` races between processes (proxy + CLI) — the whole point of caching the access
    token is to avoid that.
    """
    if tok.get("refresh_token"):
        blob["refresh_token"] = tok["refresh_token"]
    blob["access_token"] = tok["access_token"]
    # SF returns expires_in (seconds) on the refresh/auth response; default 2h if absent.
    try:
        ttl = int(tok.get("expires_in") or 7200)
    except (TypeError, ValueError):
        ttl = 7200
    blob["access_expiry"] = time.time() + ttl
    _store_set(acct, blob)


def _cached(at, blob, confirm, inst):
    """A cached access token; under `confirm`, exit 1 when the same blob holds no refresh token."""
    if confirm and not blob.get("refresh_token"):
        sys.stderr.write("FAIL: the cache holds an access token but no refresh token, so nothing outlives "
                         f"it. Run `mcp_auth.py logout --instance {inst}`, then `login` again; if it recurs, "
                         "check the ECA's refresh-token policy.\n")
        raise SystemExit(1)
    return at


def get_access_token(interactive=True, force=False, confirm=False):
    """Return a valid access token.

    SF_AUTH_MODE=client_credentials short-circuits everything below: mint from key+secret,
    cache in-process only. No browser, no refresh token, no Keychain — the portable path.

    Otherwise (default) authorization_code + PKCE, minimizing refresh grants because this
    ECA rotates refresh tokens:
      1. Reuse the cached ACCESS token if it's still valid (>2 min headroom) — NO refresh, NO
         rotation, no cross-process race. This is the hot path.
      2. Else refresh with the cached refresh token, persist the rotated one + new access token.
      3. Else (no cache, or invalid_grant) browser login if interactive. Any other refresh
         failure (network, 5xx, ...) exits 4 with the cache kept, interactive or not.

    `force` discards the cached access token and mints a new one — used by the proxy when the
    gateway answers 401 mid-session (token aged out), so a long session self-heals.
    `confirm` reads the refresh token back after step 2 (StoreUnknown unless it is stored), as step 3
    always does, and makes a step 3 response, or a cached access token, with no refresh token exit 1.
    `login` sets it: where this run writes, its result comes from that write and read-back alone, never
    a later lookup.
    """
    inst = _inst(); cid, csec = _cid_csec()
    if CLIENT_CREDENTIALS:
        return _cc_token(inst, cid, csec, force=force)
    if not _user():
        sys.stderr.write("  WARNING: SF_USER_ID is not set, so this org's users share one cached "
                         "token. Re-run `mcp_org.py env` (or write_connector_config.py).\n")
    acct = _account(inst, cid)
    blob = _store_get(acct)
    stale = blob.get("access_token") if force else None
    if force:
        blob.pop("access_token", None)
        blob.pop("access_expiry", None)

    # 1) reuse a still-valid access token — the whole fix for the rotation race.
    at = blob.get("access_token")
    exp = blob.get("access_expiry")
    if at and exp and time.time() < (exp - 120):
        return _cached(at, blob, confirm, inst)

    # 2) refresh with the cached refresh token (rotates it — persist the new one). Serialised
    #    across processes; the blob is RE-READ under the lock because another process may
    #    have rotated the token (or minted a fresh access token) while we waited.
    if blob.get("refresh_token"):
        with _account_lock(acct):
            blob = _store_get(acct)
            at, exp = blob.get("access_token"), blob.get("access_expiry")
            if at and exp and time.time() < (exp - 120) and at != stale:
                return _cached(at, blob, confirm, inst)   # someone else already refreshed
            rt = blob.get("refresh_token")
            if rt:
                tok, dead = _refresh(inst, cid, csec, rt)
                if tok and tok.get("access_token"):
                    _persist(acct, blob, tok)
                    if confirm:   # the rotated token (not the dead one), or the kept one if none came
                        _confirm_stored(acct, blob["refresh_token"])
                    return tok["access_token"]
                if dead:
                    sys.stderr.write("  cached refresh token is invalid (revoked/expired) — re-authenticating\n")
                    try:
                        _store_del(acct)
                    except StoreError as e:   # the browser login below replaces it
                        said = ("could not confirm it was removed" if isinstance(e, StoreUnknown)
                                else "could not remove it")
                        sys.stderr.write(f"  WARNING: {said}: {e}\n")
                else:
                    # Interactive too: the refresh token is not known to be dead, so a blip
                    # must not cost a browser login (or replace a working credential).
                    sys.stderr.write("FATAL: refresh failed, not as invalid_grant, so the cache is "
                                     "kept. Retry shortly; if it persists, run `mcp_auth.py logout "
                                     f"--instance {inst}`, then `login` the same way.\n")
                    raise SystemExit(4)

    # 3) browser login.
    if not interactive:
        sys.stderr.write("FATAL: no cached credential and interactive=False. "
                         f"Run `mcp_auth.py login --instance {inst}` once on this workstation.\n")
        raise SystemExit(3)
    sys.stderr.write(f"org to sign in to: {inst}\n")
    tok = _browser_login(inst, cid, csec)
    if not tok.get("access_token"):
        sys.stderr.write("FATAL: login returned no access token "
                         f"(error={tok.get('error')!r})\n"); raise SystemExit(1)
    if not _token_user_matches(tok):
        # Usually a browser already signed in to this org as someone else.
        sys.stderr.write(f"FATAL: the browser login is not user {_user()} (SF_USER_ID); nothing "
                         "was cached. Sign out of the org in the browser, or use a private "
                         f"window, and run `mcp_auth.py login --instance {inst}` again.\n")
        raise SystemExit(1)
    if tok.get("refresh_token"):
        _persist(acct, {}, tok)
        _confirm_stored(acct, tok["refresh_token"])   # the success line only after the read-back
        print(f"  cached auth for {acct} ({'Keychain' if _is_macos() else _file_path()})", flush=True)
    elif confirm:
        # From this response alone: an older entry (a dead token whose delete timed out) is not this run's.
        sys.stderr.write("FAIL: login got an access token but no refresh token; nothing was cached by "
                         "this run. Check the ECA's refresh-token policy.\n")
        raise SystemExit(1)
    else:
        sys.stderr.write("  WARNING: no refresh_token in response — check ECA refresh-token "
                         "policy; runs will stay interactive.\n")
    return tok["access_token"]


# ---- CLI --------------------------------------------------------------------
def main(argv):
    parser = argparse.ArgumentParser(prog="mcp_auth.py", allow_abbrev=False, description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", default="login", choices=("login", "token", "status", "logout"))
    add_instance_option(parser)
    args = parser.parse_args(argv)
    cmd = args.command
    if not args.instance:
        parser.error("name the org with --instance <address>. `mcp_org.py show --target-org <sf-alias>` prints the address")
    use_instance(args.instance)
    if CLIENT_CREDENTIALS and cmd in ("login", "logout"):
        # Nothing to log in to or forget — this mode holds no state between processes.
        print(f"SF_AUTH_MODE=client_credentials: '{cmd}' is a no-op (no cached credential).\n"
              f"Verify instead with:  mcp_auth.py status --instance {_inst()}")
        return 0
    if cmd == "login":
        try:
            get_access_token(interactive=True, confirm=True)
        except StoreUnknown as e:
            sys.stderr.write(f"FAIL: login could not confirm the credential was cached: {e}\n")
            return 1
        except StoreError as e:
            sys.stderr.write(f"FAIL: login did not cache the credential: {e}\n")
            return 1
        print("LOGIN OK — refresh token cached. Future runs are non-interactive.")
        return 0
    if cmd == "token":
        try:
            print(get_access_token(interactive=True))
        except StoreUnknown as e:
            sys.stderr.write(f"FAIL: token could not confirm the credential was cached: {e}\n")
            return 1
        except StoreError as e:
            sys.stderr.write(f"FAIL: token did not cache the credential: {e}\n")
            return 1
        return 0
    if cmd == "status" and CLIENT_CREDENTIALS:
        inst = _inst(); cid, csec = _cid_csec()
        print(f"mode=client_credentials  secret={'set' if csec else 'MISSING'}  instance={inst}")
        _cc_token(inst, cid, csec, force=True)
        left = int(_cc_cache["expiry"] - time.time())
        print(f"OK — minted an access token from key+secret (valid ~{left // 60}m). "
              f"No browser, no Keychain, nothing cached on disk.")
        return 0
    if cmd == "status":
        inst = _inst(); cid, _ = _cid_csec(); acct = _account(inst, cid)
        try:
            blob = _store_get(acct)
        except StoreError as e:
            sys.stderr.write(f"FAIL: status could not read the credential store: {e}\n")
            return 1
        loc = "Keychain" if _is_macos() else _file_path()
        has_rt = bool(blob.get("refresh_token"))
        at, exp = blob.get("access_token"), blob.get("access_expiry")
        at_state = "none"
        if at and exp:
            secs = int(exp - time.time())
            at_state = f"valid ~{secs // 60}m left" if secs > 0 else "expired"
        print(f"{'CACHED' if has_rt else 'NOT CACHED'}  refresh_token={'yes' if has_rt else 'no'}  "
              f"access_token={at_state}  account={acct}  store={loc}")
        return 0 if has_rt else 1
    inst = _inst(); cid, _ = _cid_csec(); acct = _account(inst, cid)   # logout
    try:
        with _account_lock(acct):   # the lock a refresh holds, so one in flight cannot restore the entry
            removed = _store_del(acct)
    except StoreUnknown as e:
        sys.stderr.write(f"FAIL: logout could not confirm the credential for {acct} was forgotten: {e}\n")
        return 1
    except StoreError as e:
        sys.stderr.write(f"FAIL: logout did not forget the credential for {acct}: {e}\n")
        return 1
    print(f"forgot cached refresh token for {acct}" if removed
          else f"no cached refresh token for {acct}; nothing to forget")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
