"""Every token of a shipped document template comes out of the template's own data mappers.

A token that its transform does not pass on, or that its extract does not read, prints blank, and no
deploy and no generation reports it. A template without data mappers (Context Service) is not covered."""
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NS = "{http://soap.sforce.com/2006/04/metadata}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PLATFORM_MAPPERS = {"BillingDocumentGenerationTransformInvoiceDetails"}  # not in the repository
MAPPERS = {}  # template: (extract, transform)
for _path in sorted(ROOT.glob("unpackaged/post_*/documentTemplates/*.dt-meta.xml")):
    _root = ET.parse(_path).getroot()
    _pair = [_root.findtext(f"{NS}{kind}OmniDataTransformName") for kind in ("extract", "mapper")]
    if _pair[1] and _pair[1] not in PLATFORM_MAPPERS:
        MAPPERS[_path.with_name(_path.name.removesuffix("-meta.xml"))] = _pair
each_template = pytest.mark.parametrize("template", MAPPERS, ids=lambda p: p.stem)


def active_items(mapper):
    (path,) = ROOT.glob(f"unpackaged/post_*/omniDataTransforms/{mapper}_1.rpt-meta.xml")
    return [i for i in ET.parse(path).getroot().iter(f"{NS}omniDataTransformItem") if i.findtext(f"{NS}disabled") != "true"]


def fields(mapper, *kinds):
    """The values of ``kinds`` in the mapper's active items."""
    return {i.findtext(f"{NS}{kind}") for i in active_items(mapper) for kind in kinds} - {None, ""}


def tokens(text, passed):
    """The tokens of a document's text with the lists they stand in, as the token list writes them. A section
    that is not one of the mapper's lists is a condition: it is a token itself, and adds no level."""
    lists = {name.rsplit(":", 1)[0] for name in passed if ":" in name}
    found, inside, open_ = set(), [], []
    for mark, name in re.findall(r"\{\{([#/]?)(.*?)\}\}", text):
        if mark == "/":
            assert open_.pop() == name, f"{{{{/{name}}}}} closes another section"
            if inside and inside[-1] == name:
                inside.pop()
            continue
        path = ":".join([*inside, name])
        if mark == "#":
            open_.append(name)
        if mark == "#" and path in lists:
            inside.append(name)
        else:
            found.add(path)
    assert not open_, f"{open_} stay open"
    return found


def text_of(docx):
    with zipfile.ZipFile(docx) as z:
        parts = [z.read(n) for n in z.namelist() if re.fullmatch(r"word/(document|header\d*|footer\d*)\.xml", n)]
    return "".join(t.text or "" for part in parts for t in ET.fromstring(part).iter(f"{W}t"))


def test_there_are_templates_to_check():
    assert "RLM_QuoteProposal_1" in {p.stem for p in MAPPERS}


@pytest.mark.parametrize("text, want", [
    ("{{A}}{{#Line}}{{B}}{{#Sub}}{{B}}{{/Sub}}{{/Line}}", {"A", "Line:B", "Line:Sub:B"}),
    ("{{#Line}}{{#B}}{{B}}%{{/B}}{{/Line}}", {"Line:B"}),  # a condition inside a list
    ("{{#Shown}}{{A}}{{/Shown}}", {"Shown", "A"}),
    ("{{Unit Price}}", {"Unit Price"}),
])
def test_tokens(text, want):
    assert tokens(text, {"A", "Line:B", "Line:Sub:B"}) == want


@each_template
def test_the_transform_passes_every_token(template):
    passed = fields(MAPPERS[template][1], "outputFieldName")
    assert sorted(tokens(text_of(template), passed) - passed) == []


@each_template
def test_the_extract_reads_what_the_transform_takes(template):
    extract, transform = MAPPERS[template]
    known = fields(extract, "outputFieldName") | fields(transform, "formulaResultPath")
    assert sorted(fields(transform, "inputFieldName") - known) == []


def test_a_bundled_products_discount_is_fed_by_itself():
    """The sets above would also pass with this output left empty, or fed by another field."""
    feeds = [i.findtext(f"{NS}inputFieldName") for i in active_items("RLMQuoteTransformBasic")
             if i.findtext(f"{NS}outputFieldName") == "Line:CQL:Discount"]
    assert feeds == ["Line:CQL:Discount"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
