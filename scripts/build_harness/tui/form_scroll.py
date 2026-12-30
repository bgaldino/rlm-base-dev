"""A scrolling form whose arrow keys move between controls."""

from textual.binding import Binding
from textual.containers import VerticalScroll


class FormScroll(VerticalScroll):
    """Hand arrows a focused control did not use to the app's focus movement.

    A plain scroller binds the arrows itself and would take them first.
    """

    BINDINGS = [Binding(key, f"app.navigate('{key}')", show=False) for key in ("up", "down", "left", "right")]
