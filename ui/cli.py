

import logging
import threading
from typing import List

from main import create_services
from ui.controller import ReBaseController

logger = logging.getLogger(__name__)


def _prompt(label: str, default: str = "") -> str:
    if default:
        s = input(f"{label} [{default}]: ").strip()
        return s if s else default
    return input(f"{label}: ").strip()


def _menu(title: str, options: List[str]) -> int:
    print(f"\n--- {title} ---")
    for i, opt in enumerate(options, start=1):
        print(f"  {i}. {opt}")
    raw = input("Choice (number): ").strip()
    try:
        n = int(raw)
        if 1 <= n <= len(options):
            return n
    except ValueError:
        pass
    return -1


def _databases_menu(ctrl: ReBaseController) -> bool:
    while True:
        dbs = ctrl.config_manager.get_databases()
        n = _menu(
            "Databases",
            [
                "List configured databases",
                "Add database",
                "Remove database",
                "Test connection",
                "Back to main menu",
            ],
        )
        if n == 5 or n < 0:
            return True
        if n == 1:
            if not dbs:
                print("(none configured)")
            else:
                for i, db in enumerate(dbs):
                    print(f"  [{i}] {db['name']}  ({db['type']})")
        elif n == 2:
            print("Types: 1=PostgreSQL  2=MySQL  3=SQLite")
            t = input("Type: ").strip()
            name = _prompt("Connection name")
            if not name:
                print("Aborted.")
                continue
            try:
                if t == "3":
                    path = _prompt("SQLite file path")
                    if not path:
                        continue
                    ctrl.add_database({"name": name, "type": "sqlite", "path": path})
                else:
                    host = _prompt("Host", "localhost")
                    port = int(_prompt("Port", "5432" if t == "1" else "3306"))
                    database = _prompt("Database name")
                    user = _prompt("User")
                    password = _prompt("Password", "")
                    if not database or not user:
                        continue
                    cfg = {
                        "name": name,
                        "host": host,
                        "port": port,
                        "database": database,
                        "user": user,
                        "password": password,
                        "type": "postgresql" if t == "1" else "mysql",
                    }
                    ctrl.add_database(cfg)
                print("Saved.")
            except Exception as e:
                print("Error:", e)
        elif n == 3:
            if not dbs:
                print("Nothing to remove.")
                continue
            for i, db in enumerate(dbs):
                print(f"  [{i}] {db['name']}")
            idx = input("Index to remove: ").strip()
            try:
                i = int(idx)
                removed = ctrl.remove_database_by_index(i)
                if removed:
                    print(f"Removed '{removed}'.")
                else:
                    print("Invalid index.")
            except ValueError:
                print("Invalid input.")
        elif n == 4:
            if not dbs:
                print("No databases.")
                continue
            for i, db in enumerate(dbs):
                print(f"  [{i}] {db['name']}")
            idx = input("Index to test: ").strip()
            try:
                i = int(idx)
                ok, msg = ctrl.test_connection(i)
                print(msg)
                if not ok:
                    print("(connection failed)")
            except ValueError:
                print("Invalid input.")


def _verify_menu(ctrl: ReBaseController) -> bool:
    names = ctrl.get_database_names()
    if not names:
        print("No databases configured. Add one in Databases first.")
        input("Press Enter...")
        return True
    print("Databases:")
    for i, n in enumerate(names):
        print(f"  [{i}] {n}")
    idx = input("Database index: ").strip()
    try:
        db_name = names[int(idx)]
    except (ValueError, IndexError):
        print("Invalid selection.")
        input("Press Enter...")
        return True
    try:
        tables = ctrl.load_tables_for_db(db_name)
    except Exception as e:
        print("Failed to load tables:", e)
        input("Press Enter...")
        return True
    if not tables:
        print("No tables found.")
        input("Press Enter...")
        return True
    for i, t in enumerate(tables):
        print(f"  [{i}] {t}")
    sel = input(
        "Table indices (comma-separated), or 'all': "
    ).strip().lower()
    if sel == "all":
        chosen = list(tables)
    else:
        chosen = []
        for part in sel.split(","):
            part = part.strip()
            if not part:
                continue
            try:
                chosen.append(tables[int(part)])
            except (ValueError, IndexError):
                print("Ignored invalid index:", part)
    if not chosen:
        print("No tables selected.")
        input("Press Enter...")
        return True
    pk = _prompt("Primary key column", "id")
    try:
        block = int(_prompt("Block size", "100"))
        if block <= 0:
            raise ValueError("block size")
    except ValueError:
        print("Invalid block size.")
        input("Press Enter...")
        return True

    done = threading.Event()
    err: List[str] = []

    def on_progress(p, msg):
        print(f"  [{p:.0f}%] {msg}")

    def on_result(text):
        print(text)

    def on_complete(title, msg):
        print(f"\n{title}: {msg}")
        done.set()

    def on_error(msg):
        err.append(msg)
        print("ERROR:", msg)
        done.set()

    print("\nRunning verification (this may take a while)...")
    ctrl.start_verification(
        db_name, chosen, pk, block, on_progress, on_result, on_complete, on_error
    )
    done.wait()
    input("Press Enter...")
    return True


def _monitor_menu(ctrl: ReBaseController) -> bool:
    while True:
        cfg = ctrl.get_monitoring_config()
        status = ctrl.get_monitor_status_text(cfg["enabled"])
        n = _menu(
            f"Auto Monitor  (status: {status})",
            [
                "Show interval & watched tables",
                "Set check interval (seconds)",
                "Enable monitoring",
                "Disable monitoring",
                "Add tables to watch",
                "Remove tables from watch",
                "Back to main menu",
            ],
        )
        if n == 7 or n < 0:
            return True
        if n == 1:
            print(f"Enabled in config: {cfg['enabled']}")
            print(f"Interval: {cfg['interval']} s")
            watched = ctrl.get_watched_display_list()
            if not watched:
                print("Watched tables: (none)")
            else:
                print("Watched tables:")
                for w in watched:
                    print(f"  - {w}")
        elif n == 2:
            try:
                interval = int(_prompt("New interval (>= 10)", str(cfg["interval"])))
            except ValueError:
                print("Invalid number.")
                continue
            ok, msg = ctrl.update_monitoring_interval(interval)
            print(msg)
        elif n == 3:
            try:
                interval = int(_prompt("Interval seconds (>= 10)", str(cfg["interval"])))
            except ValueError:
                print("Invalid.")
                continue
            ok, err = ctrl.set_monitoring_enabled(True, interval)
            print("Monitoring on." if ok else err)
        elif n == 4:
            ok, err = ctrl.set_monitoring_enabled(False, cfg["interval"])
            print("Monitoring off." if ok else err)
        elif n == 5:
            names = ctrl.get_database_names()
            if not names:
                print("No databases.")
                continue
            for i, name in enumerate(names):
                print(f"  [{i}] {name}")
            try:
                db = names[int(input("DB index: ").strip())]
            except (ValueError, IndexError):
                print("Invalid.")
                continue
            try:
                tbls = ctrl.load_tables_for_db(db)
            except Exception as e:
                print(e)
                continue
            for i, t in enumerate(tbls):
                print(f"  [{i}] {t}")
            sel = input("Comma-separated table indices: ").strip()
            add_list = []
            for p in sel.split(","):
                p = p.strip()
                if not p:
                    continue
                try:
                    add_list.append(tbls[int(p)])
                except (ValueError, IndexError):
                    pass
            if add_list:
                ctrl.add_watched_tables(db, add_list)
                print(f"Added {len(add_list)} table(s).")
        elif n == 6:
            w = ctrl.get_watched_display_list()
            if not w:
                print("Nothing watched.")
                continue
            for i, line in enumerate(w):
                print(f"  [{i}] {line}")
            sel = input("Comma-separated indices to remove: ").strip()
            to_remove = []
            for p in sel.split(","):
                p = p.strip()
                if not p:
                    continue
                try:
                    to_remove.append(w[int(p)])
                except (ValueError, IndexError):
                    pass
            if to_remove:
                ctrl.remove_watched_tables(to_remove)
                print(f"Removed {len(to_remove)} entry/entries.")


def run_cli():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    print("reBase — CLI mode (Ctrl+C to force quit)\n")

    services = create_services()

    def schedule_ui(callback, *args):
        callback(*args)

    ctrl = ReBaseController(services, schedule_ui)

    if ctrl.get_monitoring_config()["enabled"]:
        ctrl.auto_monitor.start()
        print("Auto-monitoring was enabled in config; worker started.\n")

    try:
        while True:
            n = _menu(
                "Main menu",
                [
                    "Databases",
                    "Verify & restore",
                    "Auto monitor",
                    "Quit",
                ],
            )
            if n == 4 or n < 0:
                break
            if n == 1:
                _databases_menu(ctrl)
            elif n == 2:
                _verify_menu(ctrl)
            elif n == 3:
                _monitor_menu(ctrl)
    finally:
        ctrl.shutdown()
        print("Goodbye.")


if __name__ == "__main__":
    run_cli()
