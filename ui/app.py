

import logging
import sys
from pathlib import Path

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import NumericProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.progressbar import ProgressBar
from kivy.uix.screenmanager import Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.switch import Switch
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from main import create_services, logger
from ui.controller import ReBaseController
from ui import theme
from ui.theme import ACCENT
from ui.widgets import (
    AccentButton,
    Card,
    FormField,
    MutedLabel,
    SecondaryButton,
    SectionTitle,
    SimpleList,
    StatusBadge,
    TableList,
    ThemedScreen,
    ThemedSpinner,
    show_confirm,
    show_popup,
)

def _icons_dir() -> Path:
    """Icons folder: project tree when running from source, bundle path when frozen."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets" / "icons"
    return Path(__file__).resolve().parent.parent / "assets" / "icons"


KV_PATH = Path(__file__).parent / "rebase.kv"


class NavButton(Button):
    screen_name = StringProperty("")

    def __init__(self, **kwargs):
        c = theme.colors()
        kwargs.setdefault("background_color", (0, 0, 0, 0))
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("color", c["TEXT_MUTED"])
        kwargs.setdefault("font_size", dp(14))
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(48))
        super().__init__(**kwargs)

    def apply_theme(self, accent=False):
        c = theme.colors()
        self.color = ACCENT if accent else c["TEXT_MUTED"]


class BaseScreen(ThemedScreen):
    def get_app(self):
        return App.get_running_app()


class DatabasesScreen(BaseScreen):
    def on_enter(self, *_args):
        if "db_list" not in self.ids:
            return
        self._refresh_list()

    def _refresh_list(self):
        app = self.get_app()
        if "db_list" not in self.ids:
            return
        self.ids.db_list.set_items(app.controller.get_database_display_list())
        self.ids.db_info.text = "Select a database and tap Test Connection."

    def add_database(self):
        self.get_app().show_add_database_popup(self._refresh_list)

    def remove_database(self):
        app = self.get_app()
        selected = self.ids.db_list.get_selected()
        if not selected:
            show_popup("Warning", "Select a database to remove.")
            return
        items = app.controller.get_database_display_list()
        try:
            idx = items.index(selected[0])
        except ValueError:
            return
        name = app.controller.get_database_by_index(idx)["name"]

        def confirm():
            app.controller.remove_database_by_index(idx)
            self._refresh_list()
            show_popup("Success", f"Removed '{name}'.")

        show_confirm("Confirm", f"Remove database '{name}'?", confirm)

    def test_connection(self):
        app = self.get_app()
        selected = self.ids.db_list.get_selected()
        if not selected:
            show_popup("Warning", "Select a database to test.")
            return
        items = app.controller.get_database_display_list()
        try:
            idx = items.index(selected[0])
        except ValueError:
            return
        ok, message = app.controller.test_connection(idx)
        self.ids.db_info.text = message
        if ok:
            show_popup("Success", f"Connected.\n{message.split(chr(10))[0]}")
        else:
            show_popup("Connection Failed", message)


class VerifyScreen(BaseScreen):
    selected_tables = []

    def on_enter(self, *_args):
        if "verify_db_spinner" not in self.ids:
            return
        app = self.get_app()
        names = app.controller.get_database_names()
        spinner = self.ids.verify_db_spinner
        spinner.values = names if names else ["No databases"]
        if names:
            spinner.text = names[0]
            self.load_tables()
        else:
            spinner.text = "No databases"
            self.ids.available_tables.set_tables([])

    def load_tables(self):
        db = self.ids.verify_db_spinner.text
        if db in ("No databases", ""):
            return
        try:
            tables = self.get_app().controller.load_tables_for_db(db)
            self.ids.available_tables.set_tables(tables)
        except Exception as e:
            show_popup("Error", f"Failed to load tables:\n{e}")

    def add_tables(self):
        for t in self.ids.available_tables.get_selected():
            if t not in self.selected_tables:
                self.selected_tables.append(t)
        self._refresh_selected()

    def add_all_tables(self):
        self.ids.available_tables.select_all()
        self.add_tables()

    def remove_tables(self):
        to_remove = set(self.ids.selected_list.get_selected())
        self.selected_tables = [t for t in self.selected_tables if t not in to_remove]
        self._refresh_selected()

    def clear_tables(self):
        self.selected_tables = []
        self._refresh_selected()

    def _refresh_selected(self):
        self.ids.selected_list.set_items(self.selected_tables)

    def start_verification(self):
        app = self.get_app()
        db = self.ids.verify_db_spinner.text
        if not db or db == "No databases":
            show_popup("Warning", "Select a database.")
            return
        if not self.selected_tables:
            show_popup("Warning", "Add at least one table to verify.")
            return
        try:
            block_size = int(self.ids.block_size.text)
            primary_key = self.ids.primary_key.text.strip()
            if block_size <= 0:
                raise ValueError("Block size must be positive")
            if not primary_key:
                raise ValueError("Primary key cannot be empty")
        except ValueError as e:
            show_popup("Error", str(e))
            return

        self.ids.results.text = ""
        app.controller.start_verification(
            db,
            list(self.selected_tables),
            primary_key,
            block_size,
            on_progress=self._on_progress,
            on_result=self._on_result,
            on_complete=self._on_complete,
            on_error=self._on_error,
        )

    def _on_progress(self, value, message):
        self.ids.progress.value = value
        self.ids.progress_label.text = message

    def _on_result(self, text):
        self.ids.results.text += text

    def _on_complete(self, title, message):
        show_popup(title, message)

    def _on_error(self, message):
        show_popup("Error", f"Verification failed:\n{message}")


class MonitorScreen(BaseScreen):
    _suppress_switch = False
    _status_poll_event = None

    def on_enter(self, *_args):
        if "monitor_switch" not in self.ids:
            return
        self._sync_from_config()

    def _sync_from_config(self):
        app = self.get_app()
        cfg = app.controller.get_monitoring_config()
        sw = self.ids.monitor_switch

        self._suppress_switch = True
        sw.active = cfg["enabled"]
        self._suppress_switch = False

        self.ids.interval_input.text = str(cfg["interval"])
        self._update_status()
        self._refresh_monitored()

        names = app.controller.get_database_names()
        spinner = self.ids.monitor_db_spinner
        spinner.values = names if names else ["No databases"]
        if names:
            spinner.text = names[0]
            self.load_monitor_tables()
        else:
            spinner.text = "No databases"

    def _update_status(self):
        enabled = self.ids.monitor_switch.active
        self.ids.status_badge.status = self.get_app().controller.get_monitor_status_text(
            enabled
        )

    def _cancel_status_poll(self):
        if MonitorScreen._status_poll_event is not None:
            Clock.unschedule(MonitorScreen._status_poll_event)
            MonitorScreen._status_poll_event = None

    def _start_status_poll(self):
        self._cancel_status_poll()
        MonitorScreen._status_poll_event = Clock.schedule_interval(
            self._poll_status, 0.2
        )

    def on_switch(self, _instance, active):
        if self._suppress_switch:
            return
        Clock.schedule_once(lambda _dt: self._apply_monitor_switch(active), 0)

    def _apply_monitor_switch(self, active):
        app = self.get_app()
        try:
            interval = int(self.ids.interval_input.text)
        except ValueError:
            show_popup("Error", "Invalid interval value.")
            self._suppress_switch = True
            self.ids.monitor_switch.active = not active
            self._suppress_switch = False
            return

        ok, err = app.controller.set_monitoring_enabled(active, interval)
        if not ok:
            show_popup("Error", err)
            self._suppress_switch = True
            self.ids.monitor_switch.active = False
            self._suppress_switch = False
            return

        self._update_status()
        if not active and app.controller.is_busy():
            self._start_status_poll()
        else:
            self._cancel_status_poll()

    def _poll_status(self, _dt):
        self._update_status()
        if not self.get_app().controller.needs_monitor_status_poll(
            self.ids.monitor_switch.active
        ):
            self._cancel_status_poll()
            return False
        return True

    def update_interval(self):
        try:
            interval = int(self.ids.interval_input.text)
        except ValueError:
            show_popup("Error", "Invalid interval value.")
            return
        ok, msg = self.get_app().controller.update_monitoring_interval(interval)
        if ok:
            show_popup("Success", msg)
        else:
            show_popup("Error", msg)

    def load_monitor_tables(self):
        db = self.ids.monitor_db_spinner.text
        if db in ("No databases", ""):
            return
        try:
            tables = self.get_app().controller.load_tables_for_db(db)
            self.ids.monitor_available.set_tables(tables)
        except Exception as e:
            show_popup("Error", f"Failed to load tables:\n{e}")

    def add_monitored(self):
        db = self.ids.monitor_db_spinner.text
        if not db or db == "No databases":
            show_popup("Warning", "Select a database.")
            return
        tables = self.ids.monitor_available.get_selected()
        if not tables:
            show_popup("Warning", "Select tables to monitor.")
            return
        self.get_app().controller.add_watched_tables(db, tables)
        self._refresh_monitored()
        show_popup("Success", f"Added {len(tables)} table(s).")

    def remove_monitored(self):
        selected = self.ids.monitored_list.get_selected()
        if not selected:
            show_popup("Warning", "Select tables to remove.")
            return
        self.get_app().controller.remove_watched_tables(selected)
        self._refresh_monitored()

    def _refresh_monitored(self):
        items = self.get_app().controller.get_watched_display_list()
        self.ids.monitored_list.set_items(items)


class LogsScreen(BaseScreen):
    pass


class SettingsScreen(BaseScreen):
    def on_enter(self, *_args):
        if "theme_switch" not in self.ids:
            return
        app = self.get_app()
        app._suppress_theme = True
        self.ids.theme_switch.active = theme.is_dark_mode()
        app._suppress_theme = False


class ReBaseApp(App):
    title = "reBase"
    progress_value = NumericProperty(0)

    def _resolve_icon_path(self):
        """Prefer icon.png, then icon.ico."""
        base = _icons_dir()
        for name in ("icon.png", "icon.ico"):
            path = base / name
            if path.is_file():
                return str(path)
        return None

    def _prepare_window_icon(self):
        """Use icon.png (or .ico) path directly for App.icon."""
        return self._resolve_icon_path()

    def _set_windows_app_user_model_id(self, *_args):
        if sys.platform != "win32":
            return
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "reBase.reBase.desktop.1"
            )
        except Exception as e:
            logger.debug("AppUserModelID not set: %s", e)

    def build(self):
        icon_path = self._prepare_window_icon()
        self._themed_inputs = []
        self._themed_spinners = []
        self._themed_widgets = []
        self._suppress_theme = False
        c = theme.colors()
        Window.clearcolor = c["BG"]
        if icon_path:
            self.icon = icon_path
            if sys.platform == "win32":
                Clock.schedule_once(self._set_windows_app_user_model_id, 0.05)
        Window.size = (1100, 720)
        Window.minimum_width, Window.minimum_height = 900, 600
        self.services = create_services()
        self.controller = ReBaseController(self.services, self.schedule_ui)
        self._log_buffer = []
        self._setup_log_handler()
        if KV_PATH.exists():
            Builder.load_file(str(KV_PATH))
        return self._build_root()

    def on_start(self):
        # Detach only after the window exists so import/init errors still print to
        # the console when launched from a terminal; skip if no console (e.g. windowed build).
        if getattr(sys, "frozen", False) and sys.platform == "win32":
            try:
                import ctypes

                if ctypes.windll.kernel32.GetConsoleWindow():
                    ctypes.windll.kernel32.FreeConsole()
            except Exception:
                pass

    def _build_root(self):
        c = theme.colors()
        root = FloatLayout()
        with root.canvas.before:
            self._bg_color = Color(*c["BG"])
            self._bg = Rectangle(size=Window.size)
        Window.bind(size=lambda *_a: setattr(self._bg, "size", Window.size))

        main = BoxLayout(orientation="horizontal")

        # Sidebar
        nav = BoxLayout(
            orientation="vertical",
            size_hint_x=None,
            width=dp(200),
            padding=(dp(12), dp(20)),
            spacing=dp(6),
        )
        with nav.canvas.before:
            self._nav_fill = Color(*c["SURFACE"])
            nav._nav_bg = Rectangle(pos=nav.pos, size=nav.size)
        nav.bind(
            pos=lambda inst, val: setattr(nav._nav_bg, "pos", val),
            size=lambda inst, val: setattr(nav._nav_bg, "size", val),
        )

        self._logo = Label(
            text=theme.logo_markup(),
            markup=True,
            bold=True,
            font_size=dp(26),
            color=c["TEXT"],
            size_hint_y=None,
            height=dp(56),
        )
        nav.add_widget(self._logo)
        nav.add_widget(
            MutedLabel(
                text="Integrity & Recovery",
                font_size=dp(11),
                size_hint_y=None,
                height=dp(24),
            )
        )
        nav.add_widget(Widget(size_hint_y=1))

        self.sm = ScreenManager()
        self._screens = {
            "databases": DatabasesScreen(name="databases"),
            "verify": VerifyScreen(name="verify"),
            "monitor": MonitorScreen(name="monitor"),
            "logs": LogsScreen(name="logs"),
            "settings": SettingsScreen(name="settings"),
        }
        self._build_screen_contents()
        for screen in self._screens.values():
            self.sm.add_widget(screen)

        nav_buttons = [
            ("Databases", "databases"),
            ("Verify & Restore", "verify"),
            ("Auto Monitor", "monitor"),
            ("Logs", "logs"),
            ("Settings", "settings"),
        ]
        self._nav_btns = []
        for label, screen in nav_buttons:
            btn = NavButton(text=label, screen_name=screen)
            btn.bind(on_press=self._on_nav)
            nav.add_widget(btn)
            self._nav_btns.append(btn)

        main.add_widget(nav)
        main.add_widget(self.sm)
        root.add_widget(main)

        self.root = root
        self._highlight_nav("databases")
        self.apply_theme()
        if self.controller.get_monitoring_config()["enabled"]:
            Clock.schedule_once(lambda _dt: self.controller.auto_monitor.start(), 0)
        return root

    def _on_theme_toggle(self, _instance, active):
        if self._suppress_theme:
            return
        theme.set_dark_mode(active)
        self.apply_theme()

    def _register_themed(self, widget):
        if widget not in self._themed_widgets:
            self._themed_widgets.append(widget)

    def apply_theme(self):
        c = theme.colors()
        Window.clearcolor = c["BG"]
        self._bg_color.rgba = c["BG"]
        self._nav_fill.rgba = c["SURFACE"]
        self._logo.text = theme.logo_markup()
        self._logo.color = c["TEXT"]

        for btn in self._nav_btns:
            btn.apply_theme(btn.screen_name == self.sm.current)

        for screen in self._screens.values():
            if hasattr(screen, "apply_theme"):
                screen.apply_theme()

        for widget in list(self._themed_widgets):
            if hasattr(widget, "apply_theme"):
                widget.apply_theme()

        for screen in self._screens.values():
            for widget in screen.ids.values():
                if hasattr(widget, "apply_theme"):
                    widget.apply_theme()

        for inp in self._themed_inputs:
            inp.foreground_color = c["TEXT"]
            if len(inp.background_color) == 4 and inp.background_color[3] > 0:
                inp.background_color = c["INPUT_BG"]

        for sp in self._themed_spinners:
            if hasattr(sp, "apply_theme"):
                sp.apply_theme()
            else:
                sp.background_normal = ""
                sp.background_down = ""
                sp.background_color = c["INPUT_BG"]
                sp.color = c["TEXT"]

        if self.root and self.root.canvas:
            self.root.canvas.ask_update()

    def _walk_themed(self, parent):
        for child in parent.children:
            yield child
            yield from self._walk_themed(child)

    def _register_input(self, widget):
        self._themed_inputs.append(widget)
        return widget

    def _register_spinner(self, widget):
        self._themed_spinners.append(widget)
        return widget

    def _highlight_nav(self, screen_name):
        for btn in self._nav_btns:
            btn.apply_theme(btn.screen_name == screen_name)

    def _on_nav(self, button):
        self.sm.current = button.screen_name
        self._highlight_nav(button.screen_name)

    def schedule_ui(self, callback, *args):
        Clock.schedule_once(lambda _dt: callback(*args), 0)

    def _setup_log_handler(self):
        class KivyLogHandler(logging.Handler):
            def __init__(self, app_ref):
                super().__init__()
                self.app_ref = app_ref

            def emit(self, record):
                msg = self.format(record)
                self.app_ref.schedule_ui(self.app_ref._append_log, msg)

        handler = KivyLogHandler(self)
        handler.setFormatter(
            logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
        )
        logger.addHandler(handler)

    def _append_log(self, msg):
        self._log_buffer.append(msg)
        if len(self._log_buffer) > 500:
            self._log_buffer = self._log_buffer[-500:]
        logs = self.sm.get_screen("logs")
        if "log_view" in logs.ids:
            logs.ids.log_view.text = "\n".join(self._log_buffer)
            logs.ids.log_view.cursor = (0, len(self._log_buffer))

    def on_stop(self):
        self.controller.shutdown()

    def show_add_database_popup(self, on_saved):
        c = theme.colors()

        root = BoxLayout(
            orientation="vertical",
            padding=dp(16),
            spacing=dp(10),
            size_hint=(1, 1),
        )

        scroll = ScrollView(do_scroll_x=False, size_hint_y=1)
        form = BoxLayout(
            orientation="vertical",
            spacing=dp(10),
            size_hint_y=None,
            size_hint_x=1,
        )
        form.bind(minimum_height=form.setter("height"))
        scroll.add_widget(form)

        db_type = ThemedSpinner(
            text="PostgreSQL",
            values=("PostgreSQL", "MySQL", "SQLite"),
        )
        self._register_spinner(db_type)

        name_field = FormField("Connection Name")

        fields_host = BoxLayout(
            orientation="vertical",
            spacing=dp(8),
            size_hint_y=None,
        )
        fields_host.bind(minimum_height=fields_host.setter("height"))

        host_f = FormField("Host", "localhost")
        port_f = FormField("Port", "5432")
        database_f = FormField("Database")
        user_f = FormField("Username")
        pass_f = FormField("Password", password=True)
        path_f = FormField("Database Path")

        def browse_sqlite(*_a):
            chooser = FileChooserListView(path=str(Path.home()))
            box = BoxLayout(orientation="vertical")
            box.add_widget(chooser)

            def pick(_inst):
                if chooser.selection:
                    path_f.input.text = chooser.selection[0]
                sub.dismiss()

            sub = Popup(
                title="Select SQLite database",
                content=box,
                size_hint=(0.9, 0.8),
            )
            chooser.bind(on_submit=lambda *_x: pick(None))
            box.add_widget(
                AccentButton(
                    text="Select",
                    size_hint_y=None,
                    height=dp(44),
                    on_press=pick,
                )
            )
            sub.open()

        def rebuild_fields(*_a):
            fields_host.clear_widgets()
            if db_type.text == "SQLite":
                fields_host.add_widget(path_f)
                fields_host.add_widget(
                    SecondaryButton(
                        text="Browse...",
                        size_hint_y=None,
                        height=dp(44),
                        on_press=browse_sqlite,
                    )
                )
            else:
                port_f.input.text = "5432" if db_type.text == "PostgreSQL" else "3306"
                for w in (host_f, port_f, database_f, user_f, pass_f):
                    fields_host.add_widget(w)

        db_type.bind(text=rebuild_fields)
        rebuild_fields()

        form.add_widget(SectionTitle(text="Add Database", size_hint_y=None, height=dp(28)))
        form.add_widget(MutedLabel(text="Type", size_hint_y=None, height=dp(18)))
        form.add_widget(db_type)
        form.add_widget(name_field)
        form.add_widget(fields_host)

        root.add_widget(scroll)

        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))

        popup = Popup(
            title="",
            content=root,
            size_hint=(0.92, 0.88),
            separator_height=0,
            background_color=c["BG"],
        )

        def save(*_a):
            name = name_field.text
            if not name:
                show_popup("Error", "Enter a connection name.")
                return
            try:
                cfg = {"name": name, "type": db_type.text.lower()}
                if db_type.text == "SQLite":
                    if not path_f.text:
                        show_popup("Error", "Enter database path.")
                        return
                    cfg["path"] = path_f.text
                    cfg["type"] = "sqlite"
                else:
                    if not all([host_f.text, port_f.text, database_f.text, user_f.text]):
                        show_popup("Error", "Fill all required fields.")
                        return
                    cfg.update(
                        {
                            "host": host_f.text,
                            "port": int(port_f.text),
                            "database": database_f.text,
                            "user": user_f.text,
                            "password": pass_f.text,
                        }
                    )
                    cfg["type"] = "postgresql" if db_type.text == "PostgreSQL" else "mysql"
                self.controller.add_database(cfg)
                popup.dismiss()
                on_saved()
                show_popup("Success", f"Database '{name}' added.")
            except Exception as e:
                show_popup("Error", str(e))

        btn_row.add_widget(SecondaryButton(text="Cancel", on_press=lambda *_a: popup.dismiss()))
        btn_row.add_widget(AccentButton(text="Save", on_press=save))
        root.add_widget(btn_row)

        popup.open()

    def _build_screen_contents(self):
        self._build_databases_screen()
        self._build_verify_screen()
        self._build_monitor_screen()
        self._build_logs_screen()
        self._build_settings_screen()

    def _make_card(self, **kwargs):
        return Card(app=self, **kwargs)

    def _screen_padding(self, screen):
        outer = BoxLayout(orientation="vertical", padding=(dp(24), dp(20)), spacing=dp(12))
        screen.add_widget(outer)
        return outer

    def _build_databases_screen(self):
        screen = self._screens["databases"]
        outer = self._screen_padding(screen)
        outer.add_widget(SectionTitle(text="Database Management"))

        row = BoxLayout(spacing=dp(16))
        left = self._make_card(size_hint_x=0.45)
        left.add_widget(MutedLabel(text="Configured databases", size_hint_y=None, height=dp(22)))
        db_list = SimpleList()
        left.add_widget(db_list)

        btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        btns.add_widget(AccentButton(text="Add", on_press=lambda *_a: screen.add_database()))
        btns.add_widget(
            SecondaryButton(text="Remove", on_press=lambda *_a: screen.remove_database())
        )
        btns.add_widget(
            SecondaryButton(text="Test", on_press=lambda *_a: screen.test_connection())
        )
        left.add_widget(btns)
        row.add_widget(left)

        right = self._make_card(size_hint_x=0.55)
        right.add_widget(MutedLabel(text="Connection details", size_hint_y=None, height=dp(22)))
        c = theme.colors()
        info = self._register_input(
            TextInput(
                readonly=True,
                multiline=True,
                background_color=(0, 0, 0, 0),
                foreground_color=c["TEXT"],
                hint_text="Test a connection to see tables…",
            )
        )
        right.add_widget(info)
        row.add_widget(right)

        outer.add_widget(row)
        screen.ids.db_list = db_list
        screen.ids.db_info = info

    def _build_verify_screen(self):
        screen = self._screens["verify"]
        outer = self._screen_padding(screen)
        outer.add_widget(SectionTitle(text="Verify & Restore"))

        top = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(12))
        top.add_widget(MutedLabel(text="Database", size_hint_x=None, width=dp(80)))
        c = theme.colors()
        spinner = self._register_spinner(
            ThemedSpinner(text="", values=[], size_hint_x=0.4)
        )
        spinner.bind(text=lambda *_a: screen.load_tables())
        top.add_widget(spinner)
        outer.add_widget(top)

        tables_row = BoxLayout(spacing=dp(12), size_hint_y=0.55)
        avail_card = self._make_card()
        avail_card.add_widget(
            MutedLabel(text="Available tables", size_hint_y=None, height=dp(22))
        )
        avail = TableList()
        avail_card.add_widget(avail)

        mid = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(130), spacing=dp(8))
        mid.add_widget(Widget())
        for label, handler in [
            (">> Add all", screen.add_all_tables),
            ("> Add", screen.add_tables),
            ("Remove", screen.remove_tables),
            ("Clear", screen.clear_tables),
        ]:
            mid.add_widget(SecondaryButton(text=label, on_press=lambda *_a, h=handler: h()))
        mid.add_widget(Widget())

        sel_card = self._make_card()
        sel_card.add_widget(
            MutedLabel(text="Tables to verify", size_hint_y=None, height=dp(22))
        )
        selected = SimpleList(multiselect=True)
        sel_card.add_widget(selected)

        tables_row.add_widget(avail_card)
        tables_row.add_widget(mid)
        tables_row.add_widget(sel_card)
        outer.add_widget(tables_row)

        opts = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(16))
        opts.add_widget(MutedLabel(text="Block size", size_hint_x=None, width=dp(80)))
        block_in = self._register_input(
            TextInput(
                text="100",
                multiline=False,
                size_hint_x=None,
                width=dp(80),
                input_filter="int",
                background_normal="",
                background_active="",
                background_color=c["INPUT_BG"],
                foreground_color=c["TEXT"],
            )
        )
        opts.add_widget(block_in)
        opts.add_widget(MutedLabel(text="Primary key", size_hint_x=None, width=dp(90)))
        pk_in = self._register_input(
            TextInput(
                text="id",
                multiline=False,
                size_hint_x=None,
                width=dp(120),
                background_normal="",
                background_active="",
                background_color=c["INPUT_BG"],
                foreground_color=c["TEXT"],
            )
        )
        opts.add_widget(pk_in)
        opts.add_widget(Widget())
        opts.add_widget(
            AccentButton(
                text="Start Verification",
                size_hint_x=None,
                width=dp(180),
                on_press=lambda *_a: screen.start_verification(),
            )
        )
        outer.add_widget(opts)

        prog_card = self._make_card(size_hint_y=None, height=dp(80))
        prog_card.add_widget(MutedLabel(text="Progress", size_hint_y=None, height=dp(20)))
        bar = ProgressBar(max=100, value=0)
        prog_label = MutedLabel(text="Ready", size_hint_y=None, height=dp(22))
        prog_card.add_widget(bar)
        prog_card.add_widget(prog_label)
        outer.add_widget(prog_card)

        res_card = self._make_card(size_hint_y=0.35)
        res_card.add_widget(MutedLabel(text="Results", size_hint_y=None, height=dp(20)))
        results = self._register_input(
            TextInput(
                readonly=True,
                multiline=True,
                foreground_color=c["TEXT"],
                background_color=(0, 0, 0, 0),
            )
        )
        res_card.add_widget(results)
        outer.add_widget(res_card)

        screen.ids.verify_db_spinner = spinner
        screen.ids.available_tables = avail
        screen.ids.selected_list = selected
        screen.ids.block_size = block_in
        screen.ids.primary_key = pk_in
        screen.ids.progress = bar
        screen.ids.progress_label = prog_label
        screen.ids.results = results

    def _build_monitor_screen(self):
        screen = self._screens["monitor"]
        outer = self._screen_padding(screen)
        outer.add_widget(SectionTitle(text="Auto Monitor"))

        status_card = self._make_card(size_hint_y=None, height=dp(100))
        badge = StatusBadge(status="Stopped")
        self._register_themed(badge)
        status_card.add_widget(badge)
        outer.add_widget(status_card)

        ctrl = self._make_card(size_hint_y=None, height=dp(120))
        sw_row = BoxLayout(size_hint_y=None, height=dp(44))
        sw_row.add_widget(MutedLabel(text="Enable automatic monitoring", size_hint_x=0.7))
        sw = Switch(active=False)
        sw.bind(active=screen.on_switch)
        sw_row.add_widget(sw)
        ctrl.add_widget(sw_row)

        int_row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(12))
        int_row.add_widget(
            MutedLabel(text="Check interval (seconds)", size_hint_x=None, width=dp(200))
        )
        mc = theme.colors()
        interval_in = self._register_input(
            TextInput(
                text="300",
                multiline=False,
                size_hint_x=None,
                width=dp(100),
                input_filter="int",
                background_normal="",
                background_active="",
                background_color=mc["INPUT_BG"],
                foreground_color=mc["TEXT"],
            )
        )
        int_row.add_widget(interval_in)
        int_row.add_widget(
            AccentButton(
                text="Update",
                size_hint_x=None,
                width=dp(120),
                on_press=lambda *_a: screen.update_interval(),
            )
        )
        int_row.add_widget(Widget())
        ctrl.add_widget(int_row)
        outer.add_widget(ctrl)

        tables_row = BoxLayout(spacing=dp(12), size_hint_y=1)
        left = self._make_card()
        db_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        db_row.add_widget(MutedLabel(text="Database", size_hint_x=None, width=dp(80)))
        db_spinner = self._register_spinner(ThemedSpinner(values=[]))
        db_spinner.bind(text=lambda *_a: screen.load_monitor_tables())
        db_row.add_widget(db_spinner)
        left.add_widget(db_row)
        left.add_widget(
            MutedLabel(text="Available tables", size_hint_y=None, height=dp(22))
        )
        mon_avail = TableList()
        left.add_widget(mon_avail)

        mid = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(100), spacing=dp(8))
        mid.add_widget(Widget())
        mid.add_widget(
            AccentButton(text="> Add", on_press=lambda *_a: screen.add_monitored())
        )
        mid.add_widget(
            SecondaryButton(text="Remove", on_press=lambda *_a: screen.remove_monitored())
        )
        mid.add_widget(Widget())

        right = self._make_card()
        right.add_widget(
            MutedLabel(text="Monitored tables", size_hint_y=None, height=dp(22))
        )
        mon_list = SimpleList(multiselect=True)
        right.add_widget(mon_list)

        tables_row.add_widget(left)
        tables_row.add_widget(mid)
        tables_row.add_widget(right)
        outer.add_widget(tables_row)

        screen.ids.status_badge = badge
        screen.ids.monitor_switch = sw
        screen.ids.interval_input = interval_in
        screen.ids.monitor_db_spinner = db_spinner
        screen.ids.monitor_available = mon_avail
        screen.ids.monitored_list = mon_list

    def _build_logs_screen(self):
        screen = self._screens["logs"]
        outer = self._screen_padding(screen)
        outer.add_widget(SectionTitle(text="System Logs"))
        log_card = self._make_card()
        lc = theme.colors()
        log_view = self._register_input(
            TextInput(
                readonly=True,
                multiline=True,
                foreground_color=lc["TEXT"],
                background_color=(0, 0, 0, 0),
                font_size=dp(12),
            )
        )
        log_card.add_widget(log_view)
        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        btn_row.add_widget(
            SecondaryButton(
                text="Clear",
                on_press=lambda *_a: self._clear_logs(log_view),
            )
        )
        outer.add_widget(log_card)
        outer.add_widget(btn_row)
        screen.ids.log_view = log_view

    def _build_settings_screen(self):
        screen = self._screens["settings"]
        outer = self._screen_padding(screen)
        outer.add_widget(SectionTitle(text="Settings"))

        appearance = self._make_card(size_hint_y=None, height=dp(140))
        appearance.add_widget(
            MutedLabel(text="Appearance", size_hint_y=None, height=dp(22))
        )
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(12))
        row.add_widget(
            MutedLabel(
                text="Dark mode",
                size_hint_x=0.7,
                valign="middle",
            )
        )
        theme_sw = Switch(
            active=theme.is_dark_mode(),
            size_hint_x=None,
            width=dp(70),
        )
        theme_sw.bind(active=self._on_theme_toggle)
        row.add_widget(theme_sw)
        appearance.add_widget(row)
        appearance.add_widget(
            MutedLabel(
                text="Light mode is the default. Turn on Dark mode for a dim interface.",
                size_hint_y=None,
                height=dp(36),
                font_size=dp(12),
            )
        )
        outer.add_widget(appearance)
        outer.add_widget(Widget(size_hint_y=1))
        screen.ids.theme_switch = theme_sw

    def _clear_logs(self, log_view):
        self._log_buffer.clear()
        log_view.text = ""


def run_app():
    ReBaseApp().run()
