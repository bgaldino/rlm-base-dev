#!/usr/bin/env python3
"""erd_schema.py - validate the ERD shards against their JSON Schema files in docs/erds/schema/.

The repo's gate interpreter has no `jsonschema` package, so this implements the subset the three
schemas use: type, enum, required, properties, additionalProperties, items, minItems, minProperties,
pattern, and `$ref` to `#/$defs/...`. A keyword outside that subset raises, so a schema edit cannot
silently stop being enforced.
"""

import json
import re
from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parent.parent.parent / "docs" / "erds" / "schema"
SUPPORTED = {"$schema", "$id", "$defs", "$ref", "title", "description", "type", "enum", "required",
             "properties", "additionalProperties", "items", "minItems", "minProperties", "pattern"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool}


def load(name: str) -> dict:
    return json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))


def validate(value, schema: dict, root: dict = None, path: str = "$", limit: int = 20) -> list:
    """Return up to `limit` problems as 'path: message'."""
    root = root or schema
    out = []

    def walk(v, s, p):
        if len(out) >= limit:
            return
        unknown = set(s) - SUPPORTED
        if unknown:
            raise ValueError(f"{p}: schema keyword(s) {sorted(unknown)} are not implemented in erd_schema.py")
        if "$ref" in s:
            node = root
            for part in s["$ref"].lstrip("#/").split("/"):
                node = node[part]
            return walk(v, node, p)
        if "type" in s and not (isinstance(v, TYPES[s["type"]]) and not (s["type"] != "boolean" and isinstance(v, bool))):
            return out.append(f"{p}: expected {s['type']}, got {type(v).__name__}")
        if "enum" in s and v not in s["enum"]:
            return out.append(f"{p}: {v!r} is not one of {s['enum']}")
        if "pattern" in s and not re.search(s["pattern"], v):
            return out.append(f"{p}: {v!r} does not match {s['pattern']}")
        if isinstance(v, dict):
            for k in s.get("required", []):
                if k not in v:
                    out.append(f"{p}: missing required key {k!r}")
            if "minProperties" in s and len(v) < s["minProperties"]:
                out.append(f"{p}: needs at least {s['minProperties']} properties")
            props, extra = s.get("properties", {}), s.get("additionalProperties", True)
            for k, sub in v.items():
                if k in props:
                    walk(sub, props[k], f"{p}.{k}")
                elif extra is False:
                    out.append(f"{p}: unexpected key {k!r}")
                elif isinstance(extra, dict):
                    walk(sub, extra, f"{p}.{k}")
        if isinstance(v, list):
            if "minItems" in s and len(v) < s["minItems"]:
                out.append(f"{p}: needs at least {s['minItems']} items")
            if "items" in s:
                for i, sub in enumerate(v):
                    walk(sub, s["items"], f"{p}[{i}]")

    walk(value, schema, path)
    return out[:limit]
