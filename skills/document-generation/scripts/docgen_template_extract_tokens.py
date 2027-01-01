"""
Extract all mustache tokens from a .docx template.

Parses paragraphs, tables, headers, and footers for:
  - {{field}} — simple value tokens
  - {{#Section}} / {{/Section}} — repeating block boundaries
  - {{IMG_name}} — dynamic image tokens

Outputs a structured report useful for validating alignment between
a .docx template and its Transform ODT output keys.

With --validate-transform it also reads the mapper's items from the org and lists what differs.

Org access: reads.

Exit codes: 0 done, also when the template and the mapper differ; 1 a mapper the org does not hold, or a failed query;
2 wrong options, a template that is missing or not a readable .docx, no `sf` CLI, or an org that cannot be read.

Usage:
  python3 "<skill_dir>/scripts/docgen_template_extract_tokens.py" /path/to/template.docx
  python3 "<skill_dir>/scripts/docgen_template_extract_tokens.py" /path/to/template.docx --json
  python3 "<skill_dir>/scripts/docgen_template_extract_tokens.py" /path/to/template.docx --validate-transform RLMQuoteProposalTransform --target-org dev-scratch
"""
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from _odt_cli import OdtArgumentParser, OneOrg, check_org, run_query, stop  # noqa: E402
    from _soql import soql_escape  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
TOKEN_RE = re.compile(r"\{\{([^}]+)\}\}")


def extract_text_from_xml(xml_content):
    root = ET.fromstring(xml_content)
    texts = []
    for elem in root.iter(f"{{{WORD_NS}}}t"):
        if elem.text:
            texts.append(elem.text)
    return "".join(texts)


def extract_paragraphs_from_xml(xml_content):
    root = ET.fromstring(xml_content)
    paragraphs = []
    for para in root.iter(f"{{{WORD_NS}}}p"):
        runs = []
        for t in para.iter(f"{{{WORD_NS}}}t"):
            if t.text:
                runs.append(t.text)
        if runs:
            paragraphs.append("".join(runs))
    return paragraphs


def extract_tokens_from_docx(docx_path):
    tokens = {
        "fields": [],
        "sections_open": [],
        "sections_close": [],
        "images": [],
        "all": [],
    }

    try:
        with zipfile.ZipFile(docx_path, "r") as z:
            parts = []
            for name in z.namelist():
                if name.endswith(".xml") and (
                    "document" in name
                    or "header" in name
                    or "footer" in name
                ):
                    parts.append(name)

            if "word/document.xml" not in parts:
                stop(f"'{docx_path}' is not a valid .docx file: it has no word/document.xml")
            all_text = ""
            for part in parts:
                try:
                    paragraphs = extract_paragraphs_from_xml(z.read(part))
                except Exception:  # damaged, encrypted, packed in an unknown way, no XML, an unknown encoding
                    stop(f"'{docx_path}' is not a valid .docx file")
                all_text += "\n".join(paragraphs) + "\n"

    # ValueError: a name in the archive that cannot be decoded; NotImplementedError: it asks for a newer zip version
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        stop(f"'{docx_path}' is not a valid .docx file")
    except OSError:
        stop(f"the .docx file is missing or cannot be read: {docx_path}")

    seen = set()
    for match in TOKEN_RE.finditer(all_text):
        token = match.group(1)
        if token in seen:
            continue
        seen.add(token)
        tokens["all"].append(token)

        if token.startswith("#"):
            tokens["sections_open"].append(token[1:])
        elif token.startswith("/"):
            tokens["sections_close"].append(token[1:])
        elif token.startswith("IMG_"):
            tokens["images"].append(token)
        else:
            tokens["fields"].append(token)

    return tokens


def text_rows(fields, source, org):
    """The rows of `SELECT <fields> <source>`, or exit 1: a field that is not text is a failed query, and only an Id
    may not be null."""
    rows = run_query(f"SELECT {', '.join(fields)} {source}", org, fields)
    if rows is None:  # run_query printed why
        sys.exit(1)
    if not all(isinstance(row[field], str) or (row[field] is None and field != "Id") for row in rows for field in fields):
        print("ERROR: a query to the org failed, or its answer could not be read", file=sys.stderr)
        sys.exit(1)
    return rows


def validate_against_transform(tokens, odt_name, org):
    records = text_rows(["Id"], f"FROM OmniDataTransform WHERE Name = '{soql_escape(odt_name)}'", org)
    if not records:
        print(f"ERROR: Transform ODT '{odt_name}' not found", file=sys.stderr)
        sys.exit(1)

    items = text_rows(
        ["OutputFieldName", "OutputObjectName", "FormulaExpression"],
        f"FROM OmniDataTransformItem WHERE OmniDataTransformationId = '{soql_escape(records[0]['Id'])}'",
        org,
    )

    transform_outputs = set()
    for item in items:
        out = item.get("OutputFieldName")
        if out and out != "Formula":
            transform_outputs.add(out)
            if ":" in out:
                transform_outputs.add(out.split(":")[0])
        obj = item.get("OutputObjectName")
        if obj and obj not in ("json", "Formula"):
            transform_outputs.add(obj)

    template_expects = set(tokens["fields"] + tokens["images"])
    for section in tokens["sections_open"]:
        template_expects.add(section)

    missing = template_expects - transform_outputs
    extra = transform_outputs - template_expects

    return {
        "missing_in_transform": sorted(missing),
        "extra_in_transform": sorted(extra),
        "aligned": sorted(template_expects & transform_outputs),
    }


def main():
    parser = OdtArgumentParser(description=__doc__)
    parser.add_argument("docx", help="Path to .docx template file")
    parser.add_argument(
        "--json", action="store_true", dest="json_output", help="Output as JSON; not with --validate-transform"
    )
    parser.add_argument(
        "--validate-transform",
        metavar="ODT_NAME",
        help="Compare tokens against a Transform ODT's output keys",
    )
    parser.add_argument("--target-org", action=OneOrg, help="SF CLI target org (required with --validate-transform)")
    args = parser.parse_args()
    if args.validate_transform is not None and not args.validate_transform.strip():
        stop("--validate-transform is blank, as an unset shell variable gives; name a mapper")
    if args.validate_transform and args.json_output:
        stop("--json has no comparison; give --json or --validate-transform, not both")
    if args.validate_transform and not args.target_org:
        parser.error("--validate-transform needs --target-org")

    tokens = extract_tokens_from_docx(args.docx)
    if args.validate_transform:
        check_org(args.target_org)

    if args.json_output:
        print(json.dumps(tokens, indent=2))
        return

    print(f"Template: {args.docx}")
    print(f"Total unique tokens: {len(tokens['all'])}")

    if tokens["fields"]:
        print(f"\nField tokens ({len(tokens['fields'])}):")
        for t in sorted(tokens["fields"]):
            print(f"  {{{{ {t} }}}}")

    if tokens["sections_open"]:
        print(f"\nSection blocks ({len(tokens['sections_open'])}):")
        for t in sorted(tokens["sections_open"]):
            matched = t in tokens["sections_close"]
            status = "✓ closed" if matched else "✗ UNCLOSED"
            print(f"  {{{{#{t}}}}} ... {{{{/{t}}}}}  [{status}]")

    unclosed = set(tokens["sections_open"]) - set(tokens["sections_close"])
    unopened = set(tokens["sections_close"]) - set(tokens["sections_open"])
    if unclosed:
        print(f"\n⚠ Unclosed sections: {sorted(unclosed)}")
    if unopened:
        print(f"\n⚠ Close without open: {sorted(unopened)}")

    if tokens["images"]:
        print(f"\nImage tokens ({len(tokens['images'])}):")
        for t in sorted(tokens["images"]):
            print(f"  {{{{ {t} }}}}")

    if args.validate_transform:
        print(f"\n--- Validating against Transform: {args.validate_transform} ---")
        result = validate_against_transform(tokens, args.validate_transform, args.target_org)
        if result["aligned"]:
            print(f"  ✓ Aligned ({len(result['aligned'])}): {result['aligned']}")
        if result["missing_in_transform"]:
            print(
                f"  ✗ Template expects but Transform doesn't provide "
                f"({len(result['missing_in_transform'])}): "
                f"{result['missing_in_transform']}"
            )
        if result["extra_in_transform"]:
            print(
                f"  ℹ Transform provides but template doesn't use "
                f"({len(result['extra_in_transform'])}): "
                f"{result['extra_in_transform']}"
            )


if __name__ == "__main__":
    main()
