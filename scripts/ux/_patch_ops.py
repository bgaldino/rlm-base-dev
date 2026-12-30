"""
Flexipage patch types — one entry per type in ``FLEXIPAGE_OPS``.

Each patch type in ``templates/flexipages/patches/<feature>/<Page>.yml`` has
these operations, kept side by side so a new type cannot be half-supported:

  apply    (root, patch, logger)                 assembly: add the patch to a page
  reverse  (root, patch, template_root, logger)  writeback: take it out of an org page;
                                                 returns REMOVED, ABSENT or FAILED
  describe (patch) -> str                        manifest text
  refresh  (patch, page) -> patch or None        writeback: re-derive the patch from
                                                 the org page; None drops it
  place    (patch, page) -> patch or None        writeback, for a type that puts items at a
                                                 place: the same patch at the place its items
                                                 have in the org page

Writeback works patch by patch. ``root`` is the org page without the patches
applied later, and ``template_root`` the page as it was when this patch was
applied (the template, with the earlier patches). ``page`` is a ``PagePair``.
"""
import copy
import re
from collections import Counter
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Set, Tuple
from xml.sax.saxutils import escape

from scripts.ux._context import UxError
from scripts.ux._flags import SALES_TXN_LINE_EDITOR_IDENTIFIER
from scripts.ux._xml import (
    SF_NS_TAG,
    child_text,
    component_value_list,
    find_elem,
    findall_elem,
    fragment_text,
    indented_text,
    item_value,
    list_values,
    local_tag,
    make_elem,
    make_value_item,
    normalize_xml,
    parse_fragment,
    remove_values,
    sub_elem,
    value_items,
    value_lists,
)

#: Results of a reverse operation.
REMOVED = "removed"   # element found and removed
ABSENT = "absent"     # already absent (idempotent success)
FAILED = "failed"     # reverse could not be applied

Patch = Dict[str, Any]


class PagePair(NamedTuple):
    """A page's regenerated template, and the org page with the patch on it but none of the later ones.
    ``neighbors`` names the items a patch may be placed beside: those of the template and of the
    earlier patches that every build with this one has. Another's can be missing in a build.
    ``was`` is the page that the patch was applied to before the org's edits. An entry for what that
    page had already follows the org only if it said the same: then every patch that names it does."""
    base_root: ET.Element
    org_root: ET.Element
    neighbors: FrozenSet[str] = frozenset()
    was: Optional[ET.Element] = None


class PatchOp(NamedTuple):
    apply: Callable[[ET.Element, Patch, Any], None]
    reverse: Callable[[ET.Element, Patch, Optional[ET.Element], Any], str]
    describe: Callable[[Patch], str]
    refresh: Callable[[Patch, PagePair], Optional[Patch]]
    place: Callable[[Patch, PagePair], Optional[Patch]] = lambda patch, page: None


def _found(removed: bool) -> str:
    return REMOVED if removed else ABSENT


def _action_name(action: Any) -> str:
    """An insert_action entry is either a bare action name (str) or a dict with
    a 'name' key plus optional 'visibility' criteria."""
    if isinstance(action, dict):
        return action.get("name", "")
    return action


def _patch_field_values(patch: Patch) -> List[str]:
    """Normalize a patch that accepts either `field` or `fields`."""
    fields = patch.get("fields")
    if fields:
        return [field for field in fields if field]
    field = patch.get("field")
    return [field] if field else []


def _new_list_anchor(values: List[str], names: Set[str], own: Set[str]) -> Optional[str]:
    """What ``names`` in the list ``values`` can go after, now that the org dropped their anchor: the
    nearest value before them that the template has (``own``). Another patch's can be missing in a build,
    or added later, so it comes last. With none before them, the template's first after them: they are
    then on the page, one place off."""
    first = min((i for i, v in enumerate(values) if v in names), default=len(values))
    before = [v for v in reversed(values[:first]) if v]
    after = [v for v in values[first:] if v and v not in names]
    pools = [v for v in before if v in own], [v for v in after if v in own], before
    return next((pool[0] for pool in pools if pool), None)


def _all_values(root: ET.Element, prop_name: str) -> List[str]:
    return [v for vlist in value_lists(root, prop_name) for v in list_values(vlist)]


# ---------------------------------------------------------------------------
# remove_action
# ---------------------------------------------------------------------------


def _apply_remove_action(root: ET.Element, patch: Patch, logger) -> None:
    action = patch.get("action")
    if not action:
        raise UxError(f"remove_action patch missing 'action': {patch}")
    for vlist in value_lists(root, "actionNames"):
        for item in value_items(vlist):
            if item_value(item) == action:
                vlist.remove(item)
                return
    if not patch.get("ignore_missing", False):
        logger.warning(f"remove_action: action '{action}' not found in flexipage")


def _remove_action_lists(template_root: ET.Element, root: ET.Element, action: str):
    """The actionNames lists a remove_action patch touched, as ``(t_list, org_list)``.

    ``t_list`` is the first template list holding ``action``, the one the forward
    patch removed it from. ``org_list`` is the org list that shares the most
    other actions with it; a tie goes to the list at the same position, and is
    otherwise ambiguous (None). Action names repeat across lists (``New`` is on
    many), so the org list must be matched rather than searched for the name.
    """
    t_lists = list(value_lists(template_root, "actionNames"))
    t_index = next((i for i, v in enumerate(t_lists) if action in list_values(v)), None)
    if t_index is None:
        return None, None
    t_list = t_lists[t_index]
    others = set(list_values(t_list)) - {action}
    org_lists = list(value_lists(root, "actionNames"))
    overlap = [len(others & set(list_values(v))) for v in org_lists]
    best = max(overlap, default=0)
    if not best:
        return t_list, None
    tied = [i for i, n in enumerate(overlap) if n == best]
    if len(tied) == 1:
        return t_list, org_lists[tied[0]]
    return t_list, (org_lists[t_index] if t_index in tied else None)


def _reverse_remove_action(root, patch, template_root, logger) -> str:
    """Put back the action the patch removed, copied from the template and placed
    after the nearest template action that precedes it in the matching org list."""
    action = patch.get("action")
    if not action:
        return ABSENT
    if template_root is None:
        return FAILED
    t_list, vlist = _remove_action_lists(template_root, root, action)
    if t_list is None:  # the page did not have it, so the patch took nothing off
        return ABSENT
    if vlist is None:
        logger.error(f"the org's page has no list, or more than one, that can be the one the entry takes {action} off")
        return FAILED
    org_items = {item_value(item): item for item in value_items(vlist)}
    if action in org_items:
        return ABSENT
    t_items = value_items(t_list)
    names = [item_value(item) for item in t_items]
    idx = names.index(action)
    anchor = next((org_items[n] for n in reversed(names[:idx]) if n in org_items), None)
    at = list(vlist).index(anchor) + 1 if anchor is not None else 0
    vlist.insert(at, copy.deepcopy(t_items[idx]))
    return REMOVED


def _refresh_remove_action(patch: Patch, page: PagePair) -> Optional[Patch]:
    """Drop the patch once the org list it removed from has the action again."""
    action = patch.get("action")
    t_list, vlist = _remove_action_lists(page.base_root, page.org_root, action)
    if t_list is None:
        return None if action in _all_values(page.org_root, "actionNames") else patch
    return None if vlist is not None and action in list_values(vlist) else patch


# ---------------------------------------------------------------------------
# insert_action
# ---------------------------------------------------------------------------


#: What a visibility rule can compare with, in the platform's words.
OPERATORS = ("CONTAINS", "EQUAL", "NE", "GT", "GE", "LT", "LE")


def _check_settings(entry: Any, *keys: str) -> None:
    """Refuse the settings of a button or field that assembly would not apply as they are written: with a
    misspelled key a hidden one would show to everyone, and an unquoted true would be compared as "True"."""
    if isinstance(entry, str) and entry.strip():
        return
    entry = entry if isinstance(entry, dict) else {"an entry": entry}
    rules = entry.get("visibility", [])
    if (not isinstance(entry.get("name"), str) or not entry["name"].strip() or set(entry) - {"name", "visibility", *keys}
            or entry.get("uiBehavior", "none") not in ("none", "required", "readonly")
            or not isinstance(rules, list)
            or any(not isinstance(c, dict) or not c.get("field") or "value" not in c or set(c) - {"field", "operator", "value"}
                   or not all(isinstance(text, str) or (key, text) == ("value", None) for key, text in c.items())
                   or c.get("operator", "EQUAL") not in OPERATORS
                   for c in rules)):
        form = "".join(f", {key}: required|readonly" for key in keys)
        raise UxError(f"an entry is a name, or {{name{form}, visibility: [{{field, operator, value}}]}} "
                      f"with each of the three in quotes (value: \"\" compares with blank), and an operator of {', '.join(OPERATORS)}: {entry}")


def _check_same(patch_type: str, entry: Any, on_page: List[Any]) -> None:
    """Refuse an entry with settings for a button or field that the page has already with others: they would not
    be applied. ``on_page`` is the entry as each one on the page would have it."""
    if isinstance(entry, dict) and (entry.get("visibility") or entry.get("uiBehavior")) and entry not in on_page:
        raise UxError(f"{patch_type}: the page has '{entry['name']}' already, with other settings than {entry}. "
                      "They belong in the template or the patch that adds it")


def _append_visibility_rule(item: ET.Element, criteria: List[Dict[str, Any]]) -> None:
    """Add a <visibilityRule> with one <criteria> per entry. Multiple criteria are
    ANDed (FlexiPage default with no booleanFilter). Each criteria entry is
    {field, operator, value}; an empty or null value omits <rightValue>, which tests
    for a blank field; field may be 'Record.X' or a full '{!Record.X}'."""
    if not criteria:
        return
    vr = sub_elem(item, "visibilityRule")
    for crit in criteria:
        field = str(crit.get("field", "")).strip()
        left = field if field.startswith("{!") else "{!" + field + "}"
        c = sub_elem(vr, "criteria")
        sub_elem(c, "leftValue", left)
        sub_elem(c, "operator", str(crit.get("operator", "EQUAL")))
        value = _crit_value(crit)
        if value:  # no rightValue = compare with blank (writeback reads it back as "")
            sub_elem(c, "rightValue", value)


def _apply_insert_action(root: ET.Element, patch: Patch, logger) -> None:
    """Insert action valueListItems immediately after the anchor action.
    Skips actions already present anywhere in the list (idempotent). Each action
    is either a bare name (str) or a dict {name, visibility:[{field,operator,value}]}."""
    anchor = patch.get("after")
    actions = patch.get("actions", [])
    if not anchor or not actions:
        raise UxError(f"insert_action patch missing 'after' or 'actions': {patch}")
    for action in actions:
        _check_settings(action)
    for vlist in value_lists(root, "actionNames"):
        children = list(vlist)
        existing = {item_value(item): item for item in children}
        for i, item in enumerate(children):
            if item_value(item) != anchor:
                continue
            offset = 0
            for action in actions:
                name = _action_name(action)
                if name in existing:
                    _check_same("insert_action", action, [_action_entry(action, existing[name])])
                if not name or name in existing:
                    continue  # missing name or already present, skip
                new_item = make_value_item(name)
                if isinstance(action, dict):
                    _append_visibility_rule(new_item, action.get("visibility", []))
                vlist.insert(i + 1 + offset, new_item)
                existing[name] = new_item
                offset += 1
            return
    logger.warning(f"insert_action anchor '{anchor}' not found in flexipage")


def _insert_action_list(root: ET.Element, anchor: Optional[str], names: Iterable[str]):
    """The actionNames list an insert_action patch targets, as ``(vlist, ambiguous)``.

    That is the list holding the ``after`` anchor, as the forward patch picks it.
    If the org has dropped the anchor, it is the one list still holding any of
    ``names``; ``ambiguous`` is True when several lists hold them.
    """
    vlists = list(value_lists(root, "actionNames"))
    for vlist in vlists:
        if anchor and anchor in list_values(vlist):
            return vlist, False
    names = set(names)
    holding = [vlist for vlist in vlists if names & set(list_values(vlist))]
    if len(holding) > 1:
        return None, True
    return (holding[0] if holding else None), False


def reverse_insert_action(root: ET.Element, patch: Patch, template_root: Optional[ET.Element] = None) -> str:
    """Remove the actions an insert_action patch inserted; return REMOVED, ABSENT or FAILED.

    Mirrors the forward patch: it targets the actionNames list holding the
    ``after`` anchor and never inserts an action that list already has, so the
    template's own actions in that list are left alone. If the org dropped the
    anchor, the one list still holding the inserted actions is used.

    FAILED when several lists hold the actions, or when an inserted action the
    template lacks survives in another list (the org moved it), since writing
    the page back would then bake it into the template. Surviving copies are
    counted, not just named: the template owning an action in one list does
    not account for a second copy the org added elsewhere.
    """
    anchor = patch.get("after")
    names = {_action_name(a) for a in patch.get("actions", [])} - {""}
    owned: Counter = Counter()
    if template_root is not None:
        owned = Counter(_all_values(template_root, "actionNames"))
        t_list, _ = _insert_action_list(template_root, anchor, ())
        names -= set(list_values(t_list)) if t_list is not None else set(owned)
    vlist, ambiguous = _insert_action_list(root, anchor, names)
    if ambiguous:
        return FAILED
    removed = vlist is not None and remove_values(vlist, names)
    left = Counter(v for v in _all_values(root, "actionNames") if v in names)
    if any(count > owned[name] for name, count in left.items()):
        return FAILED
    return _found(removed)


def _reverse_insert_action(root, patch, template_root, logger) -> str:
    return reverse_insert_action(root, patch, template_root)


def _describe_insert_action(patch: Patch) -> str:
    names = [_action_name(a) for a in patch.get("actions", [])]
    return f"insert actions: {', '.join(n for n in names if n)}"


def _crit_value(crit: Dict[str, Any]) -> str:
    """A patch value as text; a YAML-null value is blank, not "None"."""
    value = crit.get("value")
    return "" if value is None else str(value)


def _criteria_key(crit: Dict[str, Any]):
    field = str(crit.get("field", "")).strip()
    left = field if field.startswith("{!") else "{!" + field + "}"
    return (left, str(crit.get("operator", "EQUAL")), _crit_value(crit))


def _org_visibility(item: ET.Element) -> List[Dict[str, Any]]:
    """An action item's visibilityRule criteria, in the patch's {field, operator, value} form."""
    vr = find_elem(item, "visibilityRule")
    criteria = []
    for c in findall_elem(vr, "criteria") if vr is not None else []:
        left = child_text(c, "leftValue") or ""
        field = left[2:-1] if left.startswith("{!") and left.endswith("}") else left
        criteria.append({
            "field": field,
            "operator": child_text(c, "operator") or "EQUAL",
            "value": child_text(c, "rightValue") or "",
        })
    return criteria


def _action_entry(action: Any, item: ET.Element) -> Any:
    """The ``actions`` entry for ``item``, the button as a page has it: ``action`` itself when that says the same."""
    criteria = _org_visibility(item)
    old = action if isinstance(action, dict) else {"name": action}
    if [_criteria_key(c) for c in criteria] == [_criteria_key(c) for c in old.get("visibility", [])]:
        return action
    return {**old, "visibility": criteria} if criteria else old["name"]


def refresh_insert_action(patch: Patch, page: PagePair) -> Optional[Patch]:
    """Keep the patch actions still present in the org, with the org's visibility
    criteria. An entry stays a bare name until the org gives it criteria."""
    actions = patch.get("actions", [])
    anchor = patch.get("after")
    names = {_action_name(a) for a in actions}
    was_list = _insert_action_list(page.was, anchor, ())[0] if page.was is not None else None
    had = {item_value(item): item for item in value_items(was_list)} if was_list is not None else {}
    vlist, ambiguous = _insert_action_list(page.org_root, anchor, names)
    if ambiguous:
        return patch  # cannot tell which list is the patch's; diff reports the drift
    items = value_items(vlist) if vlist is not None else []
    org_items: Dict[str, ET.Element] = {item_value(item): item for item in items}
    if anchor and vlist is not None and anchor not in org_items:
        values = [item_value(item) for item in items]
        new = _new_list_anchor(values, names, set(_all_values(page.base_root, "actionNames")))
        if new is None:
            return patch  # nothing to anchor to
        patch = {**patch, "after": new}
    refreshed = []
    for action in actions:
        name = _action_name(action)
        if name in org_items:
            says_so = name not in had or _action_entry(action, had[name]) == action
            refreshed.append(_action_entry(action, org_items[name]) if says_so else action)
    if refreshed == actions:
        return patch
    return {**patch, "actions": refreshed} if refreshed else None


# ---------------------------------------------------------------------------
# add_display_field
# ---------------------------------------------------------------------------


def _apply_add_display_field(root: ET.Element, patch: Patch, logger) -> None:
    """Append a display field to the displayFields valueList (idempotent)."""
    field = patch.get("field")
    if not field:
        raise UxError(f"add_display_field patch missing 'field': {patch}")
    for vlist in value_lists(root, "displayFields"):
        if field not in {item_value(item) for item in value_items(vlist)}:
            vlist.append(make_value_item(field))
        return
    logger.warning("add_display_field: displayFields valueList not found")


def _first_display_fields(root) -> List[str]:
    vlist = next(value_lists(root, "displayFields"), None) if root is not None else None
    return list_values(vlist) if vlist is not None else []


def _reverse_add_display_field(root, patch, template_root, logger) -> str:
    """Mirrors the forward patch: the first displayFields list only, and never a
    field that list already has in the template (the forward patch skips those)."""
    field = patch.get("field")
    if not field or field in _first_display_fields(template_root):
        return ABSENT
    vlist = next(value_lists(root, "displayFields"), None)
    removed = vlist is not None and remove_values(vlist, {field})
    # Copies beyond the template's (in other lists) were moved or duplicated
    # from the patch; writing back would bake them in.
    template_count = _all_values(template_root, "displayFields").count(field) if template_root is not None else 0
    if _all_values(root, "displayFields").count(field) > template_count:
        return FAILED
    return _found(removed)


def _refresh_add_display_field(patch: Patch, page: PagePair) -> Optional[Patch]:
    return patch if patch.get("field", "") in _first_display_fields(page.org_root) else None


# ---------------------------------------------------------------------------
# add_sales_txn_line_editor_field
# ---------------------------------------------------------------------------


def _line_editor_target(patch: Patch):
    return (
        patch.get("component_identifier", SALES_TXN_LINE_EDITOR_IDENTIFIER),
        patch.get("property", "displayFields"),
    )


def _apply_add_sales_txn_line_editor_field(root: ET.Element, patch: Patch, logger) -> None:
    """Add values to the Line Editor property's valueList, skipping ones already
    present; inserted after ``after`` when given, else appended."""
    fields = _patch_field_values(patch)
    if not fields:
        raise UxError(f"add_sales_txn_line_editor_field patch missing 'field' or 'fields': {patch}")
    component_identifier, prop_name = _line_editor_target(patch)
    after = patch.get("after")
    vlist = component_value_list(root, component_identifier, prop_name)
    if vlist is not None:
        children = list(vlist)
        existing = {item_value(item) for item in children}
        to_add = [f for f in fields if f not in existing]
        insert_at = len(children)
        if to_add and after:
            insert_at = next((i + 1 for i, item in enumerate(children) if item_value(item) == after), -1)
        if insert_at >= 0:
            for offset, value in enumerate(to_add):
                vlist.insert(insert_at + offset, make_value_item(value))
            return
    logger.warning(
        "add_sales_txn_line_editor_field: "
        f"{component_identifier}.{prop_name} valueList or anchor '{after}' not found"
    )


def _reverse_add_sales_txn_line_editor_field(root, patch, template_root, logger) -> str:
    target = _line_editor_target(patch)
    keep = set()
    if template_root is not None:
        t_vlist = component_value_list(template_root, *target)
        keep = set(list_values(t_vlist)) if t_vlist is not None else set()
    fields = set(_patch_field_values(patch)) - keep
    vlist = component_value_list(root, *target)
    removed = bool(fields) and vlist is not None and remove_values(vlist, fields)
    # Copies beyond the template's, in any other component or property list,
    # were moved or duplicated from the patch; writing back would bake them in.
    left = Counter(v for v in _every_list_value(root) if v in fields)
    owned = Counter(_every_list_value(template_root)) if template_root is not None else Counter()
    if any(count > owned[field] for field, count in left.items()):
        return FAILED
    return _found(removed)


def _every_list_value(root: ET.Element) -> List[str]:
    """Every valueList value on the page, whatever property holds it."""
    return [item_value(item) for vlist in root.iter(f"{SF_NS_TAG}valueList") for item in value_items(vlist)]


def _describe_add_sales_txn_line_editor_field(patch: Patch) -> str:
    fields = patch.get("fields") or [patch.get("field", "?")]
    prop_name = patch.get("property", "displayFields")
    return f"add Sales Transaction Line Editor {prop_name}: {', '.join(fields)}"


def _refresh_add_sales_txn_line_editor_field(patch: Patch, page: PagePair) -> Optional[Patch]:
    """Keep only patched Line Editor fields still present in the org state."""
    fields = _patch_field_values(patch)
    vlist = component_value_list(page.org_root, *_line_editor_target(patch))
    if not fields or vlist is None:
        # Component/property/valueList not found in the org state — cannot
        # determine which fields survive, so leave the patch unchanged rather
        # than dropping all of its fields (the org may use a different
        # component identifier or property name).
        return patch
    org_values = list_values(vlist)
    org_fields = set(org_values)
    if patch.get("after") and patch["after"] not in org_fields and org_fields & set(fields):
        own = component_value_list(page.base_root, *_line_editor_target(patch))
        new = _new_list_anchor(org_values, set(fields), set(list_values(own)) if own is not None else set())
        patch = {**patch, "after": new} if new else {k: v for k, v in patch.items() if k != "after"}
    surviving = [field for field in fields if field in org_fields]
    if surviving == fields:
        return patch
    if not surviving:
        return None
    if "fields" in patch:
        return {**patch, "fields": surviving}
    if len(surviving) == 1:
        return {**patch, "field": surviving[0]}
    updated = {k: v for k, v in patch.items() if k != "field"}
    updated["fields"] = surviving
    return updated


# ---------------------------------------------------------------------------
# add_facet_field
# ---------------------------------------------------------------------------


def _facet_regions(root: ET.Element) -> List[ET.Element]:
    return [r for r in findall_elem(root, "flexiPageRegions") if child_text(r, "type") == "Facet"]


def _field_item(item: ET.Element) -> Optional[str]:
    fi = find_elem(item, "fieldInstance")
    return child_text(fi, "fieldItem") if fi is not None else None


def _facet_field_instances(root: ET.Element) -> Dict[str, List[ET.Element]]:
    """The items of each field in the Facet regions, in document order."""
    found: Dict[str, List[ET.Element]] = {}
    for region in _facet_regions(root):
        for item in findall_elem(region, "itemInstances"):
            field = _field_item(item)
            if field:
                found.setdefault(field[len("Record."):] if field.startswith("Record.") else field, []).append(item)
    return found


def get_facet_field_items(root: ET.Element) -> List[str]:
    """The fields (without 'Record.') in the Facet regions, in document order."""
    return list(_facet_field_instances(root))


def _facet_field_name(entry: Any) -> str:
    """The field of a ``fields`` entry: a bare name, or a dict with a 'name' key plus the field's
    'uiBehavior' (required, readonly) and 'visibility' criteria."""
    return _action_name(entry)


def _make_field_instance_item(entry: Any) -> ET.Element:
    """Build an <itemInstances><fieldInstance>...<fieldItem>Record.FIELD</fieldItem>"""
    settings = entry if isinstance(entry, dict) else {}
    field_api_name = _facet_field_name(entry)
    item = make_elem("itemInstances")
    fi = sub_elem(item, "fieldInstance")
    fip = sub_elem(fi, "fieldInstanceProperties")
    sub_elem(fip, "name", "uiBehavior")
    sub_elem(fip, "value", settings.get("uiBehavior", "none"))
    sub_elem(fi, "fieldItem", f"Record.{field_api_name}")
    sub_elem(fi, "identifier", f"Record{field_api_name}Field")
    _append_visibility_rule(fi, settings.get("visibility", []))
    return item


def _facet_field_entry(entry: Any, item: ET.Element) -> Any:
    """The ``fields`` entry for ``item``, the field as the org has it: ``entry`` itself when that says the same."""
    fi = find_elem(item, "fieldInstance")
    behavior = next((child_text(p, "value") for p in findall_elem(fi, "fieldInstanceProperties")
                     if child_text(p, "name") == "uiBehavior"), "none")
    criteria = _org_visibility(fi)
    old = entry if isinstance(entry, dict) else {}
    if behavior == old.get("uiBehavior", "none") and (
            [_criteria_key(c) for c in criteria] == [_criteria_key(c) for c in old.get("visibility", [])]):
        return entry
    new = {"name": _facet_field_name(entry)}
    if behavior != "none":
        new["uiBehavior"] = behavior
    if criteria:
        new["visibility"] = criteria
    return new if len(new) > 1 else new["name"]


def _insert_facet_fields(root: ET.Element, fields: List[Any], after: str) -> bool:
    """Insert field instances after the ``after`` field. False if it is missing."""
    for region in findall_elem(root, "flexiPageRegions"):
        for item in findall_elem(region, "itemInstances"):
            if _field_item(item) == f"Record.{after}":
                at = list(region).index(item) + 1
                for j, field in enumerate(fields):
                    region.insert(at + j, _make_field_instance_item(field))
                return True
    return False


def _apply_add_facet_field(root: ET.Element, patch: Patch, logger) -> None:
    """Skips fields already present in any Facet region (idempotent).

    ``after`` is required. A section's ``columns`` facet holds flexipage:column
    components, not fields, and a field item placed there fails to deploy
    ("The Record.<field> field isn't allowed in the Facet-... region"), so
    there is no append-to-section mode: ``facet`` only labels the patch."""
    fields = patch.get("fields", [])
    after = patch.get("after")
    if not fields:
        raise UxError(f"add_facet_field patch missing 'fields': {patch}")
    if not after:
        raise UxError(
            "add_facet_field patch needs 'after': name a field already in the target "
            "column and the new fields go after it (a section's columns facet cannot "
            f"hold fields): {patch}"
        )
    for field in fields:
        _check_settings(field, "uiBehavior")
        if not re.fullmatch(r"(?!Record\.)\w+(\.\w+)*", _facet_field_name(field)):
            raise UxError(f"add_facet_field needs the API name of a field, without 'Record.' before it: {field}")
    existing = _facet_field_instances(root)
    new = []
    for field in fields:
        name = _facet_field_name(field)
        if name in existing:
            _check_same("add_facet_field", field, [_facet_field_entry(field, item) for item in existing[name]])
        else:
            new.append(field)
            existing[name] = [_make_field_instance_item(field)]
    if new and not _insert_facet_fields(root, new, after):
        logger.warning(f"add_facet_field: anchor '{after}' not found")


def _reverse_add_facet_field(root, patch, template_root, logger) -> str:
    """Mirrors the forward patch: one instance per field, preferring the region
    holding the ``after`` anchor, and never a field the template already has."""
    keep = set(get_facet_field_items(template_root)) if template_root is not None else set()
    owned = [f for f in map(_facet_field_name, patch.get("fields", [])) if f not in keep]
    targets = {f"Record.{f}" for f in owned}
    after = f"Record.{patch.get('after')}" if patch.get("after") else None
    regions = sorted(
        _facet_regions(root),
        key=lambda r: not any(_field_item(i) == after for i in findall_elem(r, "itemInstances")),
    )
    removed_any = False
    for region in regions:
        for item in findall_elem(region, "itemInstances"):
            field = _field_item(item)
            if field in targets:
                region.remove(item)
                targets.discard(field)
                removed_any = True
    if set(owned) & set(get_facet_field_items(root)):
        return FAILED  # another copy survives; writing back would bake it in
    return _found(removed_any)


def _describe_add_facet_field(patch: Patch) -> str:
    return f"add fields to {patch.get('facet', '')}: {', '.join(map(_facet_field_name, patch.get('fields', [])))}"


def _refresh_add_facet_field(patch: Patch, page: PagePair) -> Optional[Patch]:
    """Keep the patch fields the org has and the regenerated template lacks, each with the org's
    required or read-only setting and visibility rule (other patches may add fields to the same facet)."""
    fields = patch.get("fields", [])
    entries = {_facet_field_name(f): f for f in fields}
    base_fields = set(get_facet_field_items(page.base_root))
    had = _facet_field_instances(page.was) if page.was is not None else {}
    relevant = []
    for name, items in _facet_field_instances(page.org_root).items():
        if name in entries and name not in base_fields:
            entry = entries[name]
            says_so = name not in had or any(_facet_field_entry(entry, item) == entry for item in had[name])
            relevant.append(_facet_field_entry(entry, items[0]) if says_so else entry)
    if relevant == fields:
        return patch
    return {**patch, "fields": relevant} if relevant else None


def _place_add_facet_field(patch: Patch, page: PagePair) -> Optional[Patch]:
    before, _ = _neighbors(patch, page)
    field = _field_item(before) if before is not None else None
    return {**patch, "after": field[len("Record."):]} if field else None


# ---------------------------------------------------------------------------
# add_component
# ---------------------------------------------------------------------------


def _component_item(item: ET.Element, identifier: str) -> bool:
    ci = find_elem(item, "componentInstance")
    return ci is not None and child_text(ci, "identifier") == identifier


def _patch_identifier(patch: Patch) -> str:
    return patch.get("identifier", patch.get("component", ""))


def _apply_add_component(root: ET.Element, patch: Patch, logger) -> None:
    """Add a componentInstance to a named region's itemInstances. Inserts before
    ``before_identifier`` if given, else after ``after_identifier`` if given,
    else after the region's last itemInstances."""
    region_name = patch.get("region")
    component_name = patch.get("component")
    if not region_name or not component_name:
        raise UxError(f"add_component patch missing 'region' or 'component': {patch}")
    not_text = [name for name, value in (patch.get("properties") or {}).items() if not isinstance(value, (str, type(None)))]
    if not_text:
        raise UxError(f"add_component patch needs the value of {', '.join(map(str, not_text))} in quotes: {patch}")
    for region in findall_elem(root, "flexiPageRegions"):
        if child_text(region, "name") != region_name:
            continue
        items = findall_elem(region, "itemInstances")

        new_ci = make_elem("componentInstance")
        for prop_name, prop_val in (patch.get("properties") or {}).items():
            cip = sub_elem(new_ci, "componentInstanceProperties")
            sub_elem(cip, "name", prop_name)
            if prop_val is not None:  # null: the property has a name only
                sub_elem(cip, "value", prop_val)
        sub_elem(new_ci, "componentName", component_name)
        sub_elem(new_ci, "identifier", patch.get("identifier", component_name))
        new_item = make_elem("itemInstances")
        new_item.append(new_ci)

        for key, offset in (("before_identifier", 0), ("after_identifier", 1)):
            anchor = patch.get(key)
            match = next((i for i in items if anchor and _component_item(i, anchor)), None)
            if match is not None:
                region.insert(list(region).index(match) + offset, new_item)
                return
        for key in ("before_identifier", "after_identifier"):
            if patch.get(key):
                logger.warning(f"add_component: {key} '{patch[key]}' of {_patch_identifier(patch)} is not in region "
                               f"'{region_name}', so it comes last there: give the patch a new neighbor")

        # Preserve metadata schema order by keeping all itemInstances contiguous
        # at the front of the region (before mode/name/type).
        children = list(region)
        insert_before = next(
            (i for i, child in enumerate(children) if local_tag(child) != "itemInstances"),
            len(children),
        )
        region.insert(insert_before, new_item)
        return
    logger.warning(f"add_component: region '{region_name}' not found")


def _property(ci: ET.Element, name: str) -> Optional[str]:
    return next((child_text(prop, "value") for prop in findall_elem(ci, "componentInstanceProperties")
                 if child_text(prop, "name") == name), None)


def _more_than_a_patch_holds(ci: ET.Element) -> List[str]:
    """What the org gave the component that an add_component patch has no place for, such as a
    visibility rule: refreshing the patch would lose it."""
    found = []
    for el in ci:
        if local_tag(el) == "visibilityRule":
            found.append("a visibility rule")
        elif local_tag(el) not in ("componentInstanceProperties", "componentName", "identifier"):
            found.append(f"a setting {local_tag(el)}")
        elif any(local_tag(c) not in ("name", "value") or c.attrib for c in el):
            found.append(f"a property '{child_text(el, 'name')}' that has a list or a type")
    return found


def _reverse_add_component(root, patch, template_root, logger) -> str:
    identifier = _patch_identifier(patch)
    if not identifier:
        return REMOVED
    region_name = patch.get("region")
    removed = False
    for region in findall_elem(root, "flexiPageRegions"):
        if region_name and child_text(region, "name") != region_name:
            continue
        item = next((i for i in findall_elem(region, "itemInstances") if _component_item(i, identifier)), None)
        if item is not None:
            extra = _more_than_a_patch_holds(find_elem(item, "componentInstance"))
            if extra:
                logger.error(f"{identifier} has {', '.join(extra)} in the org, which an add_component entry cannot hold")
                region.remove(item)  # it is in its place: the message must not say otherwise
                return FAILED
            region.remove(item)
            removed = True
            break
    # The patch adds one copy. Any more than the template has (the org moved
    # it to another region, or duplicated it) would be written into the
    # template while the patch adds it again.
    def copies(tree):
        if tree is None:
            return 0
        return sum(1 for item in tree.iter(f"{SF_NS_TAG}itemInstances") if _component_item(item, identifier))
    if copies(root) > copies(template_root):
        return FAILED
    # Not found by identifier: an extra component of the patch's type means the
    # org renamed it rather than removed it. A tab or a field section is
    # recognized by the facet it shows: the page has others, of the org's own or
    # of patches not reversed yet.
    if not removed:
        shows = {k: v for k, v in (patch.get("properties") or {}).items() if k in ("body", "columns") and v}

        def of_type(tree):
            if tree is None:
                return 0
            return sum(
                1 for ci in tree.iter(f"{SF_NS_TAG}componentInstance")
                if child_text(ci, "componentName") == patch.get("component")
                and all(_property(ci, k) == v for k, v in shows.items())
            )
        if of_type(root) > of_type(template_root):
            return FAILED
    return _found(removed)


def _refresh_add_component(patch: Patch, page: PagePair) -> Optional[Patch]:
    """Drop the patch if the component is gone; otherwise carry the org's
    plain name/value properties."""
    identifier = _patch_identifier(patch)
    ci = next(
        (ci for ci in page.org_root.iter(f"{SF_NS_TAG}componentInstance")
         if child_text(ci, "identifier") == identifier),
        None,
    )
    if ci is None:
        return None
    org_props = {}
    for prop in findall_elem(ci, "componentInstanceProperties"):
        org_props[child_text(prop, "name")] = None if find_elem(prop, "value") is None else child_text(prop, "value") or ""
    old_props = {k: None if v is None else str(v) for k, v in (patch.get("properties") or {}).items()}
    if org_props == old_props:
        return patch
    return {**patch, "properties": org_props}


def _place_add_component(patch: Patch, page: PagePair) -> Patch:
    bare = {k: v for k, v in patch.items() if k not in ("before_identifier", "after_identifier")}
    for key, item in zip(("after_identifier", "before_identifier"), _neighbors(patch, page)):
        if item is not None and find_elem(item, "componentInstance") is not None:
            return {**bare, key: _identifiers(item)[0]}
    return bare  # last in its region


# ---------------------------------------------------------------------------
# add_component_property
# ---------------------------------------------------------------------------


def _component(root: Optional[ET.Element], patch: Patch) -> Optional[ET.Element]:
    """The page's component an add_component_property patch names; None if absent."""
    return next((ci for ci in (root.iter(f"{SF_NS_TAG}componentInstance") if root is not None else ())
                 if child_text(ci, "identifier") == patch.get("component_identifier")), None)


def _component_property(ci: Optional[ET.Element], patch: Patch) -> Optional[ET.Element]:
    return next((prop for prop in (findall_elem(ci, "componentInstanceProperties") if ci is not None else ())
                 if child_text(prop, "name") == patch.get("property")), None)


def property_of(root: ET.Element, patch: Patch, identifier: Optional[str]) -> Optional[ET.Element]:
    """The property that an ``add_component_property`` patch adds, as ``root`` gives it to the component."""
    if patch.get("type") != "add_component_property":
        return None
    named = {**patch, "component_identifier": identifier}
    return _component_property(_component(root, named), named)


def _apply_add_component_property(root: ET.Element, patch: Patch, logger) -> None:
    """Give a component a list property it does not have, in name order: an org returns them so, and an
    unchanged one then shows no drift. The patch owns the whole property: one the component already has
    is left alone, with a warning unless it is the same."""
    if not all(patch.get(key) for key in ("component_identifier", "property", "values")):
        raise UxError(f"add_component_property patch missing 'component_identifier', 'property' or 'values': {patch}")
    if not isinstance(patch["values"], list):  # a dash left out: each letter would become a value
        raise UxError(f"add_component_property patch needs a list of 'values': {patch}")
    ci = _component(root, patch)
    if ci is None:
        logger.warning(f"add_component_property: component '{patch['component_identifier']}' not found")
        return
    existing = _component_property(ci, patch)
    if existing is not None:
        vlist = find_elem(existing, "valueList")
        if vlist is None or list_values(vlist) != patch["values"]:
            logger.warning(f"add_component_property: '{patch['component_identifier']}' already has '{patch['property']}'")
        return
    prop = make_elem("componentInstanceProperties")
    sub_elem(prop, "name", patch["property"])
    vlist = sub_elem(prop, "valueList")
    for value in patch["values"]:
        vlist.append(make_value_item(value))
    names = [child_text(p, "name") or "" for p in findall_elem(ci, "componentInstanceProperties")]
    ci.insert(next((i for i, name in enumerate(names) if name > patch["property"]), len(names)), prop)


def _reverse_add_component_property(root, patch, template_root, logger) -> str:
    """Take the property off, whatever its values: _refresh_add_component_property keeps the org's. One
    the template has itself stays: the patch did not add it. It FAILS where the org's property cannot go
    back into the patch, or its component was renamed; a deleted component is ABSENT."""
    ci, own = _component(root, patch), _component(template_root, patch)
    if ci is None:
        if own is None:
            return ABSENT
        name = child_text(own, "componentName")
        left, had = (sum(child_text(c, "componentName") == name for c in tree.iter(f"{SF_NS_TAG}componentInstance"))
                     for tree in (root, template_root))
        return ABSENT if left < had else FAILED
    if _component_property(own, patch) is not None:
        return ABSENT
    prop = _component_property(ci, patch)
    if prop is None:
        return ABSENT
    vlist = find_elem(prop, "valueList")
    if vlist is None or any(len(item) != 1 for item in value_items(vlist)):
        logger.error(f"the org gave '{patch['property']}' a single value, or one of its values a visibility rule, which "
                     "the entry cannot hold")
        return FAILED
    ci.remove(prop)
    return REMOVED


def _refresh_add_component_property(patch: Patch, page: PagePair) -> Optional[Patch]:
    """Carry the org's values; drop the patch when the org has no such property, or an empty one. A
    property the template has itself is the template's to change, so the patch stays as it is."""
    if _component_property(_component(page.base_root, patch), patch) is not None:
        return patch
    prop = _component_property(_component(page.org_root, patch), patch)
    vlist = find_elem(prop, "valueList") if prop is not None else None
    values = list_values(vlist) if vlist is not None else []
    if not values:
        return None
    return patch if values == patch["values"] else {**patch, "values": values}


# ---------------------------------------------------------------------------
# insert_after_xml (raw text insertion)
# ---------------------------------------------------------------------------


def _apply_insert_after_xml(root: ET.Element, patch: Patch, logger) -> None:
    """
    Text-based XML insertion as a fallback for structures not handled by
    the semantic patch operations. Operates on the serialized string of the
    root element and re-parses back into the root. Expensive — use sparingly.
    """
    anchor = patch.get("anchor")
    xml_fragment = patch.get("xml", "")
    if not anchor or not xml_fragment:
        raise UxError("insert_after_xml patch missing 'anchor' or 'xml'")
    nameless = [_item_kind(item) for el in _patch_fragment(patch) for item in el.iter(f"{SF_NS_TAG}itemInstances")
                if not _identifiers(item)]
    if nameless:  # the write-back could not tell it from the org's own, and would put it into the template
        raise UxError(f"insert_after_xml: {', '.join(kind[1] or 'an item' if kind else 'an empty item' for kind in nameless)} "
                      f"needs an <identifier>, in the entry after {anchor!r}")

    text = indented_text(root)
    if anchor not in text:
        fragment = list(parse_fragment(xml_fragment))
        if any(local_tag(el) != "flexiPageRegions" for el in fragment):
            logger.warning(f"insert_after_xml anchor not found: {anchor!r}")
            return
        # A page finds a region by its name, wherever it is in the file. The
        # template can lose the region an anchor names when an org without this
        # patch's feature is written back.
        logger.warning(f"insert_after_xml: regions added after the last one, give the patch a new anchor; it has {anchor!r}")
        regions = findall_elem(root, "flexiPageRegions")
        at = list(root).index(regions[-1]) + 1 if regions else 0
        root[at:at] = fragment
        return
    idx = text.index(anchor) + len(anchor)
    new_root = ET.fromstring(text[:idx] + "\n" + xml_fragment + text[idx:])
    # Replace root children with new_root children (in-place modification)
    for child in list(root):
        root.remove(child)
    for child in list(new_root):
        root.append(child)


def _identifiers(item: ET.Element) -> List[str]:
    """Identifiers of an itemInstances' componentInstance and fieldInstance."""
    found = []
    for kind in ("componentInstance", "fieldInstance"):
        el = find_elem(item, kind)
        ident = child_text(el, "identifier") if el is not None else None
        if ident:
            found.append(ident)
    return found


def _page_identifiers(root: Optional[ET.Element]) -> Set[str]:
    if root is None:
        return set()
    return {i for item in root.iter(f"{SF_NS_TAG}itemInstances") for i in _identifiers(item)}


def _item_kind(item: ET.Element) -> Optional[tuple]:
    """What an itemInstances holds, independent of its identifier."""
    for kind, key in (("componentInstance", "componentName"), ("fieldInstance", "fieldItem")):
        el = find_elem(item, kind)
        if el is not None:
            # A page has many related lists: which one it is, is part of the kind.
            return (kind, child_text(el, key), _property(el, "relatedListApiName"))
    return None


def _item_kinds(root: Optional[ET.Element]) -> Counter:
    if root is None:
        return Counter()
    return Counter(_item_kind(item) for item in root.iter(f"{SF_NS_TAG}itemInstances"))


def _new_of_kinds(root: ET.Element, template_root: Optional[ET.Element], kinds: Set[tuple]) -> Set[str]:
    """The items of one of ``kinds`` that the page has and the template lacks: maybe the one looked for, renamed."""
    return {name for name, kind in page_items(root) - page_items(template_root) if kind in kinds}


#: What a fragment holds that has a name or a value of its own to look it up by.
_NAMED = {"flexiPageRegions", "itemInstances", "valueListItems"}


def _patch_fragment(patch: Patch) -> List[ET.Element]:
    try:
        return list(parse_fragment(patch.get("xml") or ""))
    except ET.ParseError:
        return []


def _item_names(items: Iterable[ET.Element]) -> Set[str]:
    """Identifiers of page items, and the field (``Record.X``) of those that are fields."""
    items = list(items)
    return {i for item in items for i in _identifiers(item)} | {_field_item(item) for item in items} - {None, ""}


def page_items(root: Optional[ET.Element]) -> Set[Tuple[str, tuple]]:
    """Every item under ``root`` as ``(name, kind)``, for each of its ``_item_names``. An org gives a new
    component the identifier of one it deleted, so the identifier alone does not tell which one it is."""
    if root is None:
        return set()
    return {(name, _item_kind(item)) for item in root.iter(f"{SF_NS_TAG}itemInstances") for name in _item_names([item])}


def patch_items(patch: Patch) -> Set[Tuple[str, tuple]]:
    """``page_items`` of what a patch adds."""
    if patch.get("type") == "add_component":
        kind = ("componentInstance", patch.get("component"), (patch.get("properties") or {}).get("relatedListApiName"))
        return {(_patch_identifier(patch), kind)}
    if patch.get("type") == "add_facet_field":
        fields = [f"Record.{_facet_field_name(field)}" for field in patch.get("fields", [])]
        return {(field, ("fieldInstance", field, None)) for field in fields}
    if patch.get("type") == "insert_after_xml":
        return {found for el in _patch_fragment(patch) for found in page_items(el)}
    return set()


def listed(root: ET.Element) -> List[Tuple[str, Optional[str], ET.Element]]:
    """Each button and column in a list of a component under ``root``: its name, the list's property and the component."""
    return [(value, child_text(prop, "name"), ci) for ci in root.iter(f"{SF_NS_TAG}componentInstance")
            for prop in findall_elem(ci, "componentInstanceProperties")
            for vlist in findall_elem(prop, "valueList") for value in list_values(vlist)]


def patch_values(patch: Patch) -> Set[str]:
    """The buttons and columns a patch adds: to a list of the page, or in the lists of its own components."""
    if patch.get("type") == "insert_action":
        return {_action_name(action) for action in patch.get("actions", [])} - {"", None}
    if patch.get("type") in ("add_display_field", "add_sales_txn_line_editor_field"):
        return set(_patch_field_values(patch))
    if patch.get("type") == "add_component_property":
        return set(patch["values"])
    return {value for el in _patch_fragment(patch) for value, *_ in listed(el)}


def _names_on(root: ET.Element) -> Set[str]:
    """The items and the regions of a page, by name."""
    return {name for name, _ in page_items(root)} | regions_of(root).held


def _lists_on(root: ET.Element) -> Dict[Tuple[Optional[str], Optional[str]], Set[str]]:
    """The buttons and columns of each list on the page, by its component and property."""
    lists: Dict[Tuple[Optional[str], Optional[str]], Set[str]] = {}
    for value, prop, ci in listed(root):
        lists.setdefault((child_text(ci, "identifier"), prop), set()).add(value)
    return lists


def _put_into_lists(patch: Optional[Patch]) -> Set[str]:
    """The buttons and columns that a patch adds to a list of the page, not those of its own components."""
    if patch is None or patch.get("type") == "add_component_property":
        return set()
    if patch.get("type") == "insert_after_xml":
        return {item_value(el) for el in _patch_fragment(patch) if local_tag(el) == "valueListItems"} - {"", None}
    return patch_values(patch)


def arrived(patch: Patch, was: ET.Element, org_root: ET.Element) -> bool:
    """The org's page has something of what the patch adds that the page before the edit (``was``) did not have.
    Always so for a rule, a property or a removed button, which add nothing by name: their reversal looks."""
    names = {name for name, _ in patch_items(patch)} | _patch_regions(patch)
    return not (names or _put_into_lists(patch)) or bool(names & (_names_on(org_root) - _names_on(was))) or bool(
        new_in_lists(patch, was, org_root))


def new_in_lists(patch: Patch, was: ET.Element, org_root: ET.Element) -> List[str]:
    """The buttons and columns of the patch in a list of the org's page that did not have them before (``was``), in words."""
    had, values = _lists_on(was), _put_into_lists(patch)
    return [f"{value} is new in {prop} of {component}" for (component, prop), now in _lists_on(org_root).items()
            for value in sorted(values & (now - had.get((component, prop), set())))]


def taken(patch: Patch, was: ET.Element, org_root: ET.Element) -> Set[str]:
    """What the patch adds and the org has as something else: a new component of another kind, or another related
    list, that got the identifier because the page did not have it."""
    items = patch_items(patch)
    return {name for name, kind in page_items(org_root) - page_items(was) - items if name in {name for name, _ in items}}


def renamed(patch: Patch, was: ET.Element, org_root: ET.Element) -> Set[str]:
    """The org's new items of a kind that the patch adds: one can be the patch's, under another name."""
    return _new_of_kinds(org_root, was, {kind for _, kind in patch_items(patch) if kind})


def dropped(patch: Patch, new: Optional[Patch], was: ET.Element, org_root: ET.Element) -> List[str]:
    """What the patch adds and ``new``, made from it for the org's page, does not: by name, or in words for a rule
    or a property. Without what was on the page before the edit (``was``): the org can have removed that."""
    gone = {name for name, _ in patch_items(patch) - page_items(was) - (patch_items(new) if new else set())}
    values = _put_into_lists(patch)
    now, had = _lists_on(org_root), _lists_on(was)
    if patch["type"] == "add_sales_txn_line_editor_field":
        its_lists = {_line_editor_target(patch)}
    else:  # the first list that has the button it goes after, or those that got a button of its own
        prop = {"insert_action": "actionNames", "add_display_field": "displayFields"}.get(patch["type"])
        now = {where: there for where, there in now.items() if prop in (None, where[1])}
        beside = {patch.get("after"), *re.findall("<value>([^<]*)</value>", patch.get("anchor") or "")}
        its_lists = {where for where, there in now.items() if values & (there - had.get(where, set()))}
        its_lists.update([where for where, there in now.items() if there & beside][:1])
    gone |= values - _put_into_lists(new) - {v for where in its_lists for v in now.get(where, set()) | had.get(where, set())}
    if patch["type"] == "add_component_property" and new is None and _component_property(_component(was, patch), patch) is None:
        gone.add(f"the property {patch['property']}")
    words, kept = ({f"its {local_tag(el)}" for el in _patch_fragment(p or {}) if local_tag(el) not in _NAMED} for p in (patch, new))
    return sorted(gone | (words - kept))


def rebuilt_elsewhere(patch: Patch, was: ET.Element, org_root: ET.Element, others: Iterable[Patch]) -> List[str]:
    """The components to which the org gave the list of an ``add_component_property`` patch, when the one the
    patch names has none: someone can have built the list again on a component of another identifier. A list
    that another ``add_component_property`` patch of the ``others`` adds is that patch's."""
    if patch.get("type") != "add_component_property" or _component_property(_component(org_root, patch), patch) is not None:
        return []
    owned = {other["component_identifier"] for other in others
             if other.get("type") == "add_component_property" and other["property"] == patch["property"]}

    def having(root: ET.Element) -> Set[Optional[str]]:
        lists = ((ci, find_elem(prop, "valueList")) for ci in root.iter(f"{SF_NS_TAG}componentInstance")
                 for prop in [_component_property(ci, patch)] if prop is not None)
        return {child_text(ci, "identifier") for ci, vlist in lists
                if vlist is not None and sorted(list_values(vlist)) == sorted(patch["values"])}
    return sorted(having(org_root) - having(was) - owned - {patch["component_identifier"], None})


def own_values(patch: Patch) -> Set[str]:
    """Those of ``patch_values`` that are its feature's own: each one it puts into a list by name, and custom
    fields. A standard column of a list it adds as a whole ("Status") is nobody's."""
    by_name = patch.get("type") in ("insert_action", "add_display_field", "add_sales_txn_line_editor_field")
    return {value for value in patch_values(patch) if by_name or "__" in value}


def _beside(patch: Patch, page: PagePair) -> Tuple[Optional[ET.Element], Optional[ET.Element]]:
    """The items right before the first and right after the last of ``patch`` in the org page."""
    names = {name for name, _ in patch_items(patch)}
    for region in findall_elem(page.org_root, "flexiPageRegions"):
        items = findall_elem(region, "itemInstances")
        at = [n for n, item in enumerate(items) if _item_names([item]) & names]
        if at:
            return (items[at[0] - 1] if at[0] else None), (items[at[-1] + 1] if at[-1] + 1 < len(items) else None)
    return None, None


def _neighbors(patch: Patch, page: PagePair) -> Tuple[Optional[ET.Element], Optional[ET.Element]]:
    """The items of ``_beside``, each only when a patch can name it (``page.neighbors``)."""
    return tuple(item if item is not None and _item_names([item]) & page.neighbors else None for item in _beside(patch, page))


def foreign_neighbor(patch: Patch, page: PagePair) -> Optional[ET.Element]:
    """The item right before those of ``patch`` in the org page, when it is one that a build can lack."""
    before = _beside(patch, page)[0]
    return before if before is not None and _neighbors(patch, page)[0] is None else None


def _patch_regions(patch: Patch) -> Set[str]:
    """Names of the regions a patch adds."""
    if patch.get("type") != "insert_after_xml":
        return set()
    return {child_text(el, "name") for el in _patch_fragment(patch) if local_tag(el) == "flexiPageRegions"} - {None, ""}


def put_into_patch(root: ET.Element, patch: Patch, others: Iterable[Patch], template_root: ET.Element) -> Set[str]:
    """What the org put into a region ``patch`` adds that cannot be written back:
    items from the template or from another patch, which would become part
    of this patch's feature, and regions the patch did not show (those of a tab set or a field
    section, or of a tab put back under a new identifier) and the template shows no more, which would
    stay in the template with nothing that shows them."""
    regions = _patch_regions(patch)
    if not regions:
        return set()
    elsewhere = page_items(template_root).union(*map(patch_items, others))
    own = [r for r in findall_elem(root, "flexiPageRegions") if child_text(r, "name") in regions]
    template_names = {child_text(r, "name") for r in findall_elem(template_root, "flexiPageRegions")}
    templates = [r for r in findall_elem(root, "flexiPageRegions") if child_text(r, "name") in template_names - regions]
    inside = {found for region in own for found in page_items(region)}

    def shown(elements):
        return {value.text for el in elements for value in el.iter(f"{SF_NS_TAG}value")}
    facets = {child_text(r, "name") for r in _facet_regions(root)}
    return {name for name, _ in (inside & elsewhere) - patch_items(patch)} | (
        (shown(own) & facets) - shown(_patch_fragment(patch)) - shown(templates) - regions)


class Regions(NamedTuple):
    """The regions of a page, or of one feature's patches: those it has, and by region the items that show it."""
    held: Set[str]
    shown_by: Dict[str, Set[str]]


def regions_of(root: Optional[ET.Element] = None, patches: Iterable[Patch] = ()) -> Regions:
    """The regions of the page ``root``, or without one those that ``patches`` add."""
    patches = list(patches)
    trees = [root] if root is not None else [el for patch in patches for el in _patch_fragment(patch)]
    shown_by: Dict[str, Set[str]] = {}
    for item in (item for tree in trees for item in tree.iter(f"{SF_NS_TAG}itemInstances")):
        for value in item.iter(f"{SF_NS_TAG}value"):
            shown_by.setdefault(value.text, set()).update(_identifiers(item))
    for patch in patches:
        for value in (patch.get("properties") or {}).values():
            shown_by.setdefault(value, set()).add(_patch_identifier(patch))
    return Regions({child_text(r, "name") for tree in trees for r in tree.iter(f"{SF_NS_TAG}flexiPageRegions")}, shown_by)


def _region_count(root: Optional[ET.Element], region: ET.Element) -> int:
    """Regions of the same type as ``region`` with no items."""
    if root is None:
        return 0
    kind = child_text(region, "type")
    return sum(
        1 for r in root.iter(f"{SF_NS_TAG}flexiPageRegions")
        if child_text(r, "type") == kind and not findall_elem(r, "itemInstances")
    )


def _reverse_insert_after_xml(root, patch, template_root, logger) -> str:
    """
    Remove elements that were added by an insert_after_xml patch.

    Parses the XML fragment from the patch, extracts identifiable elements
    (region names, component identifiers, field identifiers, action values),
    and removes matching elements from the tree.
    """
    xml_fragment = patch.get("xml", "")
    if not xml_fragment:
        return REMOVED
    try:
        wrapper = parse_fragment(xml_fragment)
    except ET.ParseError:
        logger.warning("insert_after_xml reverse: could not parse XML fragment")
        return FAILED

    removed_any = False
    # Fragment regions and items not found by name or identifier: the org may
    # have renamed them, so they are checked by stable metadata below.
    unmatched_regions: List[ET.Element] = []
    unmatched_items: List[ET.Element] = []

    # Case 1: Fragment contains flexiPageRegions — remove by <name>
    fragment_regions = findall_elem(wrapper, "flexiPageRegions")
    org_names = {child_text(r, "name") for r in findall_elem(root, "flexiPageRegions")}
    names = {child_text(r, "name") for r in fragment_regions} - {None, ""}
    for region in list(findall_elem(root, "flexiPageRegions")):
        if child_text(region, "name") in names:
            root.remove(region)
            removed_any = True
    for region in fragment_regions:
        if child_text(region, "name") not in org_names:
            unmatched_regions.append(region)
            unmatched_items += findall_elem(region, "itemInstances")
    # A renamed region still holds the fragment's components or fields.
    nested = {i for r in fragment_regions for item in findall_elem(r, "itemInstances") for i in _identifiers(item)}
    if nested & (_page_identifiers(root) - _page_identifiers(template_root)):
        return FAILED

    # Case 2: Fragment contains itemInstances — remove by component or field identifier
    fragment_items = findall_elem(wrapper, "itemInstances")
    identifiers = {i for item in fragment_items for i in _identifiers(item)}
    if identifiers:
        found = set()
        for region in findall_elem(root, "flexiPageRegions"):
            for item in list(findall_elem(region, "itemInstances")):
                hits = set(_identifiers(item)) & identifiers
                if hits:
                    region.remove(item)
                    removed_any = True
                    found |= hits
        unmatched_items += [i for i in fragment_items if not set(_identifiers(i)) & found]

    # Renamed regions or identifiers: more of the same components, fields or
    # region types than the template has means the content is still there.
    if unmatched_items:
        org_counts, t_counts = _item_kinds(root), _item_kinds(template_root)
        kinds = {k for k in map(_item_kind, unmatched_items) if k}
        new = _new_of_kinds(root, template_root, kinds)
        if new or any(org_counts[k] > t_counts[k] for k in kinds):
            logger.error("the org has a new item of the same kind as one that the entry adds, which can be that one, renamed"
                         + (f": {', '.join(sorted(new))}" if new else ""))
            return FAILED
    for region in unmatched_regions:
        if not findall_elem(region, "itemInstances") and _region_count(root, region) > _region_count(template_root, region):
            return FAILED

    # Case 3: Fragment holds only valueListItems — remove by value (values nested
    # in regions or items were handled above).
    if not fragment_regions and not fragment_items:
        values = set(map(item_value, findall_elem(wrapper, "valueListItems"))) - {None, ""}
        if values:
            for ci_props in root.iter(f"{SF_NS_TAG}componentInstanceProperties"):
                vlist = find_elem(ci_props, "valueList")
                if vlist is not None and remove_values(vlist, values):
                    removed_any = True

    # Case 4: any other element (e.g. a <visibilityRule> inserted after a
    # component's <identifier>) — remove a structurally identical sibling of
    # the anchor element. Anything short of that FAILS when the template had
    # the anchor: the org may have renamed the anchor or edited the element,
    # and writing the page back would keep the feature content in the base.
    others = [el for el in wrapper if local_tag(el) not in _NAMED]
    if others:
        anchor = patch.get("anchor", "")
        parents = _anchor_parents(root, anchor)
        t_parents = _anchor_parents(template_root, anchor) if template_root is not None else None
        tags = {el.tag for el in others}

        def tagged(ps):
            return sum(1 for p in ps or [] for c in p if c.tag in tags)

        if _remove_siblings(parents or [], others):
            removed_any = True
        elif _survives(root, template_root, others):
            logger.error(f"the {_tags(others)} of the entry is on another component in the org, or its anchor does not name one")
            return FAILED
        elif not parents and t_parents and not _component_gone(root, template_root, t_parents):
            logger.error("what the entry goes after has another name in the org")
            return FAILED  # the element cannot be checked
        elif tagged(parents) > tagged(t_parents):
            logger.error(f"the org changed the {_tags(others)} of the entry")
            return FAILED

    # Not found usually means the org no longer has the inserted content.
    return _found(removed_any)


def _tags(elements: List[ET.Element]) -> str:
    return ", ".join(sorted({local_tag(el) for el in elements}))


_SIMPLE_ELEMENT_RE = re.compile(r"^\s*<(\w+)>([^<]*)</\1>\s*$")


def _anchor_parents(root: ET.Element, anchor: str) -> Optional[List[ET.Element]]:
    """The parents of every element matching ``anchor``, or None if it cannot
    be located: only an anchor that is one complete simple element
    (``<tag>text</tag>``) is looked up, so nothing is matched on a guess."""
    match = _SIMPLE_ELEMENT_RE.match(anchor or "")
    if not match:
        return None
    anchor_tag, anchor_text = match.group(1), match.group(2).strip()
    return [
        parent for parent in root.iter()
        if any(local_tag(c) == anchor_tag and (c.text or "").strip() == anchor_text for c in parent)
    ]


def _component_gone(root: ET.Element, template_root: ET.Element, parents: List[ET.Element]) -> bool:
    """True when the org removed the components ``parents``, not only renamed them: the page has fewer of
    their kind than the template, and no new one, which could be the renamed one of two. What a patch put into
    them went with them."""
    items = [i for i in template_root.iter(f"{SF_NS_TAG}itemInstances") if any(c in parents for c in i)]
    org_counts, t_counts = _item_kinds(root), _item_kinds(template_root)
    kinds = {_item_kind(i) for i in items}
    return (len(items) == len(parents) and None not in kinds and all(org_counts[k] < t_counts[k] for k in kinds)
            and not _new_of_kinds(root, template_root, kinds))


def _remove_siblings(parents: List[ET.Element], fragment_elements: List[ET.Element]) -> bool:
    """Remove, from each of ``parents``, one child identical to each fragment element."""
    wanted = [normalize_xml(el) for el in fragment_elements]
    removed_any = False
    for parent in parents:
        children = list(parent)
        for target in wanted:
            for child in children:
                if child in parent and normalize_xml(child) == target:
                    parent.remove(child)
                    removed_any = True
                    break
    return removed_any


def _survives(root: ET.Element, template_root: Optional[ET.Element], elements: List[ET.Element]) -> bool:
    """True when the org has more copies of any of ``elements`` than the template."""
    def count(tree: Optional[ET.Element], target: ET.Element) -> int:
        if tree is None:
            return 0
        tag, wanted = target.tag, normalize_xml(target)
        return sum(1 for el in tree.iter(tag) if normalize_xml(el) == wanted)

    return any(count(root, el) > count(template_root, el) for el in elements)


def _describe_insert_after_xml(patch: Patch) -> str:
    anchor = patch.get("anchor", "")
    # Extract a recognizable identifier from the anchor
    for tag in ("identifier", "name", "value"):
        m = re.search(rf"<{tag}>(.*?)</{tag}>", anchor)
        if m:
            return f"insert XML after <{tag}>{m.group(1)}</{tag}>"
    return "insert XML block"


def _same_xml_fragment(a: str, b: str) -> bool:
    """True when two XML fragments differ only in whitespace/indentation."""
    try:
        return normalize_xml(parse_fragment(a)) == normalize_xml(parse_fragment(b))
    except ET.ParseError:
        return a.strip() == b.strip()


def _with_xml(patch: Patch, xml: str) -> Patch:
    return patch if _same_xml_fragment(xml, patch.get("xml", "")) else {**patch, "xml": xml}


def _refresh_inserted_regions(patch: Patch, names: List[str], page: PagePair) -> Optional[Patch]:
    """The patch with its regions as the org has them, looked up by name as the
    reversal does, so it does not matter what the org has around them."""
    org_text = indented_text(page.org_root)
    org = {child_text(r, "name"): r for r in findall_elem(page.org_root, "flexiPageRegions")}
    kept = [name for name in names if name in org]
    if not kept:
        return None
    new = _with_xml(patch, "".join(fragment_text(org[name], 1) for name in kept))
    if patch.get("anchor", "") not in org_text:
        # The org removed what the regions came after: put them after the
        # nearest region before them that the template has.
        indented_text(page.base_root)
        base = {child_text(r, "name"): r for r in findall_elem(page.base_root, "flexiPageRegions")}
        before = list(org)[:list(org).index(kept[0])]
        previous = next((name for name in reversed(before) if name in base), None)
        if previous is not None:
            block = fragment_text(base[previous], 1)
            new = {**new, "anchor": block[block.rindex(f"<name>{escape(previous)}</name>"):].rstrip("\n")}
    return new


def _refresh_inserted_items(patch: Patch, fragment: List[ET.Element], page: PagePair) -> Optional[Patch]:
    """The patch with its items as the org has them, looked up by identifier as the reversal does,
    wherever they are. ``_place_insert_after_xml`` finds the anchor when the old one no longer fits."""
    identifiers = {i for item in fragment for i in _identifiers(item)}
    indented_text(page.org_root)
    found = [item for region in findall_elem(page.org_root, "flexiPageRegions")
             for item in findall_elem(region, "itemInstances") if identifiers & set(_identifiers(item))]
    return _with_xml(patch, "".join(fragment_text(item, 2) for item in found)) if found else None


def _still_there(patch: Patch, fragment: List[ET.Element], root: ET.Element) -> bool:
    """The org still has the other elements a patch adds, such as a component's visibility rule. Reversal
    has made sure that they are as the patch has them, or gone."""
    wanted = [normalize_xml(el) for el in fragment]
    parents = _anchor_parents(root, patch.get("anchor", ""))
    if parents is None or any(local_tag(el) == "valueListItems" for el in fragment):
        parents = list(root.iter())
    return any(normalize_xml(child) in wanted for parent in parents for child in parent)


def _refresh_insert_after_xml(patch: Patch, page: PagePair) -> Optional[Patch]:
    fragment = _patch_fragment(patch)
    tags = {local_tag(el) for el in fragment}
    names = [child_text(el, "name") for el in fragment]
    if tags == {"flexiPageRegions"} and all(names):
        return _refresh_inserted_regions(patch, names, page)
    if tags == {"itemInstances"}:
        return _refresh_inserted_items(patch, fragment, page)
    return patch if _still_there(patch, fragment, page.org_root) else None


def _place_insert_after_xml(patch: Patch, page: PagePair) -> Optional[Patch]:
    if {local_tag(el) for el in _patch_fragment(patch)} != {"itemInstances"}:
        return None
    before, _ = _neighbors(patch, page)
    names = _identifiers(before) if before is not None else []
    if not names:
        return None
    indented_text(page.org_root)
    text = fragment_text(before, 2)
    anchor = text[text.rindex(f"<identifier>{escape(names[0])}</identifier>"):].rstrip("\n")
    if names[0] in _page_identifiers(page.base_root) and anchor not in indented_text(page.base_root):
        return None  # it holds a rule that another patch gives the item, which a build can lack
    return {**patch, "anchor": anchor}


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------


FLEXIPAGE_OPS: Dict[str, PatchOp] = {
    "remove_action": PatchOp(
        _apply_remove_action, _reverse_remove_action,
        lambda p: f"remove action: {p.get('action', '?')}", _refresh_remove_action,
    ),
    "insert_action": PatchOp(
        _apply_insert_action, _reverse_insert_action,
        _describe_insert_action, refresh_insert_action,
    ),
    "add_display_field": PatchOp(
        _apply_add_display_field, _reverse_add_display_field,
        lambda p: f"add display field: {p.get('field', '?')}", _refresh_add_display_field,
    ),
    "add_sales_txn_line_editor_field": PatchOp(
        _apply_add_sales_txn_line_editor_field, _reverse_add_sales_txn_line_editor_field,
        _describe_add_sales_txn_line_editor_field, _refresh_add_sales_txn_line_editor_field,
    ),
    "add_facet_field": PatchOp(
        _apply_add_facet_field, _reverse_add_facet_field,
        _describe_add_facet_field, _refresh_add_facet_field, _place_add_facet_field,
    ),
    "add_component": PatchOp(
        _apply_add_component, _reverse_add_component,
        lambda p: f"add component: {p.get('component', '?')}", _refresh_add_component,
        _place_add_component,
    ),
    "add_component_property": PatchOp(
        _apply_add_component_property, _reverse_add_component_property,
        lambda p: f"add property {p.get('property', '?')} to {p.get('component_identifier', '?')}",
        _refresh_add_component_property,
    ),
    "insert_after_xml": PatchOp(
        _apply_insert_after_xml, _reverse_insert_after_xml,
        _describe_insert_after_xml, _refresh_insert_after_xml, _place_insert_after_xml,
    ),
}


def apply_patch(root: ET.Element, patch: Patch, logger) -> None:
    if not isinstance(patch, dict) or not isinstance(patch.get("type"), str):
        raise UxError(f"an entry has a type and the keys that this type needs: {patch}")
    op = FLEXIPAGE_OPS.get(patch.get("type"))
    if op is None:
        raise UxError(f"Unknown patch type '{patch.get('type')}': {patch}")
    for key in ("actions", "fields"):
        if not isinstance(patch.get(key, []), list):
            raise UxError(f"'{key}' is a list, with a dash before each entry: {patch}")
    if not isinstance(patch.get("properties") or {}, dict):
        raise UxError(f"'properties' holds a name and a value on each line, without dashes: {patch}")
    for key in ("action", "field", "after", "anchor", "xml", "region", "component", "identifier", "before_identifier",
                "after_identifier", "component_identifier", "property"):
        if not isinstance(patch.get(key, ""), (str, type(None))):
            raise UxError(f"'{key}' needs one value, in quotes: {patch}")
    lists = {key: patch[key] for key in ("values", "fields") if isinstance(patch.get(key), list)}
    if patch["type"] == "add_facet_field":
        lists = {}  # its fields can have settings: _check_settings
    if not all(isinstance(value, str) for values in lists.values() for value in values):
        raise UxError(f"each of 'values' or 'fields' needs its value in quotes: {patch}")
    names = [patch[key] for key in ("action", "field") if key in patch] + lists.get("fields", [])
    if any(isinstance(name, str) and not name.strip() for name in names):
        raise UxError(f"an empty name: {patch}")
    try:
        op.apply(root, patch, logger)
    except ET.ParseError as error:
        raise UxError(f"the xml of the entry is not well formed ({error}): {patch}") from error


def reverse_patch(root: ET.Element, patch: Patch, template_root: Optional[ET.Element], logger) -> str:
    op = FLEXIPAGE_OPS.get(patch.get("type"))
    if op is None:
        logger.warning(f"Unknown patch type for reverse: '{patch.get('type')}'")
        return FAILED
    return op.reverse(root, patch, template_root, logger)


def describe_patch(patch: Patch) -> str:
    """Short human-readable description of a patch for manifests."""
    op = FLEXIPAGE_OPS.get(patch.get("type"))
    return op.describe(patch) if op else patch.get("type", "")


def refresh_patch(patch: Patch, page: PagePair) -> Optional[Patch]:
    """The patch re-derived from the org page; None when the org no longer has it."""
    op = FLEXIPAGE_OPS.get(patch.get("type"))
    return op.refresh(patch, page) if op else patch


def placed_patch(patch: Patch, page: PagePair) -> Optional[Patch]:
    """``patch`` with a new neighbor or anchor, for the place its items have in the org page; None without one."""
    op = FLEXIPAGE_OPS.get(patch.get("type"))
    return op.place(patch, page) if op else None
