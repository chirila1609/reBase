import copy
import hashlib
import json
import logging
import os
import pickle
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any, Callable
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import threading

from cryptography.fernet import Fernet
from reedsolo import RSCodec
import psycopg2
import mysql.connector
import sqlite3



logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ConfigManager:


    def __init__(self, config_dir: str = './config'):

        self.config_dir = Path(config_dir)
        self.config_dir.mkdir(parents=True, exist_ok=True)

        self.key_file = self.config_dir / 'config.key'
        self.config_file = self.config_dir / 'databases.enc'



        if self.key_file.exists():
            with open(self.key_file, 'rb') as f:
                key = f.read()
        else:
            key = Fernet.generate_key()
            with open(self.key_file, 'wb') as f:
                f.write(key)
            logger.info(f"Generated new config encryption key")

        self.fernet = Fernet(key)
        self.config = self.load_config()

    def load_config(self) -> Dict:

        if not self.config_file.exists():
            return {
                'databases': [],
                'last_used': None,
                'monitoring': {
                    'enabled': False,
                    'interval': 300,
                    'watched_tables': []
                }
            }

        try:
            with open(self.config_file, 'rb') as f:
                encrypted = f.read()

            decrypted = self.fernet.decrypt(encrypted)
            config = json.loads(decrypted.decode('utf-8'))


            if 'monitoring' not in config:
                config['monitoring'] = {
                    'enabled': False,
                    'interval': 300,
                    'watched_tables': []
                }

            logger.info("Loaded configuration")
            return config
        except Exception as e:
            logger.error(f"Error loading config: {e}")
            return {
                'databases': [],
                'last_used': None,
                'monitoring': {
                    'enabled': False,
                    'interval': 300,
                    'watched_tables': []
                }
            }

    def save_config(self):

        try:
            data = json.dumps(self.config, indent=2).encode('utf-8')
            encrypted = self.fernet.encrypt(data)

            with open(self.config_file, 'wb') as f:
                f.write(encrypted)

            logger.info("Saved configuration")
        except Exception as e:
            logger.error(f"Error saving config: {e}")

    def add_database(self, db_config: Dict):


        for i, db in enumerate(self.config['databases']):
            if db['name'] == db_config['name']:
                self.config['databases'][i] = db_config
                self.save_config()
                return

        self.config['databases'].append(db_config)
        self.save_config()

    def remove_database(self, name: str):

        self.config['databases'] = [
            db for db in self.config['databases'] if db['name'] != name
        ]
        self.save_config()

    def get_databases(self) -> List[Dict]:

        return self.config['databases']

    def add_watched_table(self, db_name: str, table: str, primary_key: str = 'id', block_size: int = 100):

        watch_entry = {
            'db_name': db_name,
            'table': table,
            'primary_key': primary_key,
            'block_size': block_size
        }


        for entry in self.config['monitoring']['watched_tables']:
            if entry['db_name'] == db_name and entry['table'] == table:
                return

        self.config['monitoring']['watched_tables'].append(watch_entry)
        self.save_config()

    def remove_watched_table(self, db_name: str, table: str):

        self.config['monitoring']['watched_tables'] = [
            entry for entry in self.config['monitoring']['watched_tables']
            if not (entry['db_name'] == db_name and entry['table'] == table)
        ]
        self.save_config()

    def set_monitoring_enabled(self, enabled: bool):

        self.config['monitoring']['enabled'] = enabled
        self.save_config()

    def set_monitoring_interval(self, interval: int):

        self.config['monitoring']['interval'] = interval
        self.save_config()

    def get_monitoring_config(self) -> Dict:

        monitoring = self.config['monitoring']
        return {
            'enabled': monitoring['enabled'],
            'interval': monitoring['interval'],
            'watched_tables': copy.deepcopy(monitoring['watched_tables']),
        }


class DatabaseManager:

    def __init__(self):

        self.connections: Dict[str, Any] = {}
        self._lock = threading.RLock()
        logger.info("DatabaseManager initialized")

    def add_postgres_connection(self, name: str, host: str, port: int,
                                database: str, user: str, password: str):

        try:
            conn = psycopg2.connect(
                host=host,
                port=port,
                database=database,
                user=user,
                password=password
            )
            with self._lock:
                self.connections[name] = {
                    'type': 'postgres',
                    'connection': conn
                }
            logger.info(f"Connected to PostgreSQL database: {name}")
        except Exception as e:
            logger.error(f"Failed to connect to PostgreSQL {name}: {e}")
            raise

    def add_mysql_connection(self, name: str, host: str, port: int,
                            database: str, user: str, password: str):

        try:
            conn = mysql.connector.connect(
                host=host,
                port=port,
                database=database,
                user=user,
                password=password
            )
            with self._lock:
                self.connections[name] = {
                    'type': 'mysql',
                    'connection': conn
                }
            logger.info(f"Connected to MySQL database: {name}")
        except Exception as e:
            logger.error(f"Failed to connect to MySQL {name}: {e}")
            raise

    def add_sqlite_connection(self, name: str, db_path: str):

        try:
            conn = sqlite3.connect(db_path, check_same_thread=False)
            with self._lock:
                self.connections[name] = {
                    'type': 'sqlite',
                    'connection': conn
                }
            logger.info(f"Connected to SQLite database: {name}")
        except Exception as e:
            logger.error(f"Failed to connect to SQLite {name}: {e}")
            raise

    def get_tables(self, db_name: str) -> List[str]:

        with self._lock:
            if db_name not in self.connections:
                raise ValueError(f"Database {db_name} not connected")

            db_info = self.connections[db_name]
            conn = db_info['connection']

        try:
            cursor = conn.cursor()

            if db_info['type'] == 'postgres':
                cursor.execute("""
                    SELECT tablename FROM pg_tables 
                    WHERE schemaname = 'public'
                """)
            elif db_info['type'] == 'mysql':
                cursor.execute("SHOW TABLES")
            else:
                cursor.execute("""
                    SELECT name FROM sqlite_master 
                    WHERE type='table'
                """)

            tables = [row[0] for row in cursor.fetchall()]
            cursor.close()
            return tables

        except Exception as e:
            logger.error(f"Error getting tables from {db_name}: {e}")
            raise

    def get_rows(self, db_name: str, table: str,
                 primary_key: str = 'id') -> List[Dict]:

        with self._lock:
            if db_name not in self.connections:
                raise ValueError(f"Database {db_name} not connected")

            db_info = self.connections[db_name]
            conn = db_info['connection']

        try:
            cursor = conn.cursor()
            query = f"SELECT * FROM {table}"
            cursor.execute(query)


            columns = [desc[0] for desc in cursor.description]


            rows = []
            for row in cursor.fetchall():
                row_dict = dict(zip(columns, row))
                rows.append(row_dict)

            cursor.close()
            logger.info(f"Retrieved {len(rows)} rows from {db_name}.{table}")
            return rows

        except Exception as e:
            logger.error(f"Error retrieving rows from {db_name}.{table}: {e}")
            raise

    def update_row(self, db_name: str, table: str, primary_key: str,
                   row_id: Any, updates: Dict):

        with self._lock:
            if db_name not in self.connections:
                raise ValueError(f"Database {db_name} not connected")

            db_info = self.connections[db_name]
            conn = db_info['connection']

        try:
            cursor = conn.cursor()


            if db_info['type'] == 'mysql':
                set_clause = ", ".join([f"{col} = %s" for col in updates.keys()])
                query = f"UPDATE {table} SET {set_clause} WHERE {primary_key} = %s"
            elif db_info['type'] == 'postgres':

                set_clause = ", ".join([f"{col} = %s" for col in updates.keys()])
                query = f"UPDATE {table} SET {set_clause} WHERE {primary_key} = %s"
            else:

                set_clause = ", ".join([f"{col} = ?" for col in updates.keys()])
                query = f"UPDATE {table} SET {set_clause} WHERE {primary_key} = ?"


            values = list(updates.values()) + [row_id]


            if 'row_checksum' in updates and db_info['type'] in ['mysql', 'postgres']:
                checksum_value = updates['row_checksum']
                if isinstance(checksum_value, str) and len(checksum_value) == 64:

                    idx = list(updates.keys()).index('row_checksum')
                    values[idx] = bytes.fromhex(checksum_value)

            cursor.execute(query, values)
            conn.commit()
            cursor.close()

            logger.info(f"Updated row {row_id} in {db_name}.{table}")
            logger.debug(f"  Updates: {updates}")

        except Exception as e:
            logger.error(f"Error updating row in {db_name}.{table}: {e}")
            logger.error(f"  Query: {query}")
            logger.error(f"  Values: {values}")
            conn.rollback()
            raise

    def close_all(self):

        with self._lock:
            connections = list(self.connections.items())
            self.connections.clear()

        for name, db_info in connections:
            try:
                db_info['connection'].close()
                logger.info(f"Closed connection to {name}")
            except Exception as e:
                logger.error(f"Error closing connection to {name}: {e}")


class ChecksumManager:

    @staticmethod
    def compute_checksum(row_data: Dict, exclude_columns: List[str] = None) -> str:

        if exclude_columns is None:
            exclude_columns = ['row_checksum', 'last_verified']


        filtered_data = {k: v for k, v in sorted(row_data.items())
                        if k not in exclude_columns}


        data_str = json.dumps(filtered_data, sort_keys=True, default=str)


        checksum = hashlib.sha256(data_str.encode('utf-8')).hexdigest()
        return checksum

    @staticmethod
    def verify_checksum(row_data: Dict, expected_checksum: str,
                       exclude_columns: List[str] = None) -> bool:

        computed = ChecksumManager.compute_checksum(row_data, exclude_columns)
        match = computed == expected_checksum

        if not match:
            logger.warning(f"Checksum mismatch! Expected: {expected_checksum}, "
                         f"Computed: {computed}")

        return match


class FileStorageManager:


    def __init__(self, storage_dir: str = './integrity_data',
                 encryption_key: bytes = None):

        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)


        if encryption_key is None:
            key_file = self.storage_dir / 'encryption.key'
            if key_file.exists():
                with open(key_file, 'rb') as f:
                    encryption_key = f.read()
            else:
                encryption_key = Fernet.generate_key()
                with open(key_file, 'wb') as f:
                    f.write(encryption_key)
                logger.info(f"Generated new encryption key: {key_file}")

        self.fernet = Fernet(encryption_key)
        logger.info("FileStorageManager initialized")

    def save_block_metadata(self, db_name: str, table: str,
                           metadata: List[Dict]):

        filename = self.storage_dir / f"{db_name}_{table}_metadata.enc"


        data = pickle.dumps(metadata)
        encrypted = self.fernet.encrypt(data)

        with open(filename, 'wb') as f:
            f.write(encrypted)

        logger.info(f"Saved {len(metadata)} metadata entries to {filename}")

    def load_block_metadata(self, db_name: str, table: str) -> List[Dict]:

        filename = self.storage_dir / f"{db_name}_{table}_metadata.enc"

        if not filename.exists():
            logger.info(f"No metadata file found for {db_name}.{table}")
            return []

        try:
            with open(filename, 'rb') as f:
                encrypted = f.read()


            data = self.fernet.decrypt(encrypted)
            metadata = pickle.loads(data)

            logger.info(f"Loaded {len(metadata)} metadata entries from {filename}")
            return metadata

        except Exception as e:
            logger.error(f"Error loading metadata from {filename}: {e}")
            return []


class ParityManager:


    def __init__(self, storage_manager: FileStorageManager,
                 parity_symbols: int = 10):

        self.storage_manager = storage_manager
        self.parity_symbols = parity_symbols
        self.rs = RSCodec(parity_symbols)
        logger.info(f"ParityManager initialized with {parity_symbols} parity symbols")

    def generate_parity_block(self, rows: List[Dict], block_id: str) -> bytes:


        data = pickle.dumps(rows)


        chunk_size = 223
        chunks = [data[i:i+chunk_size] for i in range(0, len(data), chunk_size)]

        encoded_chunks = []
        for chunk in chunks:
            encoded = self.rs.encode(chunk)
            encoded_chunks.append(encoded)

        parity_data = b''.join(encoded_chunks)
        logger.info(f"Generated RS parity block {block_id} "
                   f"({len(data)} -> {len(parity_data)} bytes)")

        return parity_data

    def save_parity_block(self, db_name: str, table: str,
                         block_id: str, parity_data: bytes):

        filename = (self.storage_manager.storage_dir /
                   f"{db_name}_{table}_parity_{block_id}.enc")


        encrypted = self.storage_manager.fernet.encrypt(parity_data)
        with open(filename, 'wb') as f:
            f.write(encrypted)

        logger.info(f"Saved parity block {block_id} to {filename}")

    def load_parity_block(self, db_name: str, table: str,
                         block_id: str) -> Optional[bytes]:

        filename = (self.storage_manager.storage_dir /
                   f"{db_name}_{table}_parity_{block_id}.enc")

        if not filename.exists():
            logger.warning(f"Parity block {block_id} not found")
            return None

        try:
            with open(filename, 'rb') as f:
                encrypted = f.read()

            parity_data = self.storage_manager.fernet.decrypt(encrypted)
            logger.info(f"Loaded parity block {block_id}")
            return parity_data

        except Exception as e:
            logger.error(f"Error loading parity block {block_id}: {e}")
            return None

    def decode_parity_block(self, parity_data: bytes) -> List[Dict]:

        try:

            chunk_size = 233
            chunks = [parity_data[i:i+chunk_size]
                     for i in range(0, len(parity_data), chunk_size)]

            decoded_chunks = []
            for chunk in chunks:
                try:
                    decoded = self.rs.decode(chunk)[0]
                    decoded_chunks.append(decoded)
                except Exception as e:
                    logger.error(f"Error decoding chunk: {e}")

                    decoded_chunks.append(chunk[:223])

            data = b''.join(decoded_chunks)
            rows = pickle.loads(data)
            logger.info(f"Decoded parity block to {len(rows)} rows")
            return rows

        except Exception as e:
            logger.error(f"Error decoding parity block: {e}")
            return []


class RestoreManager:


    def __init__(self, db_manager: DatabaseManager,
                 checksum_manager: ChecksumManager,
                 storage_manager: FileStorageManager,
                 parity_manager: ParityManager):

        self.db_manager = db_manager
        self.checksum_manager = checksum_manager
        self.storage_manager = storage_manager
        self.parity_manager = parity_manager
        logger.info("RestoreManager initialized")

    def verify_and_restore(self, db_name: str, table: str,
                          primary_key: str = 'id',
                          block_size: int = 100,
                          progress_callback=None,
                          is_initial_setup: bool = False) -> Dict[str, int]:

        stats = {
            'total': 0,
            'verified': 0,
            'corrupted': 0,
            'restored': 0,
            'failed': 0,
            'initialized': 0
        }

        logger.info(f"Starting verification of {db_name}.{table}")


        rows = self.db_manager.get_rows(db_name, table, primary_key)
        stats['total'] = len(rows)


        has_any_checksum = any(
            row.get('row_checksum') is not None
            for row in rows
        )


        if not has_any_checksum and not is_initial_setup:
            is_initial_setup = True
            logger.info(f"No checksums found in {db_name}.{table} - treating as initial setup")


        metadata = self.storage_manager.load_block_metadata(db_name, table)
        metadata_map = {m['row_id']: m for m in metadata}


        blocks = [rows[i:i+block_size]
                 for i in range(0, len(rows), block_size)]

        new_metadata = []

        for block_idx, block in enumerate(blocks):
            block_id = f"block_{block_idx}"
            corrupted_rows = []
            valid_rows = []

            if progress_callback:
                progress = (block_idx + 1) / len(blocks) * 100
                progress_callback(progress, f"Verifying {block_id}...")


            has_parity = self.parity_manager.load_parity_block(
                db_name, table, block_id
            ) is not None


            for row in block:
                row_id = row.get(primary_key)


                if 'row_checksum' not in row or row['row_checksum'] is None:

                    checksum = self.checksum_manager.compute_checksum(row)


                    self.db_manager.update_row(
                        db_name, table, primary_key, row_id,
                        {'row_checksum': checksum}
                    )

                    row['row_checksum'] = checksum

                    if is_initial_setup:
                        logger.info(f"Row {row_id}: Initialized checksum")
                        stats['initialized'] += 1
                    else:
                        logger.info(f"Row {row_id}: Added missing checksum")
                        stats['verified'] += 1

                    valid_rows.append(row)

                else:

                    stored_checksum = row['row_checksum']


                    if isinstance(stored_checksum, bytes):
                        stored_checksum = stored_checksum.hex()


                    computed_checksum = self.checksum_manager.compute_checksum(row)

                    if computed_checksum == stored_checksum:
                        stats['verified'] += 1
                        valid_rows.append(row)
                        logger.debug(f"Row {row_id}: Checksum valid")
                    else:
                        stats['corrupted'] += 1
                        corrupted_rows.append((row, stored_checksum))
                        logger.error(f"Row {row_id}: CORRUPTION DETECTED! "
                                   f"Expected: {stored_checksum}, Got: {computed_checksum}")


            if corrupted_rows and has_parity:
                logger.info(f"Attempting to restore {len(corrupted_rows)} "
                           f"corrupted rows in {block_id}")

                restored_rows = self._restore_from_parity(
                    db_name, table, block_id, corrupted_rows, primary_key
                )

                stats['restored'] += len(restored_rows)
                stats['failed'] += len(corrupted_rows) - len(restored_rows)


                valid_rows.extend(restored_rows)
            elif corrupted_rows:

                logger.error(f"Cannot restore {len(corrupted_rows)} rows - no parity block available")
                stats['failed'] += len(corrupted_rows)

                valid_rows.extend([row for row, _ in corrupted_rows])


            if valid_rows:
                parity_data = self.parity_manager.generate_parity_block(
                    valid_rows, block_id
                )
                self.parity_manager.save_parity_block(
                    db_name, table, block_id, parity_data
                )


            for row in valid_rows:
                row_id = row.get(primary_key)
                checksum = row.get('row_checksum')


                if isinstance(checksum, bytes):
                    checksum = checksum.hex()

                new_metadata.append({
                    'row_id': row_id,
                    'block_id': block_id,
                    'checksum': checksum,
                    'last_verified': datetime.now().isoformat()
                })


        self.storage_manager.save_block_metadata(db_name, table, new_metadata)


        logger.info(f"Verification complete for {db_name}.{table}")
        if is_initial_setup:
            logger.info(f"Initial setup: {stats['initialized']} rows initialized")
        logger.info(f"Total: {stats['total']}, Verified: {stats['verified']}, "
                   f"Corrupted: {stats['corrupted']}, Restored: {stats['restored']}, "
                   f"Failed: {stats['failed']}")

        return stats

    def _restore_from_parity(self, db_name: str, table: str,
                            block_id: str, corrupted_rows: List[Tuple[Dict, str]],
                            primary_key: str) -> List[Dict]:

        parity_data = self.parity_manager.load_parity_block(
            db_name, table, block_id
        )

        if parity_data is None:
            logger.error(f"Cannot restore: parity block {block_id} not found")
            return []


        try:
            original_rows = self.parity_manager.decode_parity_block(parity_data)
            original_map = {row[primary_key]: row for row in original_rows}

            restored_rows = []

            for corrupted_row, expected_checksum in corrupted_rows:
                row_id = corrupted_row[primary_key]

                if row_id in original_map:
                    original_row = original_map[row_id]


                    original_checksum = original_row.get('row_checksum')


                    if isinstance(original_checksum, bytes):
                        original_checksum = original_checksum.hex()

                    if original_checksum == expected_checksum:

                        updates = {k: v for k, v in original_row.items()
                                 if k != primary_key}


                        self.db_manager.update_row(
                            db_name, table, primary_key, row_id, updates
                        )

                        logger.info(f"Row {row_id}: RESTORED from parity block")
                        logger.info(f"  Restored data: {updates}")

                        restored_rows.append(original_row)
                    else:
                        logger.error(f"Row {row_id}: Parity checksum mismatch! "
                                   f"Parity: {original_checksum}, Expected: {expected_checksum}")
                else:
                    logger.error(f"Row {row_id}: Not found in parity block")

            return restored_rows

        except Exception as e:
            logger.error(f"Error restoring from parity: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return []


class AutoMonitor:


    def __init__(
        self,
        config_manager: ConfigManager,
        restore_manager: 'RestoreManager',
        db_manager: DatabaseManager,
        connect_db: Callable[[Dict], None],
    ):

        self.config_manager = config_manager
        self.restore_manager = restore_manager
        self.db_manager = db_manager
        self.connect_db = connect_db
        self._active = False
        self._busy = False
        self._wake = threading.Event()
        self._shutdown = threading.Event()
        self.running = False
        self.thread = threading.Thread(
            target=self._loop,
            name="AutoMonitor",
            daemon=True,
        )
        self.thread.start()
        logger.info("AutoMonitor initialized")

    def is_busy(self) -> bool:

        return self._busy

    def is_thread_alive(self) -> bool:

        return self.thread.is_alive()

    def start(self):

        self._active = True
        self.running = True
        self._wake.set()
        logger.info("AutoMonitor started")

    def stop(self):

        self._active = False
        self.running = False
        self._wake.set()
        logger.info("AutoMonitor stop requested")

    def shutdown(self):

        self.stop()
        self._shutdown.set()
        self._wake.set()
        if self.thread.is_alive():
            self.thread.join(timeout=30)

    def _interruptible_sleep(self, seconds: int):

        for _ in range(max(1, seconds)):
            if self._shutdown.is_set() or not self._active:
                return
            self._wake.wait(timeout=1)
            self._wake.clear()

    def _ensure_db_connections(self, watched_tables: List[Dict]):

        databases = {db['name']: db for db in self.config_manager.get_databases()}
        needed = {entry['db_name'] for entry in watched_tables}

        for db_name in needed:
            if db_name in self.db_manager.connections:
                continue
            db_config = databases.get(db_name)
            if not db_config:
                logger.warning(f"Auto-monitor: database '{db_name}' not in configuration")
                continue
            try:
                self.connect_db(db_config)
                logger.info(f"Auto-monitor: connected to database '{db_name}'")
            except Exception as e:
                logger.error(f"Auto-monitor: failed to connect to '{db_name}': {e}")

    def _loop(self):

        while not self._shutdown.is_set():
            if not self._active:
                self._wake.wait(timeout=1)
                self._wake.clear()
                continue

            try:
                config = self.config_manager.get_monitoring_config()

                if not config['enabled']:
                    self._interruptible_sleep(1)
                    continue

                watched_tables = config['watched_tables']
                interval = config['interval']

                if not watched_tables:
                    self._interruptible_sleep(1)
                    continue

                self._ensure_db_connections(watched_tables)

                if not self._active:
                    continue

                self._busy = True
                try:
                    logger.info(
                        f"Running automatic verification on {len(watched_tables)} tables"
                    )

                    for watch_entry in watched_tables:
                        if not self._active:
                            break

                        try:
                            db_name = watch_entry['db_name']
                            table = watch_entry['table']
                            primary_key = watch_entry.get('primary_key', 'id')
                            block_size = watch_entry.get('block_size', 100)

                            if db_name not in self.db_manager.connections:
                                logger.warning(
                                    f"Auto-monitor: skipping {db_name}.{table} (not connected)"
                                )
                                continue

                            logger.info(f"Auto-verifying {db_name}.{table}")

                            stats = self.restore_manager.verify_and_restore(
                                db_name, table, primary_key, block_size
                            )

                            if not self._active:
                                break

                            if stats['corrupted'] > 0:
                                logger.warning(
                                    f"Auto-monitor detected {stats['corrupted']} corrupted rows "
                                    f"in {db_name}.{table}"
                                )
                                logger.info(
                                    f"  Restored: {stats['restored']}, "
                                    f"Failed: {stats['failed']}"
                                )
                            else:
                                logger.info(
                                    f"Auto-monitor: {db_name}.{table} - "
                                    f"All {stats['total']} rows verified OK"
                                )

                        except Exception as e:
                            logger.error(f"Error during auto-verification: {e}")
                finally:
                    self._busy = False

                if not self._active:
                    continue

                logger.info(f"Auto-monitor: Next check in {interval} seconds")
                self._interruptible_sleep(interval)

            except Exception as e:
                logger.error(f"Error in monitor loop: {e}")
                self._busy = False
                self._interruptible_sleep(10)


class IntegritySystemGUI:


    def __init__(self, root):

        self.root = root
        self.root.title("reBase")
        self.root.geometry("1000x700")


        self.config_manager = ConfigManager()
        self.db_manager = DatabaseManager()
        self.checksum_manager = ChecksumManager()
        self.storage_manager = FileStorageManager()
        self.parity_manager = ParityManager(self.storage_manager)
        self.restore_manager = RestoreManager(
            self.db_manager, self.checksum_manager,
            self.storage_manager, self.parity_manager
        )


        self.auto_monitor = AutoMonitor(
            self.config_manager,
            self.restore_manager,
            self.db_manager,
            self._connect_database,
        )


        self._monitor_status_poll_id = None

        self.setup_gui()

        if self.config_manager.get_monitoring_config()['enabled']:
            self.auto_monitor.start()
        self.root.after(100, self.update_monitor_status)
        self.load_databases()


        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def setup_gui(self):

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill='both', expand=True, padx=5, pady=5)


        self.db_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.db_frame, text="Database Management")
        self.setup_database_tab()


        self.verify_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.verify_frame, text="Verify & Restore")
        self.setup_verification_tab()


        self.log_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.log_frame, text="Logs")
        self.setup_log_tab()


        self.monitor_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.monitor_frame, text="Auto Monitor")
        self.setup_monitor_tab()

    def setup_database_tab(self):


        left_panel = ttk.Frame(self.db_frame)
        left_panel.pack(side='left', fill='both', expand=True, padx=5, pady=5)

        ttk.Label(left_panel, text="Configured Databases",
                 font=('Arial', 12, 'bold')).pack(pady=5)


        list_frame = ttk.Frame(left_panel)
        list_frame.pack(fill='both', expand=True)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side='right', fill='y')

        self.db_listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set)
        self.db_listbox.pack(side='left', fill='both', expand=True)
        scrollbar.config(command=self.db_listbox.yview)


        btn_frame = ttk.Frame(left_panel)
        btn_frame.pack(fill='x', pady=5)

        ttk.Button(btn_frame, text="Add Database",
                  command=self.show_add_database_dialog).pack(side='left', padx=2)
        ttk.Button(btn_frame, text="Remove Selected",
                  command=self.remove_selected_database).pack(side='left', padx=2)
        ttk.Button(btn_frame, text="Test Connection",
                  command=self.test_connection).pack(side='left', padx=2)


        right_panel = ttk.Frame(self.db_frame)
        right_panel.pack(side='right', fill='both', expand=True, padx=5, pady=5)

        ttk.Label(right_panel, text="Database Information",
                 font=('Arial', 12, 'bold')).pack(pady=5)

        self.db_info_text = scrolledtext.ScrolledText(
            right_panel, height=20, width=50, state='disabled'
        )
        self.db_info_text.pack(fill='both', expand=True)

    def setup_verification_tab(self):

        top_panel = ttk.Frame(self.verify_frame)
        top_panel.pack(fill='x', padx=5, pady=5)

        ttk.Label(top_panel, text="Select Database:").grid(row=0, column=0, sticky='w', pady=5)
        self.verify_db_combo = ttk.Combobox(top_panel, state='readonly', width=30)
        self.verify_db_combo.grid(row=0, column=1, padx=5)
        self.verify_db_combo.bind('<<ComboboxSelected>>', self.on_verify_db_selected)

        ttk.Label(top_panel, text="Select Tables:").grid(row=1, column=0, sticky='w', pady=5)


        table_frame = ttk.Frame(self.verify_frame)
        table_frame.pack(fill='both', expand=True, padx=5, pady=5)


        left_table_frame = ttk.LabelFrame(table_frame, text="Available Tables")
        left_table_frame.pack(side='left', fill='both', expand=True, padx=5)

        table_scroll = ttk.Scrollbar(left_table_frame)
        table_scroll.pack(side='right', fill='y')

        self.tables_listbox = tk.Listbox(
            left_table_frame,
            selectmode='multiple',
            yscrollcommand=table_scroll.set
        )
        self.tables_listbox.pack(side='left', fill='both', expand=True)
        table_scroll.config(command=self.tables_listbox.yview)


        middle_frame = ttk.Frame(table_frame)
        middle_frame.pack(side='left', padx=10)

        ttk.Button(middle_frame, text="Select All →",
                  command=self.select_all_tables).pack(pady=5)
        ttk.Button(middle_frame, text="Add Selected →",
                  command=self.add_selected_tables).pack(pady=5)
        ttk.Button(middle_frame, text="← Remove",
                  command=self.remove_selected_tables).pack(pady=5)
        ttk.Button(middle_frame, text="← Clear All",
                  command=self.clear_selected_tables).pack(pady=5)


        right_table_frame = ttk.LabelFrame(table_frame, text="Tables to Verify")
        right_table_frame.pack(side='left', fill='both', expand=True, padx=5)

        selected_scroll = ttk.Scrollbar(right_table_frame)
        selected_scroll.pack(side='right', fill='y')

        self.selected_tables_listbox = tk.Listbox(
            right_table_frame,
            selectmode='multiple',
            yscrollcommand=selected_scroll.set
        )
        self.selected_tables_listbox.pack(side='left', fill='both', expand=True)
        selected_scroll.config(command=self.selected_tables_listbox.yview)


        bottom_panel = ttk.Frame(self.verify_frame)
        bottom_panel.pack(fill='x', padx=5, pady=5)

        ttk.Label(bottom_panel, text="Block Size:").grid(row=0, column=0, sticky='w', pady=5)
        self.block_size_var = tk.StringVar(value="100")
        ttk.Entry(bottom_panel, textvariable=self.block_size_var, width=10).grid(row=0, column=1, padx=5)

        ttk.Label(bottom_panel, text="Primary Key:").grid(row=0, column=2, sticky='w', pady=5, padx=(20,0))
        self.primary_key_var = tk.StringVar(value="id")
        ttk.Entry(bottom_panel, textvariable=self.primary_key_var, width=15).grid(row=0, column=3, padx=5)

        ttk.Button(bottom_panel, text="Start Verification",
                  command=self.start_verification,
                  style='Accent.TButton').grid(row=0, column=4, padx=20)


        progress_panel = ttk.LabelFrame(self.verify_frame, text="Progress")
        progress_panel.pack(fill='x', padx=5, pady=5)

        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(
            progress_panel,
            variable=self.progress_var,
            maximum=100
        )
        self.progress_bar.pack(fill='x', padx=10, pady=5)

        self.progress_label = ttk.Label(progress_panel, text="Ready")
        self.progress_label.pack(pady=5)


        results_panel = ttk.LabelFrame(self.verify_frame, text="Results")
        results_panel.pack(fill='both', expand=True, padx=5, pady=5)

        self.results_text = scrolledtext.ScrolledText(
            results_panel,
            height=10,
            state='disabled'
        )
        self.results_text.pack(fill='both', expand=True, padx=5, pady=5)

    def setup_log_tab(self):

        log_panel = ttk.Frame(self.log_frame)
        log_panel.pack(fill='both', expand=True, padx=5, pady=5)

        ttk.Label(log_panel, text="System Logs",
                 font=('Arial', 12, 'bold')).pack(pady=5)

        self.log_text = scrolledtext.ScrolledText(log_panel, height=30, state='disabled')
        self.log_text.pack(fill='both', expand=True)


        self.setup_log_handler()


        btn_frame = ttk.Frame(log_panel)
        btn_frame.pack(fill='x', pady=5)

        ttk.Button(btn_frame, text="Clear Logs",
                  command=self.clear_logs).pack(side='left', padx=5)
        ttk.Button(btn_frame, text="Refresh",
                  command=self.refresh_logs).pack(side='left', padx=5)

    def setup_log_handler(self):

        class GUILogHandler(logging.Handler):
            def __init__(self, text_widget, root):
                super().__init__()
                self.text_widget = text_widget
                self.root = root

            def emit(self, record):
                msg = self.format(record)
                def append():
                    try:
                        if self.text_widget.winfo_exists():
                            self.text_widget.config(state='normal')
                            self.text_widget.insert('end', msg + '\n')
                            self.text_widget.see('end')
                            self.text_widget.config(state='disabled')
                    except:
                        pass

                try:
                    self.root.after(0, append)
                except:
                    pass

        gui_handler = GUILogHandler(self.log_text, self.root)
        gui_handler.setFormatter(logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s'
        ))
        logger.addHandler(gui_handler)

    def load_databases(self):

        self.db_listbox.delete(0, 'end')
        databases = self.config_manager.get_databases()

        for db in databases:
            display_name = f"{db['name']} ({db['type']})"
            self.db_listbox.insert('end', display_name)


        db_names = [db['name'] for db in databases]
        self.verify_db_combo['values'] = db_names


        self.monitor_db_combo['values'] = db_names

    def show_add_database_dialog(self):

        dialog = tk.Toplevel(self.root)
        dialog.title("Add Database")
        dialog.geometry("400x450")
        dialog.transient(self.root)
        dialog.grab_set()


        ttk.Label(dialog, text="Database Type:",
                 font=('Arial', 10, 'bold')).grid(row=0, column=0, sticky='w', padx=10, pady=10)

        db_type_var = tk.StringVar(value="PostgreSQL")
        type_frame = ttk.Frame(dialog)
        type_frame.grid(row=0, column=1, sticky='w', padx=10, pady=10)

        ttk.Radiobutton(type_frame, text="PostgreSQL",
                       variable=db_type_var, value="PostgreSQL").pack(anchor='w')
        ttk.Radiobutton(type_frame, text="MySQL",
                       variable=db_type_var, value="MySQL").pack(anchor='w')
        ttk.Radiobutton(type_frame, text="SQLite",
                       variable=db_type_var, value="SQLite").pack(anchor='w')


        ttk.Label(dialog, text="Connection Name:").grid(row=1, column=0, sticky='w', padx=10, pady=5)
        name_var = tk.StringVar()
        ttk.Entry(dialog, textvariable=name_var, width=30).grid(row=1, column=1, padx=10, pady=5)


        fields_frame = ttk.Frame(dialog)
        fields_frame.grid(row=2, column=0, columnspan=2, sticky='nsew', padx=10, pady=5)


        host_var = tk.StringVar(value="localhost")
        port_var = tk.StringVar()
        database_var = tk.StringVar()
        user_var = tk.StringVar()
        password_var = tk.StringVar()
        path_var = tk.StringVar()

        def update_fields(*args):

            for widget in fields_frame.winfo_children():
                widget.destroy()

            db_type = db_type_var.get()

            if db_type == "SQLite":
                ttk.Label(fields_frame, text="Database Path:").grid(row=0, column=0, sticky='w', pady=5)
                ttk.Entry(fields_frame, textvariable=path_var, width=30).grid(row=0, column=1, pady=5)
                ttk.Button(fields_frame, text="Browse...",
                          command=lambda: self.browse_file(path_var)).grid(row=0, column=2, padx=5)
            else:

                row = 0

                ttk.Label(fields_frame, text="Host:").grid(row=row, column=0, sticky='w', pady=5)
                ttk.Entry(fields_frame, textvariable=host_var, width=30).grid(row=row, column=1, pady=5)
                row += 1

                ttk.Label(fields_frame, text="Port:").grid(row=row, column=0, sticky='w', pady=5)
                port_entry = ttk.Entry(fields_frame, textvariable=port_var, width=30)
                port_entry.grid(row=row, column=1, pady=5)


                if db_type == "PostgreSQL":
                    port_var.set("5432")
                else:
                    port_var.set("3306")
                row += 1

                ttk.Label(fields_frame, text="Database:").grid(row=row, column=0, sticky='w', pady=5)
                ttk.Entry(fields_frame, textvariable=database_var, width=30).grid(row=row, column=1, pady=5)
                row += 1

                ttk.Label(fields_frame, text="Username:").grid(row=row, column=0, sticky='w', pady=5)
                ttk.Entry(fields_frame, textvariable=user_var, width=30).grid(row=row, column=1, pady=5)
                row += 1

                ttk.Label(fields_frame, text="Password:").grid(row=row, column=0, sticky='w', pady=5)
                ttk.Entry(fields_frame, textvariable=password_var, width=30, show='*').grid(row=row, column=1, pady=5)

        db_type_var.trace('w', update_fields)
        update_fields()


        btn_frame = ttk.Frame(dialog)
        btn_frame.grid(row=3, column=0, columnspan=2, pady=20)

        def save_database():

            db_type = db_type_var.get()
            name = name_var.get().strip()

            if not name:
                messagebox.showerror("Error", "Please enter a connection name")
                return

            try:
                db_config = {
                    'name': name,
                    'type': db_type.lower()
                }

                if db_type == "SQLite":
                    if not path_var.get():
                        messagebox.showerror("Error", "Please enter database path")
                        return
                    db_config['path'] = path_var.get()
                else:
                    if not all([host_var.get(), port_var.get(),
                               database_var.get(), user_var.get()]):
                        messagebox.showerror("Error", "Please fill all required fields")
                        return

                    db_config.update({
                        'host': host_var.get(),
                        'port': int(port_var.get()),
                        'database': database_var.get(),
                        'user': user_var.get(),
                        'password': password_var.get()
                    })


                self.config_manager.add_database(db_config)
                self.load_databases()

                messagebox.showinfo("Success", f"Database '{name}' added successfully!")
                dialog.destroy()

            except Exception as e:
                messagebox.showerror("Error", f"Failed to add database: {str(e)}")

        ttk.Button(btn_frame, text="Save", command=save_database).pack(side='left', padx=5)
        ttk.Button(btn_frame, text="Cancel", command=dialog.destroy).pack(side='left', padx=5)

    def browse_file(self, var):

        from tkinter import filedialog
        filename = filedialog.askopenfilename(
            title="Select SQLite Database",
            filetypes=[("SQLite Database", "*.db *.sqlite *.sqlite3"), ("All Files", "*.*")]
        )
        if filename:
            var.set(filename)

    def remove_selected_database(self):

        selection = self.db_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a database to remove")
            return

        idx = selection[0]
        databases = self.config_manager.get_databases()

        if idx < len(databases):
            db_name = databases[idx]['name']

            if messagebox.askyesno("Confirm", f"Remove database '{db_name}'?"):
                self.config_manager.remove_database(db_name)
                self.load_databases()
                messagebox.showinfo("Success", f"Database '{db_name}' removed")

    def test_connection(self):

        selection = self.db_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a database to test")
            return

        idx = selection[0]
        databases = self.config_manager.get_databases()

        if idx < len(databases):
            db_config = databases[idx]

            try:

                if db_config['type'] == 'postgresql':
                    self.db_manager.add_postgres_connection(
                        db_config['name'],
                        db_config['host'],
                        db_config['port'],
                        db_config['database'],
                        db_config['user'],
                        db_config['password']
                    )
                elif db_config['type'] == 'mysql':
                    self.db_manager.add_mysql_connection(
                        db_config['name'],
                        db_config['host'],
                        db_config['port'],
                        db_config['database'],
                        db_config['user'],
                        db_config['password']
                    )
                else:
                    self.db_manager.add_sqlite_connection(
                        db_config['name'],
                        db_config['path']
                    )


                tables = self.db_manager.get_tables(db_config['name'])


                self.db_info_text.config(state='normal')
                self.db_info_text.delete('1.0', 'end')
                self.db_info_text.insert('end', f"Database: {db_config['name']}\n")
                self.db_info_text.insert('end', f"Type: {db_config['type']}\n")
                self.db_info_text.insert('end', f"Status: Connected\n")
                self.db_info_text.insert('end', f"\nTables ({len(tables)}):\n")
                for table in tables:
                    self.db_info_text.insert('end', f"  - {table}\n")
                self.db_info_text.config(state='disabled')

                messagebox.showinfo("Success",
                    f"Connected successfully!\nFound {len(tables)} tables.")

            except Exception as e:
                messagebox.showerror("Connection Failed", str(e))

    def on_verify_db_selected(self, event):

        db_name = self.verify_db_combo.get()
        if not db_name:
            return

        try:

            databases = self.config_manager.get_databases()
            db_config = next((db for db in databases if db['name'] == db_name), None)

            if not db_config:
                return


            if db_name not in self.db_manager.connections:
                if db_config['type'] == 'postgresql':
                    self.db_manager.add_postgres_connection(
                        db_config['name'],
                        db_config['host'],
                        db_config['port'],
                        db_config['database'],
                        db_config['user'],
                        db_config['password']
                    )
                elif db_config['type'] == 'mysql':
                    self.db_manager.add_mysql_connection(
                        db_config['name'],
                        db_config['host'],
                        db_config['port'],
                        db_config['database'],
                        db_config['user'],
                        db_config['password']
                    )
                else:
                    self.db_manager.add_sqlite_connection(
                        db_config['name'],
                        db_config['path']
                    )


            tables = self.db_manager.get_tables(db_name)

            self.tables_listbox.delete(0, 'end')
            for table in sorted(tables):
                self.tables_listbox.insert('end', table)

        except Exception as e:
            messagebox.showerror("Error", f"Failed to load tables: {str(e)}")

    def select_all_tables(self):

        self.tables_listbox.selection_set(0, 'end')
        self.add_selected_tables()

    def add_selected_tables(self):

        selection = self.tables_listbox.curselection()
        if not selection:
            return

        for idx in selection:
            table = self.tables_listbox.get(idx)

            items = self.selected_tables_listbox.get(0, 'end')
            if table not in items:
                self.selected_tables_listbox.insert('end', table)

    def remove_selected_tables(self):

        selection = self.selected_tables_listbox.curselection()
        if not selection:
            return

        for idx in reversed(selection):
            self.selected_tables_listbox.delete(idx)

    def clear_selected_tables(self):

        self.selected_tables_listbox.delete(0, 'end')

    def start_verification(self):

        db_name = self.verify_db_combo.get()
        tables = list(self.selected_tables_listbox.get(0, 'end'))

        if not db_name:
            messagebox.showwarning("Warning", "Please select a database")
            return

        if not tables:
            messagebox.showwarning("Warning", "Please select at least one table")
            return

        try:
            block_size = int(self.block_size_var.get())
            primary_key = self.primary_key_var.get().strip()

            if block_size <= 0:
                raise ValueError("Block size must be positive")
            if not primary_key:
                raise ValueError("Primary key cannot be empty")

        except ValueError as e:
            messagebox.showerror("Error", f"Invalid input: {str(e)}")
            return


        self.results_text.config(state='normal')
        self.results_text.delete('1.0', 'end')
        self.results_text.config(state='disabled')


        thread = threading.Thread(
            target=self.run_verification,
            args=(db_name, tables, primary_key, block_size)
        )
        thread.daemon = True
        thread.start()

    def run_verification(self, db_name, tables, primary_key, block_size):

        try:

            metadata = self.storage_manager.load_block_metadata(db_name, tables[0] if tables else "")
            is_initial = len(metadata) == 0

            total_stats = {
                'total': 0,
                'verified': 0,
                'corrupted': 0,
                'restored': 0,
                'failed': 0,
                'initialized': 0
            }

            for i, table in enumerate(tables):

                progress = (i / len(tables)) * 100
                self.update_progress(progress, f"Processing table: {table}")


                stats = self.restore_manager.verify_and_restore(
                    db_name,
                    table,
                    primary_key,
                    block_size,
                    progress_callback=lambda p, msg: self.update_progress(
                        progress + (p / len(tables)), msg
                    ),
                    is_initial_setup=is_initial
                )


                for key in total_stats:
                    if key in stats:
                        total_stats[key] += stats[key]


                self.append_result(f"\n{'='*60}\n")
                self.append_result(f"Table: {table}\n")
                self.append_result(f"  Total rows:      {stats['total']}\n")

                if stats.get('initialized', 0) > 0:
                    self.append_result(f"  Initialized:     {stats['initialized']}\n")

                self.append_result(f"  Verified:        {stats['verified']}\n")

                if stats['corrupted'] > 0:
                    self.append_result(f"  Corrupted:       {stats['corrupted']}\n")
                    self.append_result(f"  Restored:        {stats['restored']}\n")
                    if stats['failed'] > 0:
                        self.append_result(f"  Failed:          {stats['failed']}\n")


            self.append_result(f"\n{'='*60}\n")
            self.append_result(f"TOTAL RESULTS\n")
            self.append_result(f"{'='*60}\n")
            self.append_result(f"Total rows:      {total_stats['total']}\n")

            if total_stats['initialized'] > 0:
                self.append_result(f"Initialized:     {total_stats['initialized']}\n")

            self.append_result(f"Verified:        {total_stats['verified']}\n")

            if total_stats['corrupted'] > 0:
                self.append_result(f"Corrupted:       {total_stats['corrupted']}\n")
                self.append_result(f"Restored:        {total_stats['restored']}\n")
                if total_stats['failed'] > 0:
                    self.append_result(f"Failed:          {total_stats['failed']}\n")

            self.update_progress(100, "Verification complete!")

            if is_initial:
                messagebox.showinfo("Initial Setup Complete",
                    f"Initialized checksums for {total_stats['initialized']} rows!\n\n"
                    f"All {total_stats['total']} rows are now protected.\n"
                    f"Parity blocks have been created for recovery.")
            elif total_stats['corrupted'] > 0:
                messagebox.showinfo("Verification Complete",
                    f"Found and restored {total_stats['restored']} corrupted rows!\n\n"
                    f"Total: {total_stats['total']} rows\n"
                    f"Verified: {total_stats['verified']}\n"
                    f"Corrupted: {total_stats['corrupted']}\n"
                    f"Restored: {total_stats['restored']}")
            else:
                messagebox.showinfo("Verification Complete",
                    f"All {total_stats['total']} rows verified successfully!\n\n"
                    f"No corruption detected.")

        except Exception as e:
            self.update_progress(0, "Error occurred")
            messagebox.showerror("Error", f"Verification failed: {str(e)}")

    def update_progress(self, value, message):

        def update():
            self.progress_var.set(value)
            self.progress_label.config(text=message)
        self.root.after(0, update)

    def append_result(self, text):

        def append():
            self.results_text.config(state='normal')
            self.results_text.insert('end', text)
            self.results_text.see('end')
            self.results_text.config(state='disabled')
        self.root.after(0, append)

    def clear_logs(self):

        self.log_text.config(state='normal')
        self.log_text.delete('1.0', 'end')
        self.log_text.config(state='disabled')

    def refresh_logs(self):


        pass

    def setup_monitor_tab(self):

        status_panel = ttk.LabelFrame(self.monitor_frame, text="Monitoring Status")
        status_panel.pack(fill='x', padx=10, pady=10)

        self.monitor_status_var = tk.StringVar(value="Stopped")
        status_label = ttk.Label(status_panel, textvariable=self.monitor_status_var,
                                font=('Arial', 14, 'bold'))
        status_label.pack(pady=10)


        control_panel = ttk.LabelFrame(self.monitor_frame, text="Control")
        control_panel.pack(fill='x', padx=10, pady=10)

        self.monitor_enabled_var = tk.BooleanVar(
            value=self.config_manager.get_monitoring_config()['enabled']
        )
        ttk.Checkbutton(control_panel, text="Enable Automatic Monitoring",
                       variable=self.monitor_enabled_var,
                       command=self.toggle_monitoring).pack(pady=5)

        interval_frame = ttk.Frame(control_panel)
        interval_frame.pack(pady=5)

        ttk.Label(interval_frame, text="Check Interval (seconds):").pack(side='left', padx=5)
        self.monitor_interval_var = tk.StringVar(
            value=str(self.config_manager.get_monitoring_config()['interval'])
        )
        ttk.Entry(interval_frame, textvariable=self.monitor_interval_var, width=10).pack(side='left')
        ttk.Button(interval_frame, text="Update Interval",
                  command=self.update_interval).pack(side='left', padx=10)


        watched_panel = ttk.LabelFrame(self.monitor_frame, text="Monitored Tables")
        watched_panel.pack(fill='both', expand=True, padx=10, pady=10)


        left_frame = ttk.Frame(watched_panel)
        left_frame.pack(side='left', fill='both', expand=True, padx=5)

        ttk.Label(left_frame, text="Available Tables:").pack(pady=5)

        select_db_frame = ttk.Frame(left_frame)
        select_db_frame.pack(fill='x', pady=5)

        ttk.Label(select_db_frame, text="Database:").pack(side='left')
        self.monitor_db_combo = ttk.Combobox(select_db_frame, state='readonly', width=20)
        self.monitor_db_combo.pack(side='left', padx=5)
        self.monitor_db_combo.bind('<<ComboboxSelected>>', self.on_monitor_db_selected)

        list_scroll = ttk.Scrollbar(left_frame)
        list_scroll.pack(side='right', fill='y')

        self.monitor_available_listbox = tk.Listbox(
            left_frame,
            selectmode='multiple',
            yscrollcommand=list_scroll.set
        )
        self.monitor_available_listbox.pack(side='left', fill='both', expand=True)
        list_scroll.config(command=self.monitor_available_listbox.yview)


        middle_frame = ttk.Frame(watched_panel)
        middle_frame.pack(side='left', padx=10)

        ttk.Button(middle_frame, text="Add →",
                  command=self.add_to_monitoring).pack(pady=5)
        ttk.Button(middle_frame, text="← Remove",
                  command=self.remove_from_monitoring).pack(pady=5)


        right_frame = ttk.Frame(watched_panel)
        right_frame.pack(side='left', fill='both', expand=True, padx=5)

        ttk.Label(right_frame, text="Monitored Tables:").pack(pady=5)

        monitored_scroll = ttk.Scrollbar(right_frame)
        monitored_scroll.pack(side='right', fill='y')

        self.monitored_listbox = tk.Listbox(
            right_frame,
            selectmode='multiple',
            yscrollcommand=monitored_scroll.set
        )
        self.monitored_listbox.pack(side='left', fill='both', expand=True)
        monitored_scroll.config(command=self.monitored_listbox.yview)


        self.update_monitor_status()
        self.refresh_monitored_tables()

    def toggle_monitoring(self):

        enabled = self.monitor_enabled_var.get()

        if enabled:
            try:
                interval = int(self.monitor_interval_var.get())
                if interval < 10:
                    messagebox.showerror("Error", "Interval must be at least 10 seconds")
                    self.monitor_enabled_var.set(False)
                    return
                self.config_manager.set_monitoring_interval(interval)
            except ValueError:
                messagebox.showerror("Error", "Invalid interval value")
                self.monitor_enabled_var.set(False)
                return

        self.config_manager.set_monitoring_enabled(enabled)

        if enabled:
            logger.info("Automatic monitoring enabled")
            self.auto_monitor.start()
        else:
            logger.info("Automatic monitoring disabled")
            self.auto_monitor.stop()

        self.update_monitor_status()
        self._schedule_monitor_status_poll()

    def _cancel_monitor_status_poll(self):

        poll_id = self._monitor_status_poll_id
        if poll_id is not None:
            try:
                self.root.after_cancel(poll_id)
            except tk.TclError:
                pass
            self._monitor_status_poll_id = None

    def _schedule_monitor_status_poll(self):

        self._cancel_monitor_status_poll()

        if not self.monitor_enabled_var.get() and self.auto_monitor.is_busy():
            self._monitor_status_poll_id = self.root.after(
                200, self._poll_monitor_status
            )

    def _poll_monitor_status(self):

        self._monitor_status_poll_id = None
        self.update_monitor_status()
        if not self.monitor_enabled_var.get() and self.auto_monitor.is_busy():
            self._monitor_status_poll_id = self.root.after(
                200, self._poll_monitor_status
            )

    def update_interval(self):

        try:
            interval = int(self.monitor_interval_var.get())
            if interval < 10:
                messagebox.showerror("Error", "Interval must be at least 10 seconds")
                return

            self.config_manager.set_monitoring_interval(interval)
            logger.info(f"Monitoring interval updated to {interval} seconds")
            messagebox.showinfo("Success", f"Monitoring interval updated to {interval} seconds")

        except ValueError:
            messagebox.showerror("Error", "Invalid interval value")

    def on_monitor_db_selected(self, event):

        db_name = self.monitor_db_combo.get()
        if not db_name:
            return

        try:

            databases = self.config_manager.get_databases()
            db_config = next((db for db in databases if db['name'] == db_name), None)

            if not db_config:
                return

            if db_name not in self.db_manager.connections:
                self._connect_database(db_config)


            tables = self.db_manager.get_tables(db_name)

            self.monitor_available_listbox.delete(0, 'end')
            for table in sorted(tables):
                self.monitor_available_listbox.insert('end', table)

        except Exception as e:
            messagebox.showerror("Error", f"Failed to load tables: {str(e)}")

    def add_to_monitoring(self):

        db_name = self.monitor_db_combo.get()
        if not db_name:
            messagebox.showwarning("Warning", "Please select a database")
            return

        selection = self.monitor_available_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select tables to monitor")
            return

        for idx in selection:
            table = self.monitor_available_listbox.get(idx)
            self.config_manager.add_watched_table(db_name, table)

        self.refresh_monitored_tables()
        messagebox.showinfo("Success", f"Added {len(selection)} table(s) to monitoring")

    def remove_from_monitoring(self):

        selection = self.monitored_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select tables to remove")
            return

        for idx in reversed(selection):
            item = self.monitored_listbox.get(idx)

            if '.' in item:
                db_name, table = item.split('.', 1)
                self.config_manager.remove_watched_table(db_name, table)

        self.refresh_monitored_tables()

    def refresh_monitored_tables(self):

        self.monitored_listbox.delete(0, 'end')

        watched = self.config_manager.get_monitoring_config()['watched_tables']
        for entry in watched:
            display = f"{entry['db_name']}.{entry['table']}"
            self.monitored_listbox.insert('end', display)

    def update_monitor_status(self):

        enabled = self.monitor_enabled_var.get()
        active = self.auto_monitor.running
        busy = self.auto_monitor.is_busy()

        if not enabled and busy:
            self.monitor_status_var.set("○ Stopping...")
        elif enabled and (active or busy):
            self.monitor_status_var.set("● Running")
        else:
            self.monitor_status_var.set("○ Stopped")

    def _connect_database(self, db_config):

        if db_config['type'] == 'postgresql':
            self.db_manager.add_postgres_connection(
                db_config['name'],
                db_config['host'],
                db_config['port'],
                db_config['database'],
                db_config['user'],
                db_config['password']
            )
        elif db_config['type'] == 'mysql':
            self.db_manager.add_mysql_connection(
                db_config['name'],
                db_config['host'],
                db_config['port'],
                db_config['database'],
                db_config['user'],
                db_config['password']
            )
        else:
            self.db_manager.add_sqlite_connection(
                db_config['name'],
                db_config['path']
            )

    def on_closing(self):

        try:
            if self.auto_monitor.running or self.auto_monitor.is_busy():
                logger.info("Stopping auto-monitor...")
                self._cancel_monitor_status_poll()
                self.auto_monitor.shutdown()

            logger.info("Closing database connections...")
            self.db_manager.close_all()

        except Exception as e:
            logger.error(f"Error during shutdown: {e}")
        finally:
            self.root.quit()
            self.root.destroy()

    def refresh_logs(self):

        pass



if __name__ == "__main__":
    root = tk.Tk()
    app = IntegritySystemGUI(root)
    root.mainloop()