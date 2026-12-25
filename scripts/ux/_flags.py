"""Feature flags and flexipage source resolution for the UX tooling.

Single source of truth for the UX feature-flag list and the standalone
flexipage directory order, shared by assembly, retrieve, diff and writeback.
Flags come from ``project.custom`` in ``cumulusci.yml``; the CLI layers
runtime overrides on top (``--flag name=value``), and the CCI wrapper passes
``project_config.project__custom``.
"""
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

try:
    import yaml
except ImportError:
    yaml = None

from scripts.ux._context import DEFAULT_API_VERSION, UxOptionError


#: All feature flags that gate UX metadata assembly / retrieval.
UX_KNOWN_FLAGS: List[str] = [
    "quantumbit", "billing", "billing_ui", "tax", "rating", "rates", "clm", "dro",
    "guidedselling", "tso", "prm", "agents", "docgen",
    "payments", "constraints", "analytics", "procedureplans", "large_stx",
    "collections", "personas", "prm_pricing", "approvals", "asset_lifecycle_actions",
    "utils", "badger", "mfg_core",
]

#: A tier's gate: the flags that must all be true for it to be assembled. It
#: mirrors the ``when:`` of the cumulusci.yml steps that deploy the metadata the
#: tier references, so a page never names a field, action or page the build
#: did not deploy. An empty gate is always active. A flag written ``!name`` must
#: be false instead: the tier is the alternative to that feature's own.
Gate = Tuple[str, ...]

#: Mirrors ``deploy_post_approvals`` (prepare_approvals).
APPROVALS_GATE: Gate = ("approvals",)
#: ``deploy_post_prm_pricing`` deploys post_prm_pricing only when both are true.
PRM_PRICING_GATE: Gate = ("prm", "prm_pricing")
#: The Account page's fields sit in a different tab, under different names, on the quantumbit
#: page, so the Partner Info section has one patch for it and one for the base and payments pages.
PRM_PRICING_STANDARD_GATE: Gate = PRM_PRICING_GATE + ("!quantumbit",)
PRM_PRICING_QUANTUMBIT_GATE: Gate = PRM_PRICING_GATE + ("quantumbit",)
#: ``prepare_quantumbit`` deploys post_asset_lifecycle_actions only when both are true.
ASSET_LIFECYCLE_ACTIONS_GATE: Gate = ("quantumbit", "asset_lifecycle_actions")
#: The Account page's statement action follows an action only the quantumbit page has, so the
#: base and payments pages need another anchor.
BILLING_STANDARD_GATE: Gate = ("billing", "!quantumbit")
BILLING_QUANTUMBIT_GATE: Gate = ("billing", "quantumbit")
#: Billing without the custom billing components (post_billing_ui): the pages get
#: the components the platform ships in their place.
BILLING_CORE_GATE: Gate = ("billing", "!billing_ui")
#: The Account page's Billing tab is laid out differently on the quantumbit page
#: (lists nested in sub-tabs), so each layout has its own billing_core patch.
BILLING_CORE_STANDARD_GATE: Gate = BILLING_CORE_GATE + ("!quantumbit",)
BILLING_CORE_QUANTUMBIT_GATE: Gate = BILLING_CORE_GATE + ("quantumbit",)

#: The Badger brand is a patch on the base app, which is assembled with quantumbit off.
BADGER_GATE: Gate = ("badger", "!quantumbit")

#: The optional tools (post_utils): mirrors deploy_post_utils (prepare_utils).
UTILS_GATE: Gate = ("utils",)
#: The same tools on the Account page, where the layouts differ: the usage sub-tabs of the base and
#: payments pages, the Reset Account action of the payments page, and both on the quantumbit page.
#: What is the same on every layout stays in ``utils``.
UTILS_STANDARD_GATE: Gate = UTILS_GATE + ("!quantumbit",)
UTILS_PAYMENTS_GATE: Gate = UTILS_GATE + ("payments", "!quantumbit")
UTILS_QUANTUMBIT_GATE: Gate = UTILS_GATE + ("quantumbit",)
#: The Account page's Set Up Quote action follows QuickQuote, which the utils patch inserts, so
#: with utils off it needs another anchor.
LARGE_STX_UTILS_GATE: Gate = ("large_stx", "utils")
LARGE_STX_NO_UTILS_GATE: Gate = ("large_stx", "!utils")


def gate_flag(term: str) -> str:
    """The flag a gate term names, without its ``!``."""
    return term[1:] if term.startswith("!") else term


def gate_enabled(gate: Gate, features: Mapping[str, bool]) -> bool:
    """True when every flag in ``gate`` is on, and every ``!flag`` is off."""
    return all(
        features.get(gate_flag(term), False) != term.startswith("!") for term in gate
    )


#: Profile templates only assembled when the personas feature flag is true.
PERSONAS_PROFILES: List[str] = [
    "RLM Sales Representative.profile-meta.xml",
]

#: Source filename suffixes of the two page types the drift tooling handles.
FLEXIPAGE_SUFFIX = ".flexipage-meta.xml"
LAYOUT_SUFFIX = ".layout-meta.xml"

#: LWC identifier for the Sales Transaction Line Editor component in Quote flexipages.
SALES_TXN_LINE_EDITOR_IDENTIFIER = "runtime_rca_salesTxnLineTable"

#: Standalone flexipage dirs in deploy order (last writer wins).
#: Each entry is (directory_name, gate).
#: Order matches the prepare_rlm_org deploy sequence.
_STANDALONE_ORDER: List[Tuple[str, Gate]] = [
    ("payments",    ("payments",)),
    ("billing",     ("billing",)),
    ("billing_ui",  ("billing_ui",)),
    ("quantumbit",  ("quantumbit",)),
    ("tso",         ("tso",)),
    ("constraints", ("constraints",)),
    ("utils",       UTILS_GATE),
    ("docgen",      ("docgen",)),
    ("approvals",   APPROVALS_GATE),
    ("collections", ("collections",)),
    ("prm_pricing", PRM_PRICING_GATE),
]

#: Flexipage patch directories in apply order, as (gate, patch_dir). The
#: assembler applies them in this order and writeback reverses them in the
#: opposite order, so both must read this one list.
FLEXIPAGE_PATCH_ORDER: List[Tuple[Gate, str]] = [
    (("quantumbit",),    "quantumbit"),
    (UTILS_GATE,         "utils"),
    (UTILS_STANDARD_GATE,   "utils_standard"),
    (UTILS_PAYMENTS_GATE,   "utils_payments"),
    (UTILS_QUANTUMBIT_GATE, "utils_quantumbit"),
    (ASSET_LIFECYCLE_ACTIONS_GATE, "asset_lifecycle_actions"),
    (("guidedselling",), "guidedselling"),
    (("billing",),       "billing"),
    (BILLING_STANDARD_GATE,   "billing_standard"),
    (BILLING_QUANTUMBIT_GATE, "billing_quantumbit"),
    (("billing_ui",),    "billing_ui"),
    (BILLING_CORE_GATE,  "billing_core"),
    (BILLING_CORE_STANDARD_GATE,   "billing_core_standard"),
    (BILLING_CORE_QUANTUMBIT_GATE, "billing_core_quantumbit"),
    (("payments",),      "payments"),
    (APPROVALS_GATE,     "approvals"),
    (("docgen",),        "docgen"),
    (("tso",),           "tso"),
    (("constraints",),   "constraints"),
    (("large_stx",),     "large_stx"),
    (LARGE_STX_UTILS_GATE,    "large_stx_utils"),
    (LARGE_STX_NO_UTILS_GATE, "large_stx_no_utils"),
    (("collections",),   "collections"),
    (("personas",),      "personas"),
    (PRM_PRICING_GATE,   "prm_pricing"),
    (PRM_PRICING_STANDARD_GATE,   "prm_pricing_standard"),
    (PRM_PRICING_QUANTUMBIT_GATE, "prm_pricing_quantumbit"),
]

#: RLM_Revenue_Cloud patches (actionOverrides, brand values) in apply order, as (gate, patch_dir).
#: Applied only to non-TSO builds; the TSO template already carries its overrides.
APP_PATCH_ORDER: List[Tuple[Gate, str]] = [
    (("billing",),     "billing"),
    (("payments",),    "payments"),
    (("rates",),       "rates"),
    (PRM_PRICING_GATE, "prm_pricing"),
    (BADGER_GATE,      "badger"),
]

#: Navigation patches for the conditional standalone apps, in apply order, as (gate, patch_dir).
#: A patch is ``templates/applications/patches/{patch_dir}/{app name}.patch.xml`` holding bare
#: ``<tabs>`` and ``<mappings>`` (console workspace) elements; it is applied only when the app
#: itself is assembled (its own flag) and the gate is on, so a tab shipped by another feature's
#: bundle is never named in a build without it. billing_ui: the Collections Dashboard tab
#: (unpackaged/post_billing_ui) in the Billing - Collections console (collections).
CONDITIONAL_APP_PATCH_ORDER: List[Tuple[Gate, str]] = [
    (("billing_ui",), "billing_ui"),
]


#: Layout template tiers in apply order (last writer wins), as (tier, gate).
#: Shared by the assembler and writeback.
LAYOUT_TIERS: List[Tuple[str, Gate]] = [
    ("base",        ()),
    ("billing",     ("billing",)),
    ("constraints", ("constraints",)),
]


def active_layout_tiers(templates_path: Path, features: Mapping[str, bool]) -> List[Tuple[str, Path]]:
    """``(tier, dir)`` of every enabled layout tier that exists, in apply order."""
    tiers = []
    for tier, gate in LAYOUT_TIERS:
        tier_dir = templates_path / "layouts" / tier
        if gate_enabled(gate, features) and tier_dir.exists():
            tiers.append((tier, tier_dir))
    return tiers


def active_patch_files(
    patches_dir: Path, page_stem: str, features: Mapping[str, bool]
) -> List[Tuple[str, Path]]:
    """``(patch_dir_name, path)`` of every enabled patch file for one page, in apply order."""
    found = []
    for gate, patch_feature in FLEXIPAGE_PATCH_ORDER:
        path = patches_dir / patch_feature / f"{page_stem}.yml"
        if gate_enabled(gate, features) and path.exists():
            found.append((patch_feature, path))
    return found


_TRUE_VALUES = ("true", "1", "yes", "y", "on")
_FALSE_VALUES = ("false", "0", "no", "n", "off")


def to_bool(val: Any, name: str = "flag") -> bool:
    """Coerce a flag value with CumulusCI's process_bool_arg vocabulary (``_TRUE_VALUES`` /
    ``_FALSE_VALUES``, any case; a bool or an int is its truth value).

    Like ``tasks.soql_utils.option_flag``, None, blank or whitespace is False and padded text is
    read. Anything else ("maybe", a list) raises UxOptionError naming the flag: it used to read as
    False, which assembled the flag-off variant of every page without a word.
    """
    if isinstance(val, (bool, int)):
        return bool(val)
    if val is None:
        return False
    if isinstance(val, str):
        text = val.strip().lower()
        if not text or text in _FALSE_VALUES:
            return False
        if text in _TRUE_VALUES:
            return True
    raise UxOptionError(f"UX feature flag {name} must be true or false, got {val!r}")


def features_from_custom(custom: Optional[Mapping[str, Any]]) -> Dict[str, bool]:
    """Read the UX-relevant flags from a ``project.custom`` mapping."""
    custom = custom or {}
    flags: Dict[str, bool] = {}
    for flag in UX_KNOWN_FLAGS:
        flags[flag] = to_bool(custom.get(flag, False), flag)
    return flags


def load_yaml(path: Path) -> Dict[str, Any]:
    """Parse a YAML file (``{}`` when empty) with the C loader when available."""
    if yaml is None:
        raise UxOptionError("PyYAML is required. Install with: pip install pyyaml")
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    return yaml.load(Path(path).read_text(encoding="utf-8"), Loader=loader) or {}


def load_project_config(repo_root: Path) -> Tuple[Dict[str, Any], str]:
    """Return ``(project.custom, project.package.api_version)`` from cumulusci.yml."""
    path = Path(repo_root) / "cumulusci.yml"
    if not path.exists():
        raise UxOptionError(f"cumulusci.yml not found at {path}")
    data = load_yaml(path)
    project = data.get("project") or {}
    custom = project.get("custom") or {}
    api_version = str((project.get("package") or {}).get("api_version") or DEFAULT_API_VERSION)
    return custom, api_version


def parse_flag_overrides(values: Iterable[str]) -> Dict[str, bool]:
    """Parse ``name=value`` overrides; reject names the UX tooling does not know."""
    overrides: Dict[str, bool] = {}
    for raw in values or []:
        name, sep, value = raw.partition("=")
        name = name.strip()
        if not sep or not name:
            raise UxOptionError(f"--flag expects name=true|false, got: '{raw}'")
        if name not in UX_KNOWN_FLAGS:
            raise UxOptionError(
                f"Unknown UX feature flag '{name}'. Known flags: {', '.join(UX_KNOWN_FLAGS)}"
            )
        value = value.strip().lower()
        if value not in _TRUE_VALUES + _FALSE_VALUES:
            raise UxOptionError(f"--flag {name} expects true or false, got: '{raw}'")
        overrides[name] = value in _TRUE_VALUES
    return overrides


def flags_from_manifest(manifest_path: Path) -> Dict[str, bool]:
    """Read the feature flags recorded by a previous assembly run."""
    path = Path(manifest_path)
    if not path.exists():
        raise UxOptionError(f"Assembly manifest not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise UxOptionError(f"Assembly manifest is not valid JSON: {path} ({exc})") from exc
    if not isinstance(data, dict):
        raise UxOptionError(f"Assembly manifest is not a JSON object: {path}")
    if data.get("incomplete"):
        raise UxOptionError(
            f"Assembly manifest {path} is from an assemble that did not complete. "
            "Run a full assemble first."
        )
    if data.get("partial"):
        raise UxOptionError(
            f"Assembly manifest {path} was written by a partial assemble (--type or "
            "--name) whose flags may not match the deployed flexipages. Run a full "
            "assemble first."
        )
    if "feature_flags" not in data:
        raise UxOptionError(f"Assembly manifest has no feature_flags: {path}")
    recorded = data["feature_flags"]
    if not isinstance(recorded, dict):
        raise UxOptionError(f"Assembly manifest feature_flags is not an object: {path}")
    flags: Dict[str, bool] = {}
    for name, value in recorded.items():
        if name not in UX_KNOWN_FLAGS:
            continue
        text = value.strip().lower() if isinstance(value, str) else None
        if not isinstance(value, bool) and text not in _TRUE_VALUES + _FALSE_VALUES:
            # Coercing an unrecognized value to false could hide a deployed feature.
            raise UxOptionError(f"Assembly manifest flag {name} is not a boolean ({value!r}): {path}")
        flags[name] = value if isinstance(value, bool) else text in _TRUE_VALUES
    return flags


def resolve_features(
    repo_root: Path,
    overrides: Optional[Mapping[str, bool]] = None,
    manifest_path: Optional[Path] = None,
) -> Tuple[Dict[str, bool], str]:
    """Resolve UX flags: cumulusci.yml defaults, then the manifest, then overrides."""
    custom, api_version = load_project_config(repo_root)
    features = features_from_custom(custom)
    overrides = dict(overrides or {})
    if manifest_path is not None:
        recorded = flags_from_manifest(manifest_path)
        # An assembly records every known flag. A missing one (an older
        # manifest, or a flag added since) must not fall back to the
        # cumulusci.yml default, which may not be what the org has deployed.
        missing = [f for f in UX_KNOWN_FLAGS if f not in recorded and f not in overrides]
        if missing:
            raise UxOptionError(
                f"Assembly manifest {manifest_path} has no value for: {', '.join(missing)}. "
                "Run a full assemble, or pass them with --flag."
            )
        features.update(recorded)
    features.update(overrides)
    return features, api_version


def resolve_flexipage_sources(
    base_dir: Path,
    standalone_dir: Path,
    features: Dict[str, bool],
) -> Dict[str, Path]:
    """
    Build a filename → source-path map for all active flexipages.

    Seeds from ``base_dir/``, then overlays each active standalone feature
    directory in deploy order (last writer wins, matching prepare_rlm_org).
    """
    sources: Dict[str, Path] = {}

    for f in sorted(base_dir.glob(f"*{FLEXIPAGE_SUFFIX}")):
        sources[f.name] = f

    for feature_dir, gate in _STANDALONE_ORDER:
        if not gate_enabled(gate, features):
            continue
        src_dir = standalone_dir / feature_dir
        if not src_dir.exists():
            continue
        for src_file in sorted(src_dir.glob(f"*{FLEXIPAGE_SUFFIX}")):
            sources[src_file.name] = src_file

    return sources
