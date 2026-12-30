"""Shared Build Manager dropdown updates."""

import asyncio

from textual.containers import Horizontal
from textual.css.query import NoMatches
from textual.widgets import Input, Label, Select
from textual.widgets._select import SelectCurrent, SelectOverlay

from . import hubs


def set_picker_options(picker: Select, names: list[str], prompt: str) -> bool:
    """Discard late worker results while Textual is taking the screen apart."""
    if not picker.is_attached:
        return False
    # Check the children explicitly: whether the update itself raises depends on removal timing.
    if not (picker.query(SelectCurrent) and picker.query(SelectOverlay)):
        return False
    try:
        # A Select can outlive the child widgets used by both of these updates.
        picker.set_options([(name, name) for name in names])
        picker.prompt = prompt
    except NoMatches:
        return False
    picker.disabled = not names
    return True


class PickerField(Horizontal):
    """Offer suggested values without preventing manual entry."""

    def __init__(self, field: Input, picker_id: str, *, label="", **kwargs):
        self.field = field
        self.picker = Select([], id=picker_id, prompt="Loading…", compact=True, disabled=True)
        children = [Label(label)] if label else []
        super().__init__(*children, field, self.picker, **kwargs)

    def on_select_changed(self, event: Select.Changed):
        if isinstance(event.value, str):
            self.field.value = event.value
            self.picker.clear()


class HubField(PickerField):
    """Load the CLI default and known Dev Hubs without overwriting typed text."""

    def __init__(self, value="", *, on_default=None, field_id="hub-input", picker_id="hub-list", **kwargs):
        super().__init__(Input(value, id=field_id, placeholder="Enter alias"), picker_id, **kwargs)
        self.on_default = on_default

    def on_mount(self):
        self.run_worker(self._load())

    async def _load(self):
        preferred = self.field.value or await asyncio.to_thread(hubs.default_hub)
        if not self.field.is_attached:
            return
        if preferred:
            if not self.field.value:
                self.field.value = preferred
            if self.on_default:
                self.on_default(preferred)
        choices = await asyncio.to_thread(hubs.authorized_hubs)
        set_picker_options(self.picker, choices, "Choose Hub" if choices else "Enter alias")
