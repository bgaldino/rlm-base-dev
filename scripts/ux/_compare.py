"""
Compare two flexipages the way a user sees them.

Writeback uses this to prove, before it writes anything, that the new template
plus the refreshed patches give back the page the org has. What it ignores does
not show on the page: the order of the regions in the file, the order of the
properties in a component, the identifier of a field, and an empty value in a rule,
which a retrieve leaves out. (``_diff`` compares
the text per region instead, and reports a changed order of regions.)
"""
import xml.etree.ElementTree as ET
from collections import Counter
from typing import Dict, List, NamedTuple, Tuple

from scripts.ux._xml import child_text, find_elem, findall_elem, local_tag


class PageDifferences(NamedTuple):
    """``content``: something is lost, added, changed or in another place.
    ``lists``: only the order of the values of a list (buttons, columns) differs."""
    content: List[str]
    lists: List[str]


def _canonical(el: ET.Element, list_order: bool) -> tuple:
    tag = local_tag(el)
    children = [
        _canonical(child, list_order) for child in el
        if not (tag == "fieldInstance" and local_tag(child) == "identifier")
        and not (tag == "criteria" and local_tag(child) == "rightValue" and not child.text)
    ]
    if tag in ("componentInstance", "fieldInstance") or (tag == "valueList" and not list_order):
        children.sort()
    # Whitespace beside child elements is indentation; a leaf's text is content.
    return el.tag, tuple(sorted(el.attrib.items())), "" if children else el.text or "", tuple(children)


def item_label(item: ET.Element) -> str:
    """A field's name, or a component's identifier, to name a page item in a message."""
    field, component = find_elem(item, "fieldInstance"), find_elem(item, "componentInstance")
    if field is not None:
        return child_text(field, "fieldItem") or child_text(field, "identifier") or "a field"
    if component is not None:
        return child_text(component, "identifier") or child_text(component, "componentName") or "a component"
    return "an item"


def repeated(root: ET.Element) -> List[str]:
    """What the page has twice and should have once: regions of one name, items of one name, and rules
    of one item."""
    items = [item for region in findall_elem(root, "flexiPageRegions") for item in findall_elem(region, "itemInstances")]
    names = Counter(child_text(r, "name") for r in findall_elem(root, "flexiPageRegions")) + Counter(map(item_label, items))
    return [f"{name} would be on the page {n} times" for name, n in names.items() if n > 1] + [
        f"{item_label(item)} would have {n} visibility rules" for item in items for el in item
        for n in [len(findall_elem(el, "visibilityRule"))] if n > 1]


def _leaves(node: tuple, path: str = "") -> Counter:
    tag, attributes, text, children = node
    path = f"{path}/{tag.rsplit('}', 1)[-1]}" if path else tag.rsplit("}", 1)[-1]
    if not children:
        return Counter([f"{path.split('/', 2)[-1]} {text or dict(attributes) or 'empty'}"])
    return sum((_leaves(child, path) for child in children), Counter())


def _regions(root: ET.Element) -> Dict[Tuple[str, int], ET.Element]:
    """The page's regions by name; a second one of the same name counts apart."""
    seen: Counter = Counter()
    found = {}
    for region in findall_elem(root, "flexiPageRegions"):
        name = child_text(region, "name") or ""
        found[name, seen[name]] = region
        seen[name] += 1
    return found


def _region_differences(name: str, org: ET.Element, new: ET.Element) -> PageDifferences:
    org_items, new_items = findall_elem(org, "itemInstances"), findall_elem(new, "itemInstances")
    ours, theirs = ([_canonical(i, False) for i in items] for items in (org_items, new_items))
    lost, added = Counter(ours) - Counter(theirs), Counter(theirs) - Counter(ours)
    lost_by = {item_label(i): c for i, c in zip(org_items, ours) if c in lost}
    added_by = {item_label(i): c for i, c in zip(new_items, theirs) if c in added}
    found = []
    for label, canonical in lost_by.items():
        if label not in added_by:
            found.append(f"{label} would be lost from region {name}")
            continue
        before, after = _leaves(canonical), _leaves(added_by[label])
        changes = [f"without {leaf}" for leaf in before - after] + [f"with {leaf}" for leaf in after - before]
        found.append(f"{label} in region {name} would come back {', '.join(changes[:4]) or 'changed'}")
    found += [f"{label} would be added to region {name}" for label in added_by if label not in lost_by]
    if [_canonical(c, False) for c in org if local_tag(c) != "itemInstances"] != [
            _canonical(c, False) for c in new if local_tag(c) != "itemInstances"]:
        found.append(f"the settings of region {name} would change")
    if found:
        return PageDifferences(found, [])
    if ours != theirs:
        differ = [n for n, pair in enumerate(zip(ours, theirs)) if pair[0] != pair[1]]
        span = slice(differ[0], differ[-1] + 1)
        return PageDifferences([
            f"region {name} has {', '.join(map(item_label, org_items[span]))} in the org, "
            f"and would come back as {', '.join(map(item_label, new_items[span]))}"
        ], [])
    return PageDifferences([], [
        f"{item_label(item)} in region {name}" for item, other in zip(org_items, new_items)
        if _canonical(item, True) != _canonical(other, True)
    ])


def page_differences(org_root: ET.Element, new_root: ET.Element) -> PageDifferences:
    """How ``new_root`` differs from the org's page, in words. Both lists are empty for the same page."""
    org, new = _regions(org_root), _regions(new_root)
    content = [f"region {name} would be lost" for name, n in org if (name, n) not in new]
    content += [f"region {name} would be added" for name, n in new if (name, n) not in org]
    lists: List[str] = []
    for key in org:
        if key in new:
            region = _region_differences(key[0], org[key], new[key])
            content += region.content
            lists += region.lists
    settings = [Counter(_canonical(c, False) for c in root if local_tag(c) != "flexiPageRegions")
                for root in (org_root, new_root)]
    if settings[0] != settings[1]:
        content.append("the page's own settings would change")
    return PageDifferences(content, lists)
