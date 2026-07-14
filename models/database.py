import os
import sqlite3
import threading
from datetime import datetime
from typing import Any, Optional


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sensor_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    source TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL DEFAULT '',
    location TEXT DEFAULT '',
    metadata TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS fire_risk_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    fri_index REAL NOT NULL,
    risk_level INTEGER NOT NULL,
    risk_label TEXT NOT NULL,
    temperature REAL,
    humidity REAL,
    wind_speed REAL,
    wind_direction REAL,
    rainfall REAL,
    soil_moisture REAL,
    dry_days INTEGER,
    detection_status TEXT DEFAULT 'normal',
    details TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    level TEXT NOT NULL,
    level_name TEXT NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    source TEXT DEFAULT '',
    acknowledged INTEGER DEFAULT 0,
    resolved_at TEXT,
    metadata TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS response_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    trigger_type TEXT NOT NULL,
    trigger_id INTEGER,
    action TEXT NOT NULL,
    status TEXT DEFAULT 'executed',
    result TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS detection_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    event_type TEXT NOT NULL,
    confidence REAL NOT NULL,
    camera_id TEXT DEFAULT 'CAM-001',
    location TEXT DEFAULT '',
    image_features TEXT DEFAULT '{}',
    status TEXT DEFAULT 'pending'
);

CREATE TABLE IF NOT EXISTS system_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    level TEXT NOT NULL,
    module TEXT NOT NULL,
    message TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sensor_ts ON sensor_readings(timestamp);
CREATE INDEX IF NOT EXISTS idx_sensor_source ON sensor_readings(source);
CREATE INDEX IF NOT EXISTS idx_risk_ts ON fire_risk_assessments(timestamp);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(timestamp);
CREATE INDEX IF NOT EXISTS idx_alerts_level ON alerts(level);
CREATE INDEX IF NOT EXISTS idx_detection_ts ON detection_events(timestamp);
"""


class Database:
    """SQLite 数据库管理（线程安全）"""

    _instance: Optional["Database"] = None
    _lock = threading.Lock()

    def __new__(cls, db_path: str = "./data/forest_fire.db") -> "Database":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    obj = super().__new__(cls)
                    obj._init_db(db_path)
                    cls._instance = obj
        return cls._instance

    def _init_db(self, db_path: str) -> None:
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._local = threading.local()
        self.db_path = db_path
        conn = sqlite3.connect(db_path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        conn.close()

    @property
    def conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._local.conn.row_factory = sqlite3.Row
        return self._local.conn

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, params)

    def executemany(self, sql: str, params_list: list) -> sqlite3.Cursor:
        return self.conn.executemany(sql, params_list)

    def commit(self) -> None:
        self.conn.commit()

    def fetchone(self, sql: str, params: tuple = ()) -> Optional[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchone()

    def fetchall(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    # ---- 传感器数据 ----
    def insert_reading(self, source: str, metric: str, value: float,
                       unit: str = "", location: str = "", metadata: str = "{}") -> int:
        cur = self.execute(
            "INSERT INTO sensor_readings (source, metric, value, unit, location, metadata) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (source, metric, value, unit, location, metadata),
        )
        self.commit()
        return cur.lastrowid

    def get_latest_readings(self, source: Optional[str] = None) -> list[sqlite3.Row]:
        if source:
            return self.fetchall(
                """SELECT * FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY metric ORDER BY timestamp DESC) rn
                    FROM sensor_readings WHERE source = ?
                ) WHERE rn = 1""", (source,)
            )
        return self.fetchall(
            "SELECT *, MAX(timestamp) FROM sensor_readings GROUP BY source, metric"
        )

    def get_readings_history(self, source: str = "weather", metric: str = "temperature",
                             limit: int = 100) -> list[sqlite3.Row]:
        return self.fetchall(
            "SELECT * FROM sensor_readings WHERE source=? AND metric=? "
            "ORDER BY timestamp DESC LIMIT ?",
            (source, metric, limit),
        )

    # ---- 火险评估 ----
    def insert_assessment(self, fri_index: float, risk_level: int, risk_label: str,
                          temperature: float, humidity: float, wind_speed: float,
                          wind_direction: float, rainfall: float, soil_moisture: float,
                          dry_days: int, detection_status: str = "normal",
                          details: str = "{}") -> int:
        cur = self.execute(
            "INSERT INTO fire_risk_assessments (fri_index, risk_level, risk_label, "
            "temperature, humidity, wind_speed, wind_direction, rainfall, "
            "soil_moisture, dry_days, detection_status, details) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (fri_index, risk_level, risk_label, temperature, humidity, wind_speed,
             wind_direction, rainfall, soil_moisture, dry_days, detection_status, details),
        )
        self.commit()
        return cur.lastrowid

    def get_latest_assessment(self) -> Optional[sqlite3.Row]:
        return self.fetchone(
            "SELECT * FROM fire_risk_assessments ORDER BY timestamp DESC LIMIT 1"
        )

    def get_assessment_history(self, limit: int = 100) -> list[sqlite3.Row]:
        return self.fetchall(
            "SELECT * FROM fire_risk_assessments ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )

    # ---- 告警 ----
    def insert_alert(self, level: str, level_name: str, category: str,
                     title: str, message: str, source: str = "",
                     metadata: str = "{}") -> int:
        cur = self.execute(
            "INSERT INTO alerts (level, level_name, category, title, message, source, metadata) "
            "VALUES (?,?,?,?,?,?,?)",
            (level, level_name, category, title, message, source, metadata),
        )
        self.commit()
        return cur.lastrowid

    def get_active_alerts(self) -> list[sqlite3.Row]:
        return self.fetchall(
            "SELECT * FROM alerts WHERE resolved_at IS NULL ORDER BY timestamp DESC"
        )

    def get_alerts_history(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.fetchall(
            "SELECT * FROM alerts ORDER BY timestamp DESC LIMIT ?", (limit,)
        )

    def acknowledge_alert(self, alert_id: int) -> None:
        self.execute("UPDATE alerts SET acknowledged=1 WHERE id=?", (alert_id,))
        self.commit()

    def resolve_alert(self, alert_id: int) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.execute("UPDATE alerts SET resolved_at=? WHERE id=?", (now, alert_id))
        self.commit()

    # ---- 响应日志 ----
    def insert_response_log(self, trigger_type: str, trigger_id: int,
                            action: str, status: str = "executed",
                            result: str = "") -> int:
        cur = self.execute(
            "INSERT INTO response_logs (trigger_type, trigger_id, action, status, result) "
            "VALUES (?,?,?,?,?)",
            (trigger_type, trigger_id, action, status, result),
        )
        self.commit()
        return cur.lastrowid

    # ---- 检测事件 ----
    def insert_detection_event(self, event_type: str, confidence: float,
                               camera_id: str = "CAM-001", location: str = "",
                               image_features: str = "{}") -> int:
        cur = self.execute(
            "INSERT INTO detection_events (event_type, confidence, camera_id, location, image_features) "
            "VALUES (?,?,?,?,?)",
            (event_type, confidence, camera_id, location, image_features),
        )
        self.commit()
        return cur.lastrowid

    def get_recent_detections(self, limit: int = 20) -> list[sqlite3.Row]:
        return self.fetchall(
            "SELECT * FROM detection_events ORDER BY timestamp DESC LIMIT ?", (limit,)
        )

    # ---- 系统日志 ----
    def insert_system_log(self, level: str, module: str, message: str) -> int:
        cur = self.execute(
            "INSERT INTO system_logs (level, module, message) VALUES (?,?,?)",
            (level, module, message),
        )
        self.commit()
        return cur.lastrowid

    def close(self) -> None:
        if hasattr(self._local, "conn") and self._local.conn:
            self._local.conn.close()
            self._local.conn = None
