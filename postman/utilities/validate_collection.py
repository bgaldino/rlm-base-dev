#!/usr/bin/env python3
"""
Postman Collection Validator for Revenue Cloud APIs

Validates every collection in the postman directory against:
  1. Structural integrity (metadata, folders, endpoints, auth, JSON bodies)
  2. API versioning ({{version}} variable usage, no hardcoded vNN.0)
  3. Completeness: every endpoint in the API viewer (docs/api/index.html) has a
     request, or is listed in ViewerInventory.OMISSIONS with a reason
  4. Consistency rules (naming, duplicates, variable references)

Exit codes:
  0 = no errors found
  1 = errors found
"""

import json
import re
import argparse
import sys
from pathlib import Path
from typing import Dict, List, Tuple, Set
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum


class IssueLevel(Enum):
    """Issue severity levels."""
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


@dataclass
class ValidationIssue:
    """Represents a single validation issue."""
    level: IssueLevel
    collection_name: str
    folder_name: str
    endpoint_name: str
    message: str

    def __str__(self):
        return f"{self.level.value} | {self.collection_name} > {self.folder_name} > {self.endpoint_name}: {self.message}"


class ViewerInventory:
    """The endpoints the API viewer (docs/api/index.html) documents, which the collection must cover."""

    VIEWER = Path(__file__).resolve().parents[2] / "docs" / "api" / "index.html"
    # Viewer endpoints the collection leaves out on purpose: (method, normalized path) -> reason.
    OMISSIONS = {
        ("POST", "/connect/pcm/products/{}/related-records"):
            "legacy v59.0 route the viewer keeps for continuity; not in the 264 developer guide",
        # The guide lists GET and PUT on the base route but documents only the POST body. Live 264 answers
        # a bare GET with "Specify a valid promotion ID." and a bare PUT with a 500; both reach the service
        # at /promotions/{promotionId}, which the collection's GET and PUT requests use.
        ("GET", "/global-promotions-management/promotions"):
            "live 264 takes the promotion ID as a path segment; the collection's GET uses /promotions/{promotionId}",
        ("PUT", "/global-promotions-management/promotions"):
            "live 264 takes the promotion ID as a path segment; the collection's PUT uses /promotions/{promotionId}",
    }
    # Omissions whose reason names the request that stands in for them: omission -> that request's
    # (method, normalized path), which the collection must still have.
    REPLACED_BY = {
        ("GET", "/global-promotions-management/promotions"): ("GET", "/global-promotions-management/promotions/{}"),
        ("PUT", "/global-promotions-management/promotions"): ("PUT", "/global-promotions-management/promotions/{}"),
    }

    @staticmethod
    def normalize(url: str) -> str:
        """Path without host, /services/data/vNN.0 prefix, query string or path-variable names."""
        path = url.split("?")[0]
        path = re.sub(r"\{\{[^}]*\}\}", "{}", path)
        path = re.sub(r"\{[^}]*\}", "{}", path)
        path = re.sub(r"^.*?/services/data/v(\{\}|\d+\.\d+)", "", path)
        return path.rstrip("/").lower()

    @classmethod
    def endpoints(cls) -> Set[Tuple[str, str]]:
        """(method, normalized path) for every viewer endpoint; empty if the viewer is missing."""
        if not cls.VIEWER.exists():
            return set()
        html = cls.VIEWER.read_text(encoding="utf-8")
        # An entry can list several methods ('GET, PATCH, DELETE'); each is its own endpoint.
        return {
            (m.strip(), cls.normalize(p))
            for methods, p in cls._entries(html)
            for m in methods.split(",") if m.strip()
        }

    @staticmethod
    def _entries(html: str) -> List[Tuple[str, str]]:
        return re.findall(r"\{\s*method:\s*'([A-Z, ]+)',\s*path:\s*'([^']+)'", html)

    @classmethod
    def unparsed_entries(cls) -> int:
        """Viewer entries with a quoted method that the entry pattern did not read (another key order or quoting).

        Counts a `method` key with a quoted value in any JavaScript form (a quoted key, whitespace before the
        colon), so an entry written in a form `_entries` does not read is reported instead of dropped.
        """
        if not cls.VIEWER.exists():
            return 0
        html = cls.VIEWER.read_text(encoding="utf-8")
        return len(re.findall(r"""\bmethod['"]?\s*:\s*['"`]""", html)) - len(cls._entries(html))


class PostmanCollectionValidator:
    """Validates a single Postman collection (structure, versioning, API viewer coverage)."""

    # A REST API version written into a /services/data/ URL, which should be v{{version}}.
    HARDCODED_VERSION = re.compile(r"/services/data/(v\d+\.\d+)(?=[/?#]|$)")
    DYNAMIC_VERSION = re.compile(r"/services/data/v\{\{version\}\}(?=[/?#]|$)")
    # Requests that must send no body, because the 264 guide documents none: (method, normalized path) -> reason.
    # The no-body warning is skipped for them, and a body they send is reported instead.
    BODYLESS = {
        ("POST", "/commerce/invoicing/invoice-batch-runs/{}/actions/recover"):
            "the guide documents no request body, only the invoiceBatchRunId path parameter",
        ("POST", "/commerce/invoicing/invoice-batch-runs/{}/actions/draft-to-posted"):
            "the guide documents no request body, only the invoiceBatchRunId path parameter",
    }
    # Postman export keys that identify the exporting account and workspace; they don't belong in a tracked file.
    EXPORT_METADATA = ("_exporter_id", "_collection_link")

    def __init__(self, collection_path: Path, verbose: bool = False):
        self.path = collection_path
        self.verbose = verbose
        self.issues: List[ValidationIssue] = []
        self.endpoints_found: Set[Tuple[str, str]] = set()
        self.endpoint_names: Dict[str, List[str]] = defaultdict(list)

    def validate(self) -> Tuple[bool, Dict]:
        """Run all validation checks. Returns (is_valid, stats)."""
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self.collection = json.load(f)
        except json.JSONDecodeError as e:
            self.issues.append(
                ValidationIssue(
                    IssueLevel.ERROR,
                    self.path.stem,
                    "",
                    "",
                    f"Invalid JSON: {e}",
                )
            )
            return False, self._new_stats()
        except Exception as e:
            self.issues.append(
                ValidationIssue(
                    IssueLevel.ERROR,
                    self.path.stem,
                    "",
                    "",
                    f"Cannot read file: {e}",
                )
            )
            return False, self._new_stats()

        stats = self._validate_structure()
        self._validate_endpoints()
        self._validate_completeness()

        has_errors = any(issue.level == IssueLevel.ERROR for issue in self.issues)
        return not has_errors, stats

    def _new_stats(self) -> Dict:
        """Empty statistics; the report reads these keys even when the file could not be read."""
        return {
            "collection_name": self.path.stem,
            "collection_description": "",
            "folders": 0,
            "endpoints": 0,
            "endpoints_with_body": 0,
            "endpoints_without_required_body": 0,
            "hardcoded_versions_found": 0,
            "missing_dynamic_version": 0,
            "duplicate_endpoint_names": 0,
            "auth_overrides": 0,
        }

    def _validate_structure(self) -> Dict:
        """Validate collection metadata and structure."""
        stats = self._new_stats()

        # Check collection info
        info = self.collection.get("info", {})
        if not info:
            self.issues.append(
                ValidationIssue(
                    IssueLevel.ERROR,
                    self.path.stem,
                    "",
                    "",
                    "Missing 'info' section",
                )
            )
            return stats

        stats["collection_name"] = info.get("name", "Unknown")
        stats["collection_description"] = info.get("description", "")

        if not info.get("schema"):
            self.issues.append(
                ValidationIssue(
                    IssueLevel.WARNING,
                    self.path.stem,
                    "",
                    "",
                    "Missing 'info.schema' (should reference Postman schema)",
                )
            )

        for key in self.EXPORT_METADATA:
            if key in info:
                self.issues.append(
                    ValidationIssue(
                        IssueLevel.WARNING,
                        self.path.stem,
                        "",
                        "",
                        f"info.{key} is Postman export metadata that identifies the exporting account; remove it",
                    )
                )

        # Validate folders and endpoints; a request at the top level is validated as well
        for folder in self.collection.get("item", []):
            if not ("item" in folder and "request" not in folder):
                stats["endpoints"] += 1
                self._validate_endpoint(folder, "(top level)", stats)
                continue
            folder_name = folder.get("name", "Unnamed Folder")
            if not folder_name:
                self.issues.append(
                    ValidationIssue(
                        IssueLevel.ERROR,
                        self.path.stem,
                        "Unnamed",
                        "",
                        "Folder has no name",
                    )
                )
                continue

            stats["folders"] += 1

            self._validate_folder_items(folder.get("item", []), folder_name, stats)

        return stats

    def _validate_folder_items(self, items: List, folder_name: str, stats: Dict):
        """Recursively validate items in a folder, handling nested subfolders."""
        for item in items:
            # If the item has its own 'item' array AND no 'request', it's a subfolder
            if "item" in item and "request" not in item:
                subfolder_name = item.get("name", "Unnamed Subfolder")
                stats["folders"] += 1
                self._validate_folder_items(item["item"], f"{folder_name} > {subfolder_name}", stats)
            else:
                stats["endpoints"] += 1
                self._validate_endpoint(item, folder_name, stats)

    def _validate_endpoint(self, endpoint: Dict, folder_name: str, stats: Dict):
        """Validate a single endpoint."""
        endpoint_name = endpoint.get("name", "Unnamed Endpoint")
        if not endpoint_name:
            self.issues.append(
                ValidationIssue(
                    IssueLevel.ERROR,
                    self.path.stem,
                    folder_name,
                    "Unnamed",
                    "Endpoint has no name",
                )
            )
            return

        # Track for duplicate detection
        self.endpoint_names[folder_name].append(endpoint_name)

        request = endpoint.get("request", {})

        # Postman sends GET when a request has no method.
        method = str(request.get("method") or "GET").upper()

        # Check URL exists
        url_data = request.get("url")
        if not url_data:
            self.issues.append(
                ValidationIssue(
                    IssueLevel.ERROR,
                    self.path.stem,
                    folder_name,
                    endpoint_name,
                    "Missing URL",
                )
            )
            return

        raw_url = self._extract_raw_url(url_data)
        if not raw_url:
            self.issues.append(
                ValidationIssue(
                    IssueLevel.WARNING,
                    self.path.stem,
                    folder_name,
                    endpoint_name,
                    "Could not extract raw URL",
                )
            )
            return

        # Track endpoint for completeness
        self.endpoints_found.add((method, raw_url))

        # Check for hardcoded versions
        hardcoded = self.HARDCODED_VERSION.search(raw_url)
        if hardcoded:
            self.issues.append(
                ValidationIssue(
                    IssueLevel.ERROR,
                    self.path.stem,
                    folder_name,
                    endpoint_name,
                    f"Hardcoded {hardcoded.group(1)} found; use v{{{{version}}}} instead",
                )
            )
            stats["hardcoded_versions_found"] += 1

        # Check for dynamic version in /services/data/ endpoints: the version segment itself, not {{version}} anywhere
        elif "/services/data/" in raw_url and "Get Latest Release Version" not in endpoint_name:
            if not self.DYNAMIC_VERSION.search(raw_url):
                self.issues.append(
                    ValidationIssue(
                        IssueLevel.ERROR,
                        self.path.stem,
                        folder_name,
                        endpoint_name,
                        "Missing /services/data/v{{version}} segment in /services/data/ URL",
                    )
                )
                stats["missing_dynamic_version"] += 1

        # Validate request body for POST/PATCH/PUT
        bodyless = self.BODYLESS.get((method, ViewerInventory.normalize(raw_url)))
        body = request.get("body") or {}
        if not isinstance(body, dict):
            body = {}
        mode = body.get("mode") or "raw"
        if body.get("raw") and mode != "raw":
            self.issues.append(
                ValidationIssue(
                    IssueLevel.WARNING,
                    self.path.stem,
                    folder_name,
                    endpoint_name,
                    f"Body has a raw value but mode '{mode}'; Postman sends the {mode} content, not the raw value",
                )
            )
        # Any mode counts: a urlencoded or formdata body is still a body
        sends_body = bool(body.get(mode)) if mode != "raw" else bool(body.get("raw"))
        if method in ["POST", "PATCH", "PUT"]:
            if sends_body and bodyless:
                self.issues.append(
                    ValidationIssue(
                        IssueLevel.WARNING,
                        self.path.stem,
                        folder_name,
                        endpoint_name,
                        f"Sends a request body, but should send none: {bodyless}",
                    )
                )
            if sends_body:
                stats["endpoints_with_body"] += 1
            if mode == "raw" and body.get("raw"):
                # Validate JSON if present; an unquoted {{variable}} (a number or boolean) is valid once resolved
                try:
                    json.loads(re.sub(r"\{\{[^{}]*\}\}", "0", body["raw"]))
                except json.JSONDecodeError:
                    self.issues.append(
                        ValidationIssue(
                            IssueLevel.ERROR,
                            self.path.stem,
                            folder_name,
                            endpoint_name,
                            "Invalid JSON in request body",
                        )
                    )
            elif not sends_body and not bodyless:
                self.issues.append(
                    ValidationIssue(
                        IssueLevel.WARNING,
                        self.path.stem,
                        folder_name,
                        endpoint_name,
                        f"{method} endpoint without request body",
                    )
                )
                stats["endpoints_without_required_body"] += 1

        # Check for auth overrides (should inherit)
        if request.get("auth"):
            self.issues.append(
                ValidationIssue(
                    IssueLevel.INFO,
                    self.path.stem,
                    folder_name,
                    endpoint_name,
                    "Endpoint-level auth override (should inherit from collection)",
                )
            )
            stats["auth_overrides"] += 1

        # Validate endpoint name format (should be "Area: Action")
        if not self._validate_endpoint_name(endpoint_name):
            if self.verbose:
                self.issues.append(
                    ValidationIssue(
                        IssueLevel.INFO,
                        self.path.stem,
                        folder_name,
                        endpoint_name,
                        "Endpoint name doesn't follow 'Area: Action' pattern",
                    )
                )

    def _validate_endpoints(self):
        """Validate endpoint-specific rules."""
        # Check for duplicates within folders
        for folder_name, names in self.endpoint_names.items():
            duplicates = [name for name in set(names) if names.count(name) > 1]
            for dup in duplicates:
                self.issues.append(
                    ValidationIssue(
                        IssueLevel.ERROR,
                        self.path.stem,
                        folder_name,
                        dup,
                        "Duplicate endpoint name in folder",
                    )
                )

    def _validate_completeness(self):
        """Every viewer endpoint is in the collection, or listed in ViewerInventory.OMISSIONS with a reason."""
        viewer = ViewerInventory.endpoints()
        if not viewer:
            # The viewer is tracked, so a missing file or a format the parser no longer reads is an error,
            # not a reason to skip the check.
            self.issues.append(ValidationIssue(IssueLevel.ERROR, self.path.stem, "", "",
                                               f"No endpoints read from the API viewer at {ViewerInventory.VIEWER}; "
                                               "coverage not checked (file missing, or its endpoint format changed)"))
            return
        unparsed = ViewerInventory.unparsed_entries()
        if unparsed:
            self.issues.append(ValidationIssue(IssueLevel.ERROR, self.path.stem, "", "",
                                               f"{unparsed} API viewer entries were not read (write them as "
                                               "{ method:'GET', path:'/...' }); their coverage is not checked"))
        found = {(m, ViewerInventory.normalize(u)) for m, u in self.endpoints_found}

        def covered(method: str, path: str) -> bool:
            # An /actions/{action} viewer route is covered by any request that fixes the action to a literal
            # (the collection has one request per action). Other path variables must match a variable.
            segs = path.split("/")
            return any(
                m == method and len(p.split("/")) == len(segs)
                and all(v == s or (v == "{}" and i > 0 and segs[i - 1] == "actions")
                        for i, (v, s) in enumerate(zip(segs, p.split("/"))))
                for m, p in found
            )

        for method, path in sorted(e for e in viewer - found - set(ViewerInventory.OMISSIONS) if not covered(*e)):
            self.issues.append(ValidationIssue(IssueLevel.ERROR, self.path.stem, "", f"{method} {path}",
                                               "Endpoint in the API viewer has no request in the collection "
                                               "(add one, or list it in ViewerInventory.OMISSIONS with a reason)"))
        for method, path in sorted(set(ViewerInventory.OMISSIONS) - viewer):
            self.issues.append(ValidationIssue(IssueLevel.WARNING, self.path.stem, "", f"{method} {path}",
                                               "Listed in ViewerInventory.OMISSIONS but no longer in the API viewer"))
        for method, path in sorted(e for e in set(ViewerInventory.OMISSIONS) & viewer if e in found or covered(*e)):
            self.issues.append(ValidationIssue(IssueLevel.WARNING, self.path.stem, "", f"{method} {path}",
                                               "Listed in ViewerInventory.OMISSIONS but the collection now has a "
                                               "request for it; remove the omission"))
        for (method, path), (r_method, r_path) in sorted(ViewerInventory.REPLACED_BY.items()):
            if (r_method, r_path) not in found:
                self.issues.append(ValidationIssue(IssueLevel.ERROR, self.path.stem, "", f"{method} {path}",
                                                   f"Omitted because {r_method} {r_path} stands in for it, "
                                                   "but the collection has no such request"))

    def _extract_raw_url(self, url_data) -> str:
        """Extract raw URL from various Postman URL formats."""
        if isinstance(url_data, str):
            return url_data
        elif isinstance(url_data, dict):
            return url_data.get("raw", "")
        return ""

    def _validate_endpoint_name(self, name: str) -> bool:
        """Check if endpoint name follows 'Area: Action' pattern."""
        return ":" in name or name.startswith("Get ") or name.startswith("Post ")


class ValidationReport:
    """Generates formatted validation reports."""

    # ANSI color codes
    COLORS = {
        "RED": "\033[91m",
        "YELLOW": "\033[93m",
        "GREEN": "\033[92m",
        "BLUE": "\033[94m",
        "CYAN": "\033[96m",
        "WHITE": "\033[97m",
        "RESET": "\033[0m",
        "BOLD": "\033[1m",
    }

    @classmethod
    def _colorize(cls, text: str, color: str) -> str:
        """Add ANSI color codes to text."""
        return f"{cls.COLORS.get(color, '')}{text}{cls.COLORS['RESET']}"

    @classmethod
    def print_header(cls):
        """Print report header."""
        print()
        print(cls._colorize("=" * 100, "BLUE"))
        print(cls._colorize("🔍 Postman Collection Validator — Revenue Cloud APIs", "CYAN"))
        print(cls._colorize("=" * 100, "BLUE"))
        print()

    @classmethod
    def print_collection_report(cls, collection_path: Path, issues: List[ValidationIssue], stats: Dict):
        """Print validation report for a single collection."""
        print(cls._colorize(f"\n📦 Collection: {stats['collection_name']}", "BOLD"))
        print(f"   Path: {collection_path.name}")
        if stats["collection_description"]:
            print(f"   Description: {stats['collection_description'][:80]}...")
        print()

        print(cls._colorize("📊 Statistics:", "CYAN"))
        print(f"   Folders: {stats['folders']}")
        print(f"   Endpoints: {stats['endpoints']}")
        print(f"   Endpoints with request body: {stats['endpoints_with_body']}")
        print()

        # Filter issues for this collection
        collection_issues = [i for i in issues if i.collection_name == collection_path.stem]

        if not collection_issues:
            print(cls._colorize("✅ No issues found!", "GREEN"))
            print()
            return

        # Group by level
        errors = [i for i in collection_issues if i.level == IssueLevel.ERROR]
        warnings = [i for i in collection_issues if i.level == IssueLevel.WARNING]
        infos = [i for i in collection_issues if i.level == IssueLevel.INFO]

        if errors:
            print(cls._colorize(f"❌ Errors ({len(errors)}):", "RED"))
            for issue in errors[:10]:
                print(f"   • {issue}")
            if len(errors) > 10:
                print(f"   ... and {len(errors) - 10} more errors")
            print()

        if warnings:
            print(cls._colorize(f"⚠️  Warnings ({len(warnings)}):", "YELLOW"))
            for issue in warnings[:5]:
                print(f"   • {issue}")
            if len(warnings) > 5:
                print(f"   ... and {len(warnings) - 5} more warnings")
            print()

        if infos:
            print(cls._colorize(f"ℹ️  Info ({len(infos)}):", "BLUE"))
            for issue in infos[:3]:
                print(f"   • {issue}")
            if len(infos) > 3:
                print(f"   ... and {len(infos) - 3} more info items")
            print()

    @classmethod
    def print_summary(cls, all_issues: List[ValidationIssue], all_stats: Dict[str, Dict]):
        """Print overall summary."""
        errors = [i for i in all_issues if i.level == IssueLevel.ERROR]
        warnings = [i for i in all_issues if i.level == IssueLevel.WARNING]

        print(cls._colorize("\n" + "=" * 100, "BLUE"))
        print(cls._colorize("📋 Overall Summary", "CYAN"))
        print(cls._colorize("=" * 100, "BLUE"))
        print()

        print(cls._colorize("Collections Analyzed:", "CYAN"))
        for coll_name, stats in all_stats.items():
            print(f"   • {stats['collection_name']}: {stats['endpoints']} endpoints")
        print()

        total_endpoints = sum(s["endpoints"] for s in all_stats.values())
        print(f"Total Endpoints: {total_endpoints}")
        print()

        if errors:
            print(cls._colorize(f"❌ Critical Issues: {len(errors)}", "RED"))
        if warnings:
            print(cls._colorize(f"⚠️  Warnings: {len(warnings)}", "YELLOW"))

        print()

        if not errors:
            print(cls._colorize("✅ VALIDATION PASSED — All collections are valid!", "GREEN"))
            return 0
        else:
            print(cls._colorize("❌ VALIDATION FAILED — Please fix errors above.", "RED"))
            return 1


def auto_fix_hardcoded_versions(collection_path: Path) -> int:
    """Auto-fix hardcoded API versions by replacing them with v{{version}}."""
    print(f"\n🔧 Auto-fixing {collection_path.name}...")

    with open(collection_path, "r", encoding="utf-8") as f:
        text = f.read()
    collection = json.loads(text)

    fixed_count = 0
    # A hardcoded /services/data/ version segment, whether followed by a path, a query string or nothing.
    version_re = re.compile(r"(/services/data/)v\d+\.\d+(?=[/?#]|$)")
    # A string path may start with services/data, with no leading slash.
    path_version_re = re.compile(r"((?:^|/)services/data/)v\d+\.\d+(?=[/?#]|$)")

    def fix_items(items):
        nonlocal fixed_count
        for item in items:
            if "item" in item and "request" not in item:
                fix_items(item["item"])
                continue
            request = item.get("request", {})
            url_data = request.get("url", {})
            raw_url = url_data.get("raw", "") if isinstance(url_data, dict) else url_data
            if not isinstance(raw_url, str):
                continue
            if not version_re.search(raw_url):
                continue
            raw_url = version_re.sub(r"\1v{{version}}", raw_url)
            if isinstance(url_data, dict):
                url_data["raw"] = raw_url
                # Keep the path segments in step with the raw URL.
                path = url_data.get("path")
                if isinstance(path, list):
                    url_data["path"] = [
                        "v{{version}}" if i >= 2 and path[i - 2:i] == ["services", "data"]
                        and isinstance(seg, str) and re.fullmatch(r"v\d+\.\d+", seg) else seg
                        for i, seg in enumerate(path)
                    ]
                elif isinstance(path, str):
                    url_data["path"] = path_version_re.sub(r"\1v{{version}}", path)
            else:
                request["url"] = raw_url
            fixed_count += 1

    fix_items(collection.get("item", []))

    if fixed_count > 0:
        # Write in the export's own format: two-space indent, characters unescaped, and the file's original
        # trailing newline (a Postman export has none), so the diff shows only the fixed URLs.
        trailing = text[len(text.rstrip("\n")):]
        with open(collection_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(collection, indent=2, ensure_ascii=False) + trailing)
        print(ValidationReport._colorize(f"✅ Fixed {fixed_count} URLs with hardcoded versions", "GREEN"))
    else:
        print("ℹ️  No hardcoded versions found to fix")

    return fixed_count


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Validate Postman collections: structure, {{version}} use, and API viewer coverage",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  validate_collection.py              # Validate all collections in the postman/ directory
  validate_collection.py --verbose    # Validate with detailed endpoint output
  validate_collection.py --fix        # Auto-fix hardcoded API versions
  validate_collection.py --collection "Agentforce Revenue Management APIs (v68.0).postman_collection.json"   # run from postman/
        """,
    )

    parser.add_argument(
        "--collection",
        type=Path,
        help="Path to a specific collection to validate (default: all in the postman/ directory)",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose output with detailed endpoint info",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Auto-fix hardcoded API versions → {{version}}",
    )

    args = parser.parse_args()

    # Find collections
    postman_dir = Path(__file__).resolve().parent.parent
    if args.collection:
        collections = [args.collection]
    else:
        collections = sorted(postman_dir.glob("*.postman_collection.json"))

    if not collections:
        print("❌ No Postman collections found in the postman/ directory")
        return 1

    # Print header
    ValidationReport.print_header()

    # Validate each collection
    all_issues = []
    all_stats = {}
    any_fixed = False

    for collection_path in collections:
        if args.fix:
            fixed = auto_fix_hardcoded_versions(collection_path)
            any_fixed = any_fixed or (fixed > 0)

        validator = PostmanCollectionValidator(collection_path, verbose=args.verbose)
        is_valid, stats = validator.validate()
        all_issues.extend(validator.issues)
        all_stats[collection_path.stem] = stats

        ValidationReport.print_collection_report(collection_path, validator.issues, stats)

    # Print summary
    exit_code = ValidationReport.print_summary(all_issues, all_stats)

    if args.fix and any_fixed:
        print("\n💾 Collections have been updated with auto-fixes.")

    print()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
