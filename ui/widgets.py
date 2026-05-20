

from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.properties import BooleanProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.screenmanager import Screen
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.clock import Clock
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from ui import theme


def _c():
    return theme.colors()


class ThemedWidget:
    """Mixin for widgets that support light/dark theme refresh."""

    def apply_theme(self):
        pass

    def _register_theme(self, app=None):
        if app is None:
            from kivy.app import App
            app = App.get_running_app()
        if app is not None and hasattr(app, "_register_themed"):
            app._register_themed(self)


class ThemedScreen(Screen, ThemedWidget):
    """Screen with theme-aware background."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        c = theme.colors()
        with self.canvas.before:
            self._screen_bg_color = Color(*c["BG"])
            self._screen_bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[0])
        self.bind(pos=self._update_screen_bg, size=self._update_screen_bg)

    def _update_screen_bg(self, *_args):
        self._screen_bg.pos = self.pos
        self._screen_bg.size = self.size

    def apply_theme(self):
        self._screen_bg_color.rgba = theme.colors()["BG"]
        if self.canvas is not None:
            self.canvas.ask_update()


class Card(BoxLayout, ThemedWidget):
    """Rounded panel container."""

    def __init__(self, app=None, **kwargs):
        super().__init__(**kwargs)
        self.orientation = "vertical"
        self.padding = dp(16)
        self.spacing = dp(10)
        with self.canvas.before:
            self._bg_color = Color(*_c()["SURFACE"])
            self._bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(12)])
        self.bind(pos=self._update_rect, size=self._update_rect)
        self._register_theme(app)

    def apply_theme(self):
        self._bg_color.rgba = _c()["SURFACE"]
        if self.canvas is not None:
            self.canvas.ask_update()

    def _update_rect(self, *_args):
        self._bg.pos = self.pos
        self._bg.size = self.size


class AccentButton(Button, ThemedWidget):
    """Primary action button."""

    def __init__(self, **kwargs):
        c = _c()
        kwargs.setdefault("background_color", (0, 0, 0, 0))
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("color", c["TEXT"])
        kwargs.setdefault("bold", True)
        kwargs.setdefault("font_size", dp(14))
        super().__init__(**kwargs)
        with self.canvas.before:
            self._fill = Color(*theme.ACCENT)
            self._rect = RoundedRectangle(
                pos=self.pos, size=self.size, radius=[dp(8)]
            )
        self.bind(pos=self._update_rect, size=self._update_rect, state=self._on_state)
        self._register_theme()

    def apply_theme(self):
        c = _c()
        self.color = c["TEXT"]
        self._fill.rgba = theme.ACCENT_DARK if self.state == "down" else theme.ACCENT
        if self.canvas is not None:
            self.canvas.ask_update()

    def _on_state(self, _instance, state):
        self._fill.rgba = theme.ACCENT_DARK if state == "down" else theme.ACCENT

    def _update_rect(self, *_args):
        self._rect.pos = self.pos
        self._rect.size = self.size


class SecondaryButton(Button, ThemedWidget):
    """Secondary button."""

    def __init__(self, **kwargs):
        c = _c()
        kwargs.setdefault("background_color", (0, 0, 0, 0))
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("color", c["TEXT"])
        kwargs.setdefault("font_size", dp(13))
        super().__init__(**kwargs)
        with self.canvas.before:
            self._fill = Color(*c["SURFACE_LIGHT"])
            self._rect = RoundedRectangle(
                pos=self.pos, size=self.size, radius=[dp(8)]
            )
        self.bind(pos=self._update_rect, size=self._update_rect)
        self._register_theme()

    def apply_theme(self):
        c = _c()
        self.color = c["TEXT"]
        self._fill.rgba = c["SURFACE_LIGHT"]
        if self.canvas is not None:
            self.canvas.ask_update()

    def _update_rect(self, *_args):
        self._rect.pos = self.pos
        self._rect.size = self.size


class SectionTitle(Label, ThemedWidget):
    def __init__(self, **kwargs):
        kwargs.setdefault("color", theme.ACCENT)
        kwargs.setdefault("bold", True)
        kwargs.setdefault("font_size", dp(18))
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(32))
        kwargs.setdefault("halign", "left")
        kwargs.setdefault("valign", "middle")
        super().__init__(**kwargs)
        self.bind(size=self._set_text_size)
        self._register_theme()

    def apply_theme(self):
        self.color = theme.ACCENT

    def _set_text_size(self, instance, size):
        instance.text_size = (size[0], None)


class MutedLabel(Label, ThemedWidget):
    def __init__(self, **kwargs):
        kwargs.setdefault("color", _c()["TEXT_MUTED"])
        kwargs.setdefault("font_size", dp(13))
        super().__init__(**kwargs)
        self._register_theme()

    def apply_theme(self):
        self.color = _c()["TEXT_MUTED"]


class StatusBadge(Label, ThemedWidget):
    status = StringProperty("Stopped")

    def __init__(self, **kwargs):
        kwargs.setdefault("bold", True)
        kwargs.setdefault("font_size", dp(20))
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(40))
        super().__init__(**kwargs)
        self.bind(status=self._update_display)
        self._register_theme()

    def apply_theme(self):
        self._update_display()

    def _update_display(self, *_args):
        status = self.status
        if "Running" in status:
            self.color = theme.ACCENT
        elif "Stopping" in status:
            self.color = theme.ACCENT_DARK
        else:
            self.color = _c()["TEXT_MUTED"]
        self.text = status


class TableList(ScrollView):
    """Scrollable list of toggleable table rows."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.do_scroll_x = False
        self.selected = set()
        self._layout = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            spacing=dp(4),
            padding=(0, dp(4)),
        )
        self._layout.bind(minimum_height=self._layout.setter("height"))
        self.add_widget(self._layout)

    def set_tables(self, tables):
        self.selected.clear()
        self._layout.clear_widgets()
        for name in tables:
            row = TableRow(name)
            row.bind(on_toggle=self._on_toggle)
            self._layout.add_widget(row)

    def _on_toggle(self, row, selected):
        if selected:
            self.selected.add(row.table_name)
        else:
            self.selected.discard(row.table_name)

    def get_selected(self):
        return sorted(self.selected)

    def select_all(self):
        for child in self._layout.children:
            if isinstance(child, TableRow):
                child.set_selected(True)
                self.selected.add(child.table_name)

    def clear_selection(self):
        for child in self._layout.children:
            if isinstance(child, TableRow):
                child.set_selected(False)
        self.selected.clear()

    def apply_theme(self):
        for child in self._layout.children:
            if hasattr(child, "apply_theme"):
                child.apply_theme()


class TableRow(BoxLayout, ThemedWidget):
    __events__ = ("on_toggle",)

    table_name = StringProperty("")
    selected = BooleanProperty(False)

    def __init__(self, table_name, **kwargs):
        super().__init__(**kwargs)
        self.orientation = "horizontal"
        self.size_hint_y = None
        self.height = dp(36)
        self.spacing = dp(8)
        self.table_name = table_name
        self._btn = SecondaryButton(
            text=table_name,
            size_hint_x=1,
            on_press=self._toggle,
        )
        self.add_widget(self._btn)
        self.bind(selected=self._refresh_style)

    def apply_theme(self):
        self._btn.apply_theme()
        self._refresh_style()

    def _toggle(self, *_args):
        self.selected = not self.selected
        self.dispatch("on_toggle", self.selected)

    def on_toggle(self, selected):
        pass

    def set_selected(self, value):
        self.selected = value
        self._refresh_style()

    def _refresh_style(self, *_args):
        c = _c()
        if self.selected:
            self._btn.color = theme.ACCENT
        else:
            self._btn.color = c["TEXT"]


class SimpleList(ScrollView):
    """Selectable string list."""

    def __init__(self, multiselect=False, **kwargs):
        super().__init__(**kwargs)
        self.multiselect = multiselect
        self.selected = set()
        self._layout = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            spacing=dp(4),
        )
        self._layout.bind(minimum_height=self._layout.setter("height"))
        self.add_widget(self._layout)

    def set_items(self, items):
        self.selected.clear()
        self._layout.clear_widgets()
        for item in items:
            btn = SecondaryButton(
                text=item,
                size_hint_y=None,
                height=dp(34),
                on_press=lambda _b, name=item: self._on_press(name),
            )
            self._layout.add_widget(btn)

    def _on_press(self, name):
        if self.multiselect:
            if name in self.selected:
                self.selected.remove(name)
            else:
                self.selected.add(name)
        else:
            self.selected = {name}

    def get_selected(self):
        return list(self.selected)

    def apply_theme(self):
        for child in self._layout.children:
            if hasattr(child, "apply_theme"):
                child.apply_theme()


def show_popup(title, message, buttons=None):
    if buttons is None:
        buttons = [("OK", lambda: None)]

    content = BoxLayout(orientation="vertical", padding=dp(20), spacing=dp(12))
    content.add_widget(
        SectionTitle(text=title, size_hint_y=None, height=dp(28))
    )
    msg = MutedLabel(
        text=message,
        size_hint_y=None,
        halign="left",
        valign="top",
    )
    msg.bind(texture_size=lambda inst, val: setattr(inst, "height", val[1] + dp(8)))
    content.add_widget(msg)

    btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
    popup = Popup(
        title="",
        content=content,
        size_hint=(0.85, None),
        height=dp(180),
        separator_height=0,
        background="",
        background_color=(0, 0, 0, 0.7),
    )

    for label, callback in buttons:
        def make_cb(cb):
            def _cb(*_a):
                cb()
                popup.dismiss()
            return _cb

        if label.lower() in ("ok", "yes", "save", "add", "confirm"):
            btn = AccentButton(text=label, on_press=make_cb(callback))
        else:
            btn = SecondaryButton(text=label, on_press=make_cb(callback))
        btn_row.add_widget(btn)

    content.add_widget(btn_row)
    popup.open()
    return popup


def show_confirm(title, message, on_confirm, on_cancel=None):
    show_popup(
        title,
        message,
        [
            ("Cancel", on_cancel or (lambda: None)),
            ("Confirm", on_confirm),
        ],
    )


class ThemedSpinnerOption(Button, ThemedWidget):
    """Dropdown row for ThemedSpinner."""

    def __init__(self, **kwargs):
        c = _c()
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(44))
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("background_color", c["INPUT_BG"])
        kwargs.setdefault("color", c["TEXT"])
        super().__init__(**kwargs)

    def apply_theme(self):
        c = _c()
        self.background_color = c["INPUT_BG"]
        self.color = c["TEXT"]


class ThemedSpinner(Spinner, ThemedWidget):
    """Spinner with theme-aware field and dropdown list colors."""

    option_cls = ThemedSpinnerOption

    def __init__(self, **kwargs):
        c = _c()
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("background_color", c["INPUT_BG"])
        kwargs.setdefault("color", c["TEXT"])
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(44))
        super().__init__(**kwargs)
        self._register_theme()
        self.bind(is_open=self._on_open_changed)

    def apply_theme(self):
        c = _c()
        self.background_color = c["INPUT_BG"]
        self.color = c["TEXT"]
        self._update_dropdown()
        self._style_dropdown()

    def _on_open_changed(self, _instance, is_open):
        if is_open:
            Clock.schedule_once(lambda _dt: self._style_dropdown(), 0)

    def _style_dropdown(self):
        if not self._dropdown:
            return
        c = _c()
        container = getattr(self._dropdown, "container", None)
        if not container:
            return
        for child in container.children:
            if isinstance(child, ThemedSpinnerOption):
                child.apply_theme()
            elif isinstance(child, Button):
                child.background_normal = ""
                child.background_down = ""
                child.background_color = c["INPUT_BG"]
                child.color = c["TEXT"]


class FormField(BoxLayout, ThemedWidget):
    def __init__(self, label, default="", password=False, **kwargs):
        super().__init__(**kwargs)
        self.orientation = "vertical"
        self.size_hint_y = None
        self.height = dp(72)
        self.spacing = dp(4)
        self._label = MutedLabel(text=label, size_hint_y=None, height=dp(20))
        self.add_widget(self._label)
        c = _c()
        self.input = TextInput(
            text=default,
            multiline=False,
            password=password,
            size_hint_y=None,
            height=dp(40),
            background_normal="",
            background_active="",
            background_color=c["INPUT_BG"],
            foreground_color=c["TEXT"],
            cursor_color=theme.ACCENT,
            padding=(dp(12), dp(10)),
        )
        self.add_widget(self.input)
        self._register_theme()

    def apply_theme(self):
        c = _c()
        self._label.apply_theme()
        self.input.background_color = c["INPUT_BG"]
        self.input.foreground_color = c["TEXT"]

    @property
    def text(self):
        return self.input.text.strip()
