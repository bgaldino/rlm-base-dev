"""
UX template writeback — reverse-applies active feature patches against
org-retrieved flexipages and writes the result as updated base templates.

The assembler invariant is: base + patches = deployed state.
Write-back computes:         new_base = org_state - patches.

This prevents double-application of non-idempotent patches (insert_after_xml)
on the next assembly run. The per-type reverse and refresh logic lives in
``_patch_ops``.

Nothing is written until every page is proved: the new template with the
refreshed patches must give back the org's page (``_compare``), and no item may
have changed owner, from the template or one feature to another. Otherwise the
write-back stops, names the page, the patch and the item, and changes no file.

Requires ``ux_tool.py retrieve`` to have populated ``unpackaged/post_ux/`` with
the org's current flexipage state. Dry run by default: nothing under
``templates/`` changes unless ``apply=True`` (``ux_tool.py writeback --apply``).
"""
import copy
import re
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Set, Tuple

import yaml

from scripts.ux._assemble import validate_selection
from scripts.ux._compare import item_label, page_differences, repeated
from scripts.ux._context import UxContext, UxError, UxOptionError
from scripts.ux._diff import org_flexipage_files
from scripts.ux._flags import (
    FLEXIPAGE_PATCH_ORDER,
    FLEXIPAGE_SUFFIX,
    active_patch_files,
    load_yaml,
    resolve_flexipage_sources,
)
from scripts.ux._patch_ops import (
    ABSENT,
    FAILED,
    REMOVED,
    PagePair,
    Regions,
    apply_patch,
    arrived,
    describe_patch,
    dropped,
    foreign_neighbor,
    property_of,
    listed,
    new_in_lists,
    own_values,
    page_items,
    patch_items,
    patch_values,
    placed_patch,
    put_into_patch,
    refresh_patch,
    rebuilt_elsewhere,
    renamed,
    regions_of,
    reverse_patch,
    taken,
)
from scripts.ux._xml import child_text, xml_text


#: How content that the org does not have stays in a patch: the write-back takes what a page lacks for removed.
_DEPLOY_FIRST = ("reassemble and deploy, and only then retrieve and write back again: until the org has this change, "
                 "a write-back removes it")


class _Entry(NamedTuple):
    """One active patch of a page: its patch directory, its file and its content."""
    feature: str
    path: Path
    patch: Dict[str, Any]

    def __str__(self) -> str:
        """The entry in a message: a page can have several tabs from one patch, so with its identifier."""
        return " ".join(filter(None, (f"{self.feature}:", describe_patch(self.patch), self.patch.get("identifier"))))


class _Notes:
    """A logger that keeps what assembly says about a page that is only tried out."""

    def __init__(self) -> None:
        self.messages: List[str] = []

    def warning(self, message: str) -> None:
        self.messages.append(message)

    info = debug = error = warning


def writeback(
    ctx: UxContext,
    org_path: Path,
    metadata_name: Optional[str] = None,
    apply: bool = False,
) -> List[Dict[str, Any]]:
    """Write back (with ``apply``) or report template changes; return per-page results.

    new_base = org_state - reverse(patches)
    """
    validate_selection("flexipages", metadata_name, ("flexipages",))
    logger = ctx.logger
    org_path = Path(org_path)
    features = ctx.features
    logger.info(f"Write-back mode: {'LIVE' if apply else 'DRY RUN'}")
    logger.info(
        "Active features: "
        + (", ".join(k for k, v in features.items() if v) or "none")
    )

    flexipages = ctx.templates_path / "flexipages"
    base_dir = flexipages / "base"
    patches_dir = flexipages / "patches"
    standalone_dir = flexipages / "standalone"
    org_dir = org_path / "flexipages"

    page_sources = resolve_flexipage_sources(base_dir, standalone_dir, features)
    org_files = org_flexipage_files(org_path, metadata_name)
    if metadata_name:
        if metadata_name not in org_files:
            raise UxOptionError(f"'{metadata_name}' not found in {org_dir}.")
        org_files = [metadata_name]
    if not org_files:
        # Nothing retrieved means no org state: reporting success would hide that.
        raise UxOptionError(f"No org flexipages in {org_dir}; nothing to write back.")

    # Every page and patch file is worked out before any is written, so whatever
    # fails on the way leaves templates and patch files untouched.
    results = []
    files: Dict[Path, Optional[str]] = {}  # new content by path; None deletes the file
    failures: List[str] = []
    for fname in org_files:
        source = page_sources.get(fname)
        if source is None:
            # Active standalone pages are in page_sources, so any owner here is
            # an inactive feature: saving the page as base would leak it.
            owners = sorted(p.parent.name for p in standalone_dir.glob(f"*/{fname}"))
            if owners:
                failures.append(
                    f"{fname}: belongs to the inactive standalone feature(s) "
                    f"{', '.join(owners)}; the flags do not match the org (set them with --flag)"
                )
                continue
            logger.info(
                f"  [new page]  {fname} — exists in org but not in "
                "templates. Saving as new base template."
            )
            files[base_dir / fname] = xml_text(ET.parse(str(org_dir / fname)).getroot())
            results.append({"file": fname, "written": apply, "new": True})
            continue
        result, page_files, failed = _writeback_page(
            ctx, fname, org_dir, source, patches_dir, apply,
            standalone=standalone_dir in source.parents,
        )
        results.append(result)
        files.update(page_files)
        failures += [f"{fname}: {f}" for f in failed]

    if failures:
        raise UxError(
            f"Write-back aborted: {len(failures)} page(s) or patch(es) could not be "
            "written back, so no template or patch file was changed. Writing them "
            "anyway would put feature content into a template, or lose an edit made in "
            "the org:\n  "
            + "\n  ".join(failures)
            + "\nWhat to do: change the entry in templates/flexipages/patches/<feature>/<page>.yml by hand, or take "
            "the edit back in the org and retrieve again. To write back the other pages meanwhile: `python "
            "scripts/ux/ux_tool.py writeback --name <page file> --apply`, one page at a time. The usual causes, and "
            "what to do about each: docs/features/dynamic-ux-assembly.md, \"Patch YAML Auto-Update\"."
        )

    if apply:
        _write_all(files)

    written = sum(1 for r in results if r["written"])
    logger.info(
        f"\nWrite-back complete: {written} written, {len(results) - written} skipped "
        f"({'live' if apply else 'dry run'})"
    )
    return results


def _write_all(files: Dict[Path, Optional[str]]) -> None:
    """Write (or, for None, delete) every file, or none: an error partway puts back those already done."""
    before = {path: path.read_bytes() if path.exists() else None for path in files}
    done: List[Path] = []
    try:
        for path, text in files.items():
            done.append(path)
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
    except BaseException:
        for path in done:
            old = before[path]
            if old is not None:
                path.write_bytes(old)
            elif path.exists():
                path.unlink()
        raise


def _writeback_page(
    ctx: UxContext,
    fname: str,
    org_dir: Path,
    source: Path,
    patches_dir: Path,
    apply: bool,
    standalone: bool,
) -> Tuple[Dict[str, Any], Dict[Path, Optional[str]], List[str]]:
    """Work out the new content of ``source`` (a base page or an active standalone
    override) and of the page's patch files from the org page.

    Return the page result, the content by path (None: delete the file), and a
    description of each edit that cannot be written back. Nothing is written here.
    """
    logger = ctx.logger
    kind = "standalone" if standalone else "base"
    org_root = ET.parse(str(org_dir / fname)).getroot()
    template_root = ET.parse(str(source)).getroot()
    page_stem = fname[: -len(FLEXIPAGE_SUFFIX)]
    patch_files = active_patch_files(patches_dir, page_stem, ctx.features)
    entries = [_Entry(feature, path, patch) for feature, path in patch_files
               for patch in load_yaml(path).get("patches") or []]

    # The page as it was before each patch was applied, and what assembly said when it could not apply one.
    was, unplaced, state = [], [], copy.deepcopy(template_root)
    for entry in entries:
        was.append(state)
        try:
            state, said = _with_patch(state, entry.patch)
        except UxError as error:
            raise UxError(f"{entry.feature}/{entry.path.name}: {error}") from error
        unplaced.append("" if page_differences(was[-1], state).content else "; ".join(said))

    failed: List[str] = []
    # On the page as the org has it: a reversal takes its patch's items off
    # wherever they are, and this would not see them any more.
    for entry in entries:
        added = put_into_patch(org_root, entry.patch, [e.patch for e in entries if e is not entry], template_root)
        if added:
            names = ", ".join(sorted(added))
            failed.append(f"{entry.feature}: {names} put into its region ({describe_patch(entry.patch)})")
            logger.error(f"    FAILED: the org moved or added {names} in a region the {entry.feature} patch adds")

    # Last-applied patch is reversed first. ``org_with[n]`` is the org's page
    # with patch n on it and none of those applied after it.
    root = copy.deepcopy(org_root)
    org_with: List[ET.Element] = []
    reversed_count = absent_count = 0
    for entry, before, missed in zip(reversed(entries), reversed(was), reversed(unplaced)):
        org_with.insert(0, copy.deepcopy(root))
        notes = _Notes()
        kind_of_patch = entry.patch.get("type")
        added_twice = patch_items(entry.patch) & page_items(before) if kind_of_patch == "insert_after_xml" else set()
        # ``root`` is the org's page without what the later patches add.
        came = not missed or arrived(entry.patch, before, root)
        others = taken(entry.patch, before, root) if missed else set()
        if others:
            result = FAILED
            notes.error(f"assembly could not apply it ({missed}), and the org has another component under its identifier: "
                        + ", ".join(sorted(others)))
        elif missed and came and added_twice:
            result = FAILED
            notes.error(f"the page had {', '.join(sorted(name for name, _ in added_twice))} without this entry, which would add it again")
        elif came:
            result = reverse_patch(root, entry.patch, before, notes)
            if missed and kind_of_patch == "insert_action" and arrived(entry.patch, before, root):
                result = FAILED
                notes.error(f"assembly could not apply it ({missed}), and the org has a button of it on a list that "
                            "did not have it, which cannot be told to be the entry's: "
                            + ", ".join(new_in_lists(entry.patch, before, root)))
        elif renamed(entry.patch, before, root):
            result = FAILED
            notes.error(f"assembly could not apply it ({missed}), and the org has a new item that can be the one it adds: "
                        + ", ".join(sorted(renamed(entry.patch, before, root))))
        else:
            result = ABSENT  # what the page has of it was there before
        if result == REMOVED:
            reversed_count += 1
            logger.info(f"    reversed {entry.patch.get('type')} from {entry.feature}")
        elif result == ABSENT:
            absent_count += 1
            logger.info(f"    skipped {entry.patch.get('type')} from {entry.feature} (already absent)")
        else:
            why = notes.messages + _out_of_place(entry.patch, org_root, root, before)
            failed.append(f"{entry}; " + "; ".join(why or ["the org moved, renamed or changed what this entry adds"]))
            logger.error(f"    FAILED to reverse {entry.patch.get('type')} from {failed[-1]}")

    logger.info(
        f"  [{kind}] {fname} ({source.parent.name}) — reversed "
        f"{reversed_count}/{len(entries)} patches"
        + (f" ({absent_count} already absent)" if absent_count else "")
    )

    # The template's own property: assembly leaves it alone, and the write-back gives the template what
    # ``root``, the org's page without what the patches add, has for it.
    for entry in [] if failed else entries:
        name = entry.patch.get("component_identifier")
        own, now = (property_of(tree, entry.patch, name) for tree in (template_root, root))
        if own is not None and now is not None and _content(own) != _content(now):
            failed.append(f"{entry}: {name} has {entry.patch['property']} in the template, so the entry does nothing, and the "
                          "org's other value would go into the template. If it belongs there, delete the entry and run the "
                          "write-back again")
            logger.error(f"    FAILED: {failed[-1]}")

    files: Dict[Path, Optional[str]] = {source: xml_text(root)}
    if not failed:
        # What a later assembly will read, not the tree it was written from.
        base_root = ET.fromstring(files[source])
        refreshed, failed = _refresh_entries(entries, base_root, template_root, org_root, org_with, was, unplaced, logger)
        if not failed:
            failed = _changed_owners(template_root, entries, base_root, refreshed) + _split_regions(
                template_root, entries, base_root, refreshed)
        for problem in failed:
            logger.error(f"    FAILED: {problem}")
        if not failed:
            for feature, path in patch_files:
                files.update(_refreshed_patch_file(
                    ctx, f"    [patch] {feature}/{fname}", path,
                    [new for entry, new in zip(entries, refreshed) if entry.path == path],
                ))
            _warn_about_inactive_patches(ctx, fname, patches_dir, state, org_root)

    return {
        "file": fname,
        "written": apply,
        "patches_reversed": reversed_count,
        "patches_total": len(entries),
        "standalone": standalone,
    }, files, failed


def _out_of_place(patch: Dict[str, Any], org_root: ET.Element, root: ET.Element, before: ET.Element) -> List[str]:
    """Which items of a patch that could not be taken off ``root`` are not where it puts them, in words."""
    names, on_page, left, had = (
        {name for name, _ in items} for items in (patch_items(patch), page_items(org_root), page_items(root), page_items(before)))
    # A patch puts buttons or columns after another one, and that one can be what the org moved.
    lists = {} if names else {
        value: " and ".join(f"{prop} of {child_text(ci, 'identifier')}" for v, prop, ci in listed(org_root) if v == value)
        for value in sorted(patch_values(patch) | {patch.get("after")} - {None})}
    return [f"{words}: {', '.join(sorted(found))}" for words, found in (
        ("in another tab or section, or on the page twice", names & left - had),
        ("not on the page, or under another identifier", names - on_page),
    ) if found] + [f"{value} is in {where}" for value, where in lists.items() if where]


def _content(elem: ET.Element) -> List[Tuple[str, str]]:
    return [(e.tag, (e.text or "").strip()) for e in elem.iter()]


def _refresh_entries(
    entries: List[_Entry], base_root: ET.Element, template_root: ET.Element, org_root: ET.Element, org_with: List[ET.Element],
    was: List[ET.Element], unplaced: List[str], logger,
) -> Tuple[List[Optional[Dict[str, Any]]], List[str]]:
    """Each patch re-derived from the org (None: dropped), so that ``base_root`` with them gives the
    org's page; and what stands in the way when there is no such patch.

    A patch that assembly could not apply (``unplaced`` says why) was never on the page, so that the
    org lacks it says nothing: it stays as it is written, unless the org has what it adds."""
    needs = {feature: set(gate) for gate, feature in FLEXIPAGE_PATCH_ORDER}
    refreshed: List[Optional[Dict[str, Any]]] = []
    state = copy.deepcopy(base_root)
    for n, entry in enumerate(entries):
        if unplaced[n]:
            try:
                with_it, said = _with_patch(state, entry.patch)
                stays = not page_differences(org_with[n], with_it).content
            except UxError:  # it also names something to which the org gave another setting
                stays = False
            if stays:
                again = rebuilt_elsewhere(entry.patch, was[n], org_with[n], [e.patch for e in entries if e is not entry])
                if again:
                    held = [name for name in again if property_of(template_root, entry.patch, name) is not None]
                    advice = (f", which has {entry.patch['property']} in the template, so the entry cannot take it. Delete the "
                              "entry" if held else
                              ". If that is the entry's, give the entry that component_identifier. If not, delete the entry")
                    return refreshed, [
                        f"{entry} was not on the page before the edit, since assembly could not apply it ({unplaced[n]}), and "
                        f"the org has the same list on {', '.join(held or again)}{advice}. Then run the write-back again. "
                        f"To keep it, then put it back with a component that is there, {_DEPLOY_FIRST}"]
                if said:
                    logger.warning(f"    assembly could not apply {entry} ({'; '.join(said)}). The org did not remove it, "
                                   "so it stays as it is. "
                                   f"Delete it, or, once the org's edits are written back, correct it, {_DEPLOY_FIRST}")
                refreshed.append(entry.patch)
                state = with_it
                continue
        always_there = copy.deepcopy(base_root)  # the page as every build with this feature has it
        for e, new in zip(entries, refreshed):
            if new and needs[e.feature] <= needs[entry.feature]:
                try:
                    apply_patch(always_there, new, _Notes())
                except UxError:  # its settings clash in a build with these alone, which says so
                    pass
        page = PagePair(base_root, org_with[n], frozenset(name for name, _ in page_items(always_there)), was[n])
        new = refresh_patch(copy.deepcopy(entry.patch), page)
        lost = dropped(entry.patch, new, was[n], org_with[n]) if unplaced[n] else []
        if lost:
            return refreshed, [
                f"{entry} was not on the page before the edit, since assembly could not apply it ({unplaced[n]}), so the org "
                f"did not remove {', '.join(lost)}. Take it out of the entry (delete the entry when nothing "
                "else is in it) and run the write-back again. To keep it, then put it back with a neighbor that is there, "
                f"{_DEPLOY_FIRST}. A deploy before the org's edits are written back undoes them"]
        if unplaced[n] and new is not None and any(new.get(key) != entry.patch.get(key) for key in ("xml", "properties")):
            return refreshed, [
                f"{entry} was not on the page before the edit, since assembly could not apply it ({unplaced[n]}), and the "
                "org has its item with other content: it can be another one that got the identifier. Give the entry the org's "
                "content, or delete it, and run the write-back again"]
        try:
            with_it, said = _with_patch(state, new)
        except UxError as error:  # the org has a setting that a patch cannot hold
            return refreshed, [f"{entry} cannot be written back: {error}"]
        problems = page_differences(org_with[n], with_it).content
        # Its items can be last on the page by luck, with a neighbor that is gone: each assembly would say so.
        placed = placed_patch(new, page) if (problems or said) and new is not None else None
        if placed is not None:
            trial, trial_said = _with_patch(state, placed)
            if not page_differences(org_with[n], trial).content:
                new, with_it, said, problems = placed, trial, trial_said, []
        if problems:
            other = foreign_neighbor(new, page) if new is not None else None
            if other is not None:
                said.append(f"right before it the org has {item_label(other)}, which a build with this feature can lack")
            # The ones after it would only repeat this.
            return refreshed, [f"{entry} cannot be written back: " + "; ".join(problems + said)]
        for message in said:
            logger.warning(f"    the {entry.feature} patch does not fit the page: {message}")
        if unplaced[n] and new is not None and new != entry.patch:
            taken = sorted(key for key in {*new, *entry.patch} if new.get(key) != entry.patch.get(key))
            logger.warning(f"    assembly could not apply {entry} ({unplaced[n]}). The org has what it adds, so the entry now "
                           f"has the org's {', '.join(taken)}. Check that this is the list or section you want, and that no rule "
                           "or setting of the entry is lost")
        refreshed.append(new)
        state = with_it
    for unordered in page_differences(org_root, state).lists:
        logger.warning(f"    the order of the buttons or columns of {unordered} is not written back: "
                       "a patch adds some of them, and puts them after the one it names")
    return refreshed, []


def _with_patch(root: ET.Element, patch: Optional[Dict[str, Any]]) -> Tuple[ET.Element, List[str]]:
    """A copy of the page with the patch on it, and what assembly says about that."""
    page, notes = copy.deepcopy(root), _Notes()
    if patch is not None:
        apply_patch(page, patch, notes)
    return page, notes.messages


def _changed_owners(
    template_root: ET.Element, entries: List[_Entry],
    base_root: ET.Element, refreshed: List[Optional[Dict[str, Any]]],
) -> List[str]:
    """Items that were the template's or one feature's, and would become another's: a build with other
    flags would gain or lose them. The same for the buttons and columns that are a feature's own."""
    def owners(root: ET.Element, patches: List[Optional[Dict[str, Any]]]) -> Dict[str, Set[tuple]]:
        found = {"the template": page_items(root) | {(value, "listed") for value, *_ in listed(root)}}
        for entry, patch in zip(entries, patches):
            if patch is not None:
                found[entry.feature] = found.get(entry.feature, set()) | patch_items(patch) | {
                    (value, "listed") for value in patch_values(patch)}
        return found

    before, after = owners(template_root, [e.patch for e in entries]), owners(base_root, refreshed)
    # Any list can take a button or column that is no feature's own, or that the template had as well.
    own = {(value, "listed") for entry in entries for value in own_values(entry.patch)} - before["the template"]
    common = {(name, kind) for had in before.values() for name, kind in had if kind == "listed"} - own
    return [
        f"{name} comes from {old} and would become part of {new}"
        for new, items in after.items() for old, had in before.items() if old != new
        for name, _ in sorted((items - before.get(new, set()) - common) & had, key=str)
    ]


def _split_regions(
    template_root: ET.Element, entries: List[_Entry],
    base_root: ET.Element, refreshed: List[Optional[Dict[str, Any]]],
) -> List[str]:
    """Items that would show a region of another owner, and did not before: a build with other flags would
    have the one without the other. A copy of a patched tab does, and a new tab to which the org gave the
    identifier of a deleted one that a patch adds."""
    def regions(root: ET.Element, patches: List[Optional[Dict[str, Any]]]) -> Dict[str, Regions]:
        return {"the template": regions_of(root), **{
            feature: regions_of(patches=[p for e, p in zip(entries, patches) if p and e.feature == feature])
            for feature in dict.fromkeys(e.feature for e in entries)}}

    before, after = regions(template_root, [e.patch for e in entries]), regions(base_root, refreshed)
    found = []
    for owner, mine in after.items():
        for region in sorted(set(mine.shown_by) - set(before[owner].shown_by) - mine.held, key=str):
            for other, theirs in after.items():
                # What the template has is in every build. It must show it there too.
                if region in theirs.held and not (other == "the template" and region in theirs.shown_by):
                    found.append(
                        f"{', '.join(sorted(mine.shown_by[region]))} would be part of {owner}, and {region}, which it "
                        f"shows, of {other}. If it is a new tab or section with the identifier of a deleted one, "
                        "delete the entry of the old one from the patch")
    return found


def _warn_about_inactive_patches(
    ctx: UxContext, fname: str, patches_dir: Path, page_before: ET.Element, org_root: ET.Element,
) -> None:
    """Name each patch of a flag that is off that fitted the page and does not any more: its anchor is
    gone, or it would add an item or a rule that the page now has. It is not changed: this org does not
    have its content. The pages have the active patches on them, which can hold its anchor."""
    page_stem = fname[: -len(FLEXIPAGE_SUFFIX)]
    active = {path for _, path in active_patch_files(patches_dir, page_stem, ctx.features)}
    for path in sorted(patches_dir.glob(f"*/{page_stem}.yml")):
        if path in active:
            continue
        said, placed = [], []
        try:
            for root in (page_before, org_root):
                page, notes = copy.deepcopy(root), _Notes()
                for patch in load_yaml(path).get("patches") or []:
                    apply_patch(page, patch, notes)
                said.append(notes.messages + [twice for twice in repeated(page) if twice not in repeated(root)])
                on_page, without = ({(value, child_text(ci, "componentName")) for value, _, ci in listed(r)} for r in (page, root))
                placed.append(on_page - without)
        except UxError as error:
            ctx.logger.warning(f"    the {path.parent.name} patch of {fname}, whose flag is off here, would stop assembly: {error}")
            continue
        except Exception as error:  # any mistake in the file: assembly with the flag stops on it, this page does not need it
            ctx.logger.warning(f"    the {path.parent.name} patch of {fname}, whose flag is off here, cannot be read: {error!r}")
            continue
        # The value its own goes after can be in the list of another component now.
        moved: Dict[str, List[str]] = {}
        for value, component in sorted(placed[1] - placed[0], key=str):
            if value in {v for v, _ in placed[0]}:
                moved.setdefault(str(component), []).append(value)
        said[1] += [f"{', '.join(values)} would be in a list of {component}" for component, values in moved.items()]
        for message in said[1]:
            if message not in said[0]:
                ctx.logger.warning(f"    the {path.parent.name} patch of {fname}, whose flag is off here, "
                                   f"no longer fits the page: {message}")


def _refreshed_patch_file(
    ctx: UxContext, label: str, patch_path: Path, refreshed: List[Optional[Dict[str, Any]]],
) -> Dict[Path, Optional[str]]:
    """The new content of one patch file, by path; nothing when it does not change."""
    patch_data = load_yaml(patch_path)
    originals = patch_data.get("patches") or []
    if refreshed == originals:
        return {}
    for patch, new in zip(originals, refreshed):
        if new is None:
            ctx.logger.info(f"{label}: {describe_patch(patch)} no longer applies to the org, removing patch entry")
    new_patches = [p for p in refreshed if p is not None]
    if not new_patches:
        ctx.logger.info(f"{label}: all patches removed, deleting patch file")
        return {patch_path: None}
    original = patch_path.read_text(encoding="utf-8")
    patch_data["patches"] = new_patches
    notes: List[str] = []
    text = rewrite_patch_entries(original, originals, refreshed, patch_data, notes)
    for note in notes:
        ctx.logger.warning(f"{label}: {note}; restore them from git diff if they still apply")
    if text is None:
        ctx.logger.warning(
            f"{label}: layout not recognised, rewriting the whole file "
            "(its comments are not kept)"
        )
        text = _patch_yaml(patch_data, original)
        if yaml.safe_load(text) != patch_data:
            raise UxError(f"{label.strip()}: YAML would not give a value of this file back as it is. Edit the file by hand")
    ctx.logger.info(f"{label}: updated ({len(new_patches)} patches)")
    return {patch_path: text}


class _BlockStr(str):
    """A string YAML writes in block style (``|``)."""


def _block_repr(dumper, data):
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")


class _PatchDumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        # Indent list items under their key (``key:\n  - item``), as the
        # hand-written patch files do, rather than PyYAML's flush-left default.
        return super().increase_indent(flow, False)


class _QuotedStr(str):
    """A string YAML writes double-quoted, as the patch file it goes into does."""


def _quoted_repr(dumper, data):
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style='"')


class _FlushPatchDumper(yaml.SafeDumper):
    """PyYAML's own layout, list items flush with their key, for files written that way."""


for _dumper in (_PatchDumper, _FlushPatchDumper):
    _dumper.add_representer(_BlockStr, _block_repr)
    _dumper.add_representer(_QuotedStr, _quoted_repr)

_QUOTED_KEY = re.compile(
    r'''^[ \t]*(?:- )?(?:"([^"\n]+)"|'([^'\n]+)'|([A-Za-z_][\w-]*)):[ \t]+"''', re.M)
_QUOTED_ITEM = re.compile(r'^[ \t]*- "', re.M)


def _in_file_style(value: Any, text: str) -> Any:
    """``value`` with its strings styled as the patch file ``text`` writes them.

    The hand-written files quote by key: ``after``, ``field`` and list items are
    double-quoted, ``type`` and ``component`` are not. A string under a key that
    the file quotes, or a list item where the file quotes its items, is written
    double-quoted, so a re-rendered entry does not change quoting it never meant
    to. Multi-line ``xml``/``anchor`` values stay block strings.
    """
    # A key may itself be quoted (``"after": "Edit"``); its value's quoting counts all the same.
    quoted_keys = {next(k for k in groups if k) for groups in _QUOTED_KEY.findall(text)}
    quote_items = bool(_QUOTED_ITEM.search(text))

    def style(v: Any, key: Optional[str], in_list: bool) -> Any:
        if isinstance(v, dict):
            return {k: style(x, k, False) for k, x in v.items()}
        if isinstance(v, list):
            return [style(x, key, True) for x in v]
        if isinstance(v, str):
            if "\n" in v:
                return _BlockStr(v) if key in ("xml", "anchor") else v
            if (quote_items if in_list else key in quoted_keys):
                return _QuotedStr(v)
        return v

    return style(value, None, False)


def _dump(data: Any, flush: bool = False) -> str:
    """YAML for ``data``; ``flush`` writes list items flush with their key."""
    return yaml.dump(
        data, Dumper=_FlushPatchDumper if flush else _PatchDumper, default_flow_style=False,
        sort_keys=False, allow_unicode=True, width=120,
    )


def _patch_yaml(data: Dict[str, Any], text: str = "") -> str:
    """A whole patch file: multi-line ``xml``/``anchor`` values as block
    strings, other strings quoted the way ``text`` (the file it replaces) quotes them."""
    data = dict(data)
    data["patches"] = [_in_file_style(p, text) for p in data.get("patches") or []]
    return _dump(data)


_PATCHES_KEY = re.compile(r"^patches:[ \t]*(#.*)?$")


def _rstrip_blank(lines: List[str]) -> List[str]:
    end = len(lines)
    while end and not lines[end - 1].strip():
        end -= 1
    return lines[:end]


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _entry_spans(lines: List[str]) -> Optional[Tuple[List[Tuple[int, int, int]], int]]:
    """Locate each entry of the top-level ``patches:`` list in ``lines``.

    Return ``([(start, item, end), ...], indent)``: an entry spans
    ``lines[start:end]``, where ``start`` takes in the comment lines directly
    above its ``- `` line (``item``), at or left of the entries' indent, so a
    removed entry takes its own comment with it. Comments deeper inside an entry
    stay part of it. None when the file does not have that shape.
    """
    key = next((i for i, line in enumerate(lines) if _PATCHES_KEY.match(line.rstrip("\n"))), None)
    if key is None:
        return None
    end = len(lines)
    for i in range(key + 1, len(lines)):
        text = lines[i].rstrip("\n")
        # A flush-left item (``- type:`` at column 0, PyYAML's default) is still
        # the list; any other unindented line is the next top-level key.
        if text.strip() and not text.startswith((" ", "\t", "#", "- ")):
            end = i
            break
    first = next((i for i in range(key + 1, end) if lines[i].lstrip(" ").startswith("- ")), None)
    if first is None:
        return None
    indent = _indent_of(lines[first])
    marker = " " * indent + "- "
    items = [i for i in range(key + 1, end) if lines[i].startswith(marker)]

    def is_entry_comment(line: str) -> bool:
        return line.lstrip(" ").startswith("#") and _indent_of(line) <= indent

    starts = []
    for item in items:
        start = item
        while start - 1 > key and is_entry_comment(lines[start - 1]):
            start -= 1
        starts.append(start)
    # A column-0 comment block right above the next top-level key is about that
    # key (or, after indented entries, about the file), not the last entry, so
    # it stays in the untouched rest of the file when that entry is dropped.
    if end < len(lines) or indent > 0:
        top = end
        while top - 1 > items[-1] and not lines[top - 1].strip():
            top -= 1  # blank lines between that block and the key
        if top - 1 > items[-1] and lines[top - 1].startswith("#"):
            while top - 1 > items[-1] and lines[top - 1].startswith("#"):
                top -= 1
            end = top
    spans = [
        (start, item, starts[n + 1] if n + 1 < len(starts) else end)
        for n, (start, item) in enumerate(zip(starts, items))
    ]
    return spans, indent


_KEY = re.compile(r"""(?:"[^"\n]*"|'[^'\n]*'|[A-Za-z_][\w-]*):""")


def _indented(rendered: str, pad: int) -> List[str]:
    return [" " * pad + line if line.strip("\n") else line
            for line in rendered.splitlines(keepends=True)]


def _key_chunks(body: List[str], indent: int) -> Optional[List[Tuple[str, List[str], int]]]:
    """Split one entry's lines into ``(key, lines, key_line)`` per top-level key.

    The first key sits on the ``- `` line; the rest start at ``indent + 2``.
    Comment lines directly above a key, no deeper than it, go with that key.
    None when the entry does not have that shape.
    """
    at = indent + 2
    if not (body and body[0].startswith(" " * indent + "- ") and _KEY.match(body[0][at:])):
        return None
    heads = [0] + [i for i in range(1, len(body))
                   if body[i].startswith(" " * at) and _KEY.match(body[i][at:])]
    starts = []
    for head in heads:
        start = head
        while start - 1 > 0 and body[start - 1].lstrip(" ").startswith("#") \
                and _indent_of(body[start - 1]) <= at and start - 1 not in heads:
            start -= 1
        starts.append(start)
    chunks = []
    for n, (start, head) in enumerate(zip(starts, heads)):
        stop = starts[n + 1] if n + 1 < len(starts) else len(body)
        key = _KEY.match(body[head][at:]).group(0)[:-1].strip("\"'")
        chunks.append((key, body[start:stop], head - start))
    return chunks


def _as_mapping(chunk: List[str], key_line: int, indent: int) -> Any:
    """Load one key's lines as a mapping, with the entry's ``- `` turned into spaces."""
    lines = list(chunk)
    line = lines[key_line]
    if line[indent:indent + 2] == "- ":
        lines[key_line] = line[:indent] + "  " + line[indent + 2:]
    return yaml.safe_load(textwrap.dedent("".join(lines)))


_BLOCK_HEADER = re.compile(r"(?:^|[:-])[ \t]+[|>]([1-9+-]{0,2})[ \t]*$|^[ \t]*[|>]([1-9+-]{0,2})[ \t]*$")


def _has_comment(lines: List[str]) -> bool:
    """True when ``lines`` (part of a YAML block) hold a comment, whole-line or inline.

    A ``#`` starts a comment only at the start of a line or after whitespace, and
    never inside a quoted string (which may span lines) or a block scalar's
    content, so the hashes in an ``xml: |`` value or in ``"a # b"`` don't count.
    """
    block_parent: Optional[int] = None  # inside a block scalar owned by the node at this column
    content: Optional[int] = None  # that scalar's content indent, once known
    quote: Optional[str] = None  # an open quoted scalar carried from an earlier line
    for raw in lines:
        text = raw.rstrip("\r\n")
        if block_parent is not None:
            if not text.strip():
                continue
            if content is None and _indent_of(text) > block_parent:
                content = _indent_of(text)  # no indicator: the first content line sets it
            if content is not None and _indent_of(text) >= content:
                continue
            # Less indented than the content (even if deeper than its key): the scalar
            # has ended, and this line is YAML again, possibly a comment.
            block_parent = content = None
        last = None  # the last non-blank character before position i on this line
        i = 0
        while i < len(text):
            c = text[i]
            if quote == '"':
                if c == "\\":
                    i += 2
                    continue
                if c == '"':
                    quote = None
            elif quote == "'":
                if c == "'":
                    if text[i + 1:i + 2] == "'":
                        i += 2
                        continue
                    quote = None
            elif c == "#" and (i == 0 or text[i - 1] in " \t"):
                return True
            elif c in "\"'" and last in (None, ":", "-", "[", "{", ",") \
                    and (i == 0 or text[i - 1] in " \t[{,"):
                quote = c  # a quoted scalar starts a node; a quote mid-word is plain text
            if c not in " \t":
                last = c
            i += 1
        header = _BLOCK_HEADER.search(text) if quote is None else None
        if header:
            # The scalar belongs to its key, or for a bare ``- |`` item, the dash. Its
            # content sits at that column plus an explicit indentation indicator (``|2``),
            # or else at the indent of its first content line.
            col = _indent_of(text)
            while text[col:col + 2] == "- " and ":" in text[col + 2:]:
                col += 2 + _indent_of(text[col + 2:])
            digits = [d for d in (header.group(1) or header.group(2) or "") if d.isdigit()]
            block_parent = col
            content = col + int(digits[0]) if digits else None
    return False


def _changed_entry(
    body: List[str], indent: int, before: Dict[str, Any], after: Dict[str, Any], text: str,
    notes: List[str],
) -> List[str]:
    """The new lines for one changed entry.

    Each key whose value is unchanged keeps its exact lines, comments and odd
    indentation included, and only changed or new keys are rendered, in the
    file's quoting. When the entry's keys cannot be told apart, the whole entry
    is rendered instead. Each comment that cannot be kept that way is named in
    ``notes``, so it is never dropped silently.
    """
    flush = indent == 0  # the file writes its lists flush with their key

    def whole() -> List[str]:
        if _has_comment(body):
            notes.append(f"comments inside {describe_patch(before)} were not kept")
        return _indented(_dump([_in_file_style(after, text)], flush), indent)

    chunks = _key_chunks(body, indent)
    if chunks is None or [k for k, _, _ in chunks] != list(before):
        return whole()
    by_key = {}
    for key, chunk, key_line in chunks:
        try:
            if _as_mapping(chunk, key_line, indent) != {key: before[key]}:
                return whole()
        except yaml.YAMLError:
            return whole()
        by_key[key] = (chunk, key_line)
    out: List[str] = []
    for n, (key, value) in enumerate(after.items()):
        if key in by_key and before[key] == value:
            chunk, key_line = by_key[key]
            piece = list(chunk)
        else:
            lead = by_key[key][0][: by_key[key][1]] if key in by_key else []
            if key in by_key and _has_comment(by_key[key][0][by_key[key][1]:]):
                notes.append(f"comments inside `{key}` of {describe_patch(before)} were not kept")
            piece = lead + _indented(_dump(_in_file_style({key: value}, text), flush), indent + 2)
            key_line = len(lead)
        line = piece[key_line]
        piece[key_line] = line[:indent] + ("- " if n == 0 else "  ") + line[indent + 2:]
        out.extend(piece)
    for key, (chunk, _) in by_key.items():
        if key not in after and _has_comment(chunk):
            notes.append(f"comments on the removed `{key}` of {describe_patch(before)} were not kept")
    return out


def rewrite_patch_entries(
    text: str,
    old: List[Dict[str, Any]],
    refreshed: List[Optional[Dict[str, Any]]],
    expected: Dict[str, Any],
    notes: Optional[List[str]] = None,
) -> Optional[str]:
    """Edit only the changed entries of patch file ``text`` in place.

    ``refreshed[n]`` is the new value of ``old[n]``, or None to drop it. An
    unchanged entry keeps its exact text, and a dropped one goes with the
    comments directly above it. A changed one keeps those comments and the
    exact lines of every key whose value did not change; only its changed or new
    keys are rendered (see ``_changed_entry``). The rest of the file is untouched,
    so a writeback's diff shows only what changed. Return None when the file's layout is not recognised or
    the result would not load as ``expected``; the caller then rewrites it whole.
    """
    lines = text.splitlines(keepends=True)
    found = _entry_spans(lines)
    if found is None:
        return None
    spans, indent = found
    if len(spans) != len(old) or len(refreshed) != len(old):
        return None
    found_notes: List[str] = []
    out = lines[: spans[0][0]]
    for (start, item, end), before, after in zip(spans, old, refreshed):
        chunk = lines[start:end]
        try:
            # Proves the span is this entry, and nothing more, before reusing it.
            if yaml.safe_load("".join(chunk)) != [before]:
                return None
        except yaml.YAMLError:
            return None
        if after is None:
            continue
        if after == before:
            out.extend(chunk)
            continue
        out.extend(lines[start:item])
        body = _rstrip_blank(lines[item:end])
        out.extend(_changed_entry(body, indent, before, after, text, found_notes))
        # Keep the blank lines that separated it from the next entry.
        out.extend(lines[item + len(body):end])
    out.extend(lines[spans[-1][2]:])
    edited = "".join(out)
    try:
        if yaml.safe_load(edited) != expected:
            return None
    except yaml.YAMLError:
        return None
    if notes is not None:
        notes.extend(found_notes)
    return edited
