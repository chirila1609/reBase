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


def create_services():
    """Initialize shared backend services for the application."""

    config_manager = ConfigManager()
    db_manager = DatabaseManager()
    checksum_manager = ChecksumManager()
    storage_manager = FileStorageManager()
    parity_manager = ParityManager(storage_manager)
    restore_manager = RestoreManager(
        db_manager, checksum_manager, storage_manager, parity_manager
    )

    def connect_database(db_config: Dict):
        if db_config['type'] == 'postgresql':
            db_manager.add_postgres_connection(
                db_config['name'],
                db_config['host'],
                db_config['port'],
                db_config['database'],
                db_config['user'],
                db_config['password'],
            )
        elif db_config['type'] == 'mysql':
            db_manager.add_mysql_connection(
                db_config['name'],
                db_config['host'],
                db_config['port'],
                db_config['database'],
                db_config['user'],
                db_config['password'],
            )
        else:
            db_manager.add_sqlite_connection(db_config['name'], db_config['path'])

    auto_monitor = AutoMonitor(
        config_manager, restore_manager, db_manager, connect_database
    )

    return {
        'config_manager': config_manager,
        'db_manager': db_manager,
        'checksum_manager': checksum_manager,
        'storage_manager': storage_manager,
        'parity_manager': parity_manager,
        'restore_manager': restore_manager,
        'auto_monitor': auto_monitor,
        'connect_database': connect_database,
    }

if __name__ == "__main__":
    import argparse
    import multiprocessing
    import sys
    from pathlib import Path

    multiprocessing.freeze_support()

    parser = argparse.ArgumentParser(description="reBase - database integrity and recovery")
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Run in the terminal (no graphical window)",
    )
    args = parser.parse_args()

    if args.cli:
        from ui.cli import run_cli

        run_cli()
    else:
        def _gui_crash_log_dir() -> Path:
            if getattr(sys, "frozen", False):
                return Path(sys.executable).resolve().parent
            return Path.cwd()

        try:
            from ui.app import run_app

            run_app()
        except Exception:
            import traceback

            tb = traceback.format_exc()
            log_path = _gui_crash_log_dir() / "rebase_gui_crash.log"
            try:
                log_path.write_text(tb, encoding="utf-8")
            except OSError:
                pass
            if sys.platform == "win32":
                try:
                    import ctypes

                    msg = tb if len(tb) < 900 else tb[:900] + "\n… (full text in rebase_gui_crash.log)"
                    ctypes.windll.user32.MessageBoxW(0, msg, "reBase — startup error", 0x10)
                except Exception:
                    pass
            raise
