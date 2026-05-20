

import logging
import threading
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


class ReBaseController:
    """Handles databases, verification, monitoring, and connections."""

    def __init__(self, services: Dict, schedule_ui: Callable):
        self.config_manager = services["config_manager"]
        self.db_manager = services["db_manager"]
        self.storage_manager = services["storage_manager"]
        self.restore_manager = services["restore_manager"]
        self.auto_monitor = services["auto_monitor"]
        self.connect_database = services["connect_database"]
        self._schedule_ui = schedule_ui

        self.monitor_enabled = self.config_manager.get_monitoring_config()["enabled"]
        self._monitor_poll_active = False

    def get_database_display_list(self) -> List[str]:
        return [f"{db['name']} ({db['type']})" for db in self.config_manager.get_databases()]

    def get_database_names(self) -> List[str]:
        return [db["name"] for db in self.config_manager.get_databases()]

    def get_database_by_index(self, index: int) -> Optional[Dict]:
        databases = self.config_manager.get_databases()
        if 0 <= index < len(databases):
            return databases[index]
        return None

    def add_database(self, db_config: Dict) -> None:
        self.config_manager.add_database(db_config)

    def remove_database_by_index(self, index: int) -> Optional[str]:
        db = self.get_database_by_index(index)
        if db:
            self.config_manager.remove_database(db["name"])
            return db["name"]
        return None

    def test_connection(self, index: int):
        db_config = self.get_database_by_index(index)
        if not db_config:
            return False, "Invalid selection"
        try:
            self.connect_database(db_config)
            tables = self.db_manager.get_tables(db_config["name"])
            info = (
                f"Database: {db_config['name']}\n"
                f"Type: {db_config['type']}\n"
                f"Status: Connected\n\n"
                f"Tables ({len(tables)}):\n"
            )
            info += "\n".join(f"  • {t}" for t in tables)
            return True, info
        except Exception as e:
            return False, str(e)

    def load_tables_for_db(self, db_name: str) -> List[str]:
        databases = self.config_manager.get_databases()
        db_config = next((db for db in databases if db["name"] == db_name), None)
        if not db_config:
            return []
        if db_name not in self.db_manager.connections:
            self.connect_database(db_config)
        tables = self.db_manager.get_tables(db_name)
        return sorted(tables)

    def start_verification(
        self,
        db_name: str,
        tables: List[str],
        primary_key: str,
        block_size: int,
        on_progress: Callable[[float, str], None],
        on_result: Callable[[str], None],
        on_complete: Callable[[str, str], None],
        on_error: Callable[[str], None],
    ):
        def run():
            try:
                metadata = self.storage_manager.load_block_metadata(
                    db_name, tables[0] if tables else ""
                )
                is_initial = len(metadata) == 0
                total_stats = {
                    "total": 0,
                    "verified": 0,
                    "corrupted": 0,
                    "restored": 0,
                    "failed": 0,
                    "initialized": 0,
                }

                for i, table in enumerate(tables):
                    progress = (i / len(tables)) * 100
                    self._schedule_ui(on_progress, progress, f"Processing table: {table}")

                    stats = self.restore_manager.verify_and_restore(
                        db_name,
                        table,
                        primary_key,
                        block_size,
                        progress_callback=lambda p, msg: self._schedule_ui(
                            on_progress, progress + (p / len(tables)), msg
                        ),
                        is_initial_setup=is_initial,
                    )

                    for key in total_stats:
                        if key in stats:
                            total_stats[key] += stats[key]

                    block = (
                        f"\n{'=' * 50}\nTable: {table}\n"
                        f"  Total rows:  {stats['total']}\n"
                    )
                    if stats.get("initialized", 0) > 0:
                        block += f"  Initialized: {stats['initialized']}\n"
                    block += f"  Verified:    {stats['verified']}\n"
                    if stats["corrupted"] > 0:
                        block += (
                            f"  Corrupted:   {stats['corrupted']}\n"
                            f"  Restored:    {stats['restored']}\n"
                        )
                        if stats["failed"] > 0:
                            block += f"  Failed:      {stats['failed']}\n"
                    self._schedule_ui(on_result, block)

                summary = (
                    f"\n{'=' * 50}\nTOTAL RESULTS\n{'=' * 50}\n"
                    f"Total rows:  {total_stats['total']}\n"
                )
                if total_stats["initialized"] > 0:
                    summary += f"Initialized: {total_stats['initialized']}\n"
                summary += f"Verified:    {total_stats['verified']}\n"
                if total_stats["corrupted"] > 0:
                    summary += (
                        f"Corrupted:   {total_stats['corrupted']}\n"
                        f"Restored:    {total_stats['restored']}\n"
                    )

                self._schedule_ui(on_progress, 100, "Verification complete!")

                if is_initial:
                    title = "Initial Setup Complete"
                    msg = (
                        f"Initialized checksums for {total_stats['initialized']} rows.\n"
                        f"All {total_stats['total']} rows are now protected."
                    )
                elif total_stats["corrupted"] > 0:
                    title = "Verification Complete"
                    msg = f"Restored {total_stats['restored']} corrupted row(s)."
                else:
                    title = "Verification Complete"
                    msg = f"All {total_stats['total']} rows verified — no corruption found."

                self._schedule_ui(on_complete, title, msg)

            except Exception as e:
                self._schedule_ui(on_progress, 0, "Error occurred")
                self._schedule_ui(on_error, str(e))

        threading.Thread(target=run, daemon=True).start()

    def get_monitoring_config(self) -> Dict:
        return self.config_manager.get_monitoring_config()

    def get_monitor_status_text(self, ui_enabled: bool) -> str:
        active = self.auto_monitor.running
        busy = self.auto_monitor.is_busy()
        if not ui_enabled and busy:
            return "Stopping..."
        if ui_enabled and (active or busy):
            return "Running"
        return "Stopped"

    def set_monitoring_enabled(self, enabled: bool, interval: int):
        if enabled and interval < 10:
            return False, "Interval must be at least 10 seconds"
        if enabled:
            self.config_manager.set_monitoring_interval(interval)
        self.config_manager.set_monitoring_enabled(enabled)
        self.monitor_enabled = enabled
        if enabled:
            self.auto_monitor.start()
            logger.info("Automatic monitoring enabled")
        else:
            self.auto_monitor.stop()
            logger.info("Automatic monitoring disabled")
        return True, ""

    def update_monitoring_interval(self, interval: int):
        if interval < 10:
            return False, "Interval must be at least 10 seconds"
        self.config_manager.set_monitoring_interval(interval)
        return True, f"Interval updated to {interval} seconds"

    def add_watched_tables(self, db_name: str, tables: List[str]):
        for table in tables:
            self.config_manager.add_watched_table(db_name, table)

    def remove_watched_tables(self, items: List[str]):
        for item in items:
            if "." in item:
                db_name, table = item.split(".", 1)
                self.config_manager.remove_watched_table(db_name, table)

    def get_watched_display_list(self) -> List[str]:
        watched = self.config_manager.get_monitoring_config()["watched_tables"]
        return [f"{e['db_name']}.{e['table']}" for e in watched]

    def is_busy(self) -> bool:
        return self.auto_monitor.is_busy()

    def needs_monitor_status_poll(self, ui_enabled: bool) -> bool:
        return not ui_enabled and self.auto_monitor.is_busy()

    def shutdown(self):
        if self.auto_monitor.running or self.auto_monitor.is_busy():
            self.auto_monitor.shutdown()
        self.db_manager.close_all()
