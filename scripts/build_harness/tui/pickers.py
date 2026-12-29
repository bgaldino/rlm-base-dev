"""Shared Build Manager dropdown updates."""

from textual.css.query import NoMatches
from textual.widgets import Select


def set_picker_options(picker: Select, names: list[str], prompt: str) -> bool:
    """Discard late worker results while Textual is taking the screen apart."""
    if not picker.is_attached:
        return False
    try:
        # A Select can outlive the child widgets used by both of these updates.
        picker.set_options([(name, name) for name in names])
        picker.prompt = prompt
    except NoMatches:
        return False
    picker.disabled = not names
    return True
