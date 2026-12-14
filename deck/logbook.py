"""Logbuch: merkt sich alle gesehenen Geräte, Notizen, Favoriten und Ereignisse.

SQLite-Datei unter ~/.local/share/uconsole-deck/logbook.db (im Demo-Modus im
Arbeitsspeicher). Schreibzugriffe werden gesammelt und alle paar Sekunden in
einem Rutsch gespeichert, damit die SD-Karte geschont wird.
"""

from __future__ import annotations

import csv
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

DB_PATH = Path.home() / ".local/share/uconsole-deck/logbook.db"
EXPORT_DIR = Path.home() / "uconsole-deck-export"

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    kind TEXT NOT NULL,           -- ble | wifi | station | tracker | subghz
    address TEXT NOT NULL,
    name TEXT DEFAULT '',
    vendor TEXT DEFAULT '',
    first_seen REAL, last_seen REAL,
    sightings INTEGER DEFAULT 0,
    best_rssi REAL,
    suspect TEXT DEFAULT '',
    note TEXT DEFAULT '',
    favorite INTEGER DEFAULT 0,
    PRIMARY KEY (kind, address)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    time REAL, kind TEXT, address TEXT, text TEXT
);
"""

KIND_LABEL = {"ble": "BT", "wifi": "WLAN", "station": "WLAN-Gerät", "tracker": "Tracker",
              "subghz": "Sub-GHz"}


@dataclass
class Sighting:
    kind: str
    address: str
    name: str
    vendor: str
    rssi: float
    suspect: str


class Logbook:
    def __init__(self, path: Path | None = DB_PATH) -> None:
        if path is None:
            self.db = sqlite3.connect(":memory:")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._pending: dict[tuple[str, str], Sighting] = {}
        self._notes: dict[tuple[str, str], tuple[str, int]] = {}
        self._load_notes()

    # ── Notizen/Favoriten werden im Speicher gespiegelt (für schnelle Anzeige) ──

    def _load_notes(self) -> None:
        self._notes = {
            (r["kind"], r["address"]): (r["note"], r["favorite"])
            for r in self.db.execute("SELECT kind, address, note, favorite FROM devices "
                                     "WHERE note != '' OR favorite = 1")
        }

    def note(self, kind: str, address: str) -> str:
        return self._notes.get((kind, address), ("", 0))[0]

    def is_favorite(self, kind: str, address: str) -> bool:
        return bool(self._notes.get((kind, address), ("", 0))[1])

    def decorate(self, kind: str, address: str, label: str) -> str:
        """Name für Listen: ★ für Favoriten, eigene Notiz statt Gerätename."""
        note, fav = self._notes.get((kind, address), ("", 0))
        text = f"„{note}“" if note else label
        return f"★ {text}" if fav else text

    # ── Erfassen ──

    def see(self, kind: str, address: str, name: str = "", vendor: str = "",
            rssi: float = -100, suspect: str | None = "") -> None:
        key = (kind, address)
        prev = self._pending.get(key)
        if prev:
            prev.rssi = max(prev.rssi, rssi)
            prev.name = name or prev.name
            prev.suspect = suspect or prev.suspect
        else:
            self._pending[key] = Sighting(kind, address, name, vendor, rssi, suspect or "")

    def flush(self) -> None:
        if not self._pending:
            return
        now = time.time()
        rows = [(s.kind, s.address, s.name, s.vendor, now, now, s.rssi, s.suspect)
                for s in self._pending.values()]
        self._pending.clear()
        with self.db:
            self.db.executemany(
                """INSERT INTO devices (kind, address, name, vendor, first_seen, last_seen,
                                        sightings, best_rssi, suspect)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                   ON CONFLICT(kind, address) DO UPDATE SET
                     name = CASE WHEN excluded.name != '' THEN excluded.name ELSE name END,
                     vendor = CASE WHEN excluded.vendor != '' THEN excluded.vendor ELSE vendor END,
                     last_seen = excluded.last_seen,
                     sightings = sightings + 1,
                     best_rssi = MAX(COALESCE(best_rssi, -200), excluded.best_rssi),
                     suspect = CASE WHEN excluded.suspect != '' THEN excluded.suspect ELSE suspect END
                """,
                rows,
            )

    def event(self, kind: str, address: str, text: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO events (time, kind, address, text) VALUES (?, ?, ?, ?)",
                            (time.time(), kind, address, text))

    # ── Bearbeiten ──

    def set_note(self, kind: str, address: str, note: str, name: str = "") -> None:
        self.flush()
        with self.db:
            self.db.execute(
                """INSERT INTO devices (kind, address, name, first_seen, last_seen, note)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(kind, address) DO UPDATE SET note = excluded.note""",
                (kind, address, name, time.time(), time.time(), note.strip()),
            )
        self._load_notes()

    def toggle_favorite(self, kind: str, address: str, name: str = "") -> bool:
        self.flush()
        fav = 0 if self.is_favorite(kind, address) else 1
        with self.db:
            self.db.execute(
                """INSERT INTO devices (kind, address, name, first_seen, last_seen, favorite)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(kind, address) DO UPDATE SET favorite = excluded.favorite""",
                (kind, address, name, time.time(), time.time(), fav),
            )
        self._load_notes()
        return bool(fav)

    def delete(self, kind: str, address: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM devices WHERE kind = ? AND address = ?", (kind, address))
        self._load_notes()

    # ── Abfragen ──

    def devices(self, filter_: str = "alle", search: str = "") -> list[sqlite3.Row]:
        self.flush()
        where, args = [], []
        if filter_ == "favoriten":
            where.append("favorite = 1")
        elif filter_ == "verdächtig":
            where.append("suspect != ''")
        elif filter_ == "notizen":
            where.append("note != ''")
        elif filter_ in KIND_LABEL:
            where.append("kind = ?")
            args.append(filter_)
        if search:
            where.append("(name LIKE ? OR address LIKE ? OR vendor LIKE ? OR note LIKE ?)")
            args += [f"%{search}%"] * 4
        sql = "SELECT * FROM devices" + (" WHERE " + " AND ".join(where) if where else "")
        return list(self.db.execute(sql + " ORDER BY favorite DESC, last_seen DESC LIMIT 2000", args))

    def events(self, limit: int = 500) -> list[sqlite3.Row]:
        return list(self.db.execute("SELECT * FROM events ORDER BY time DESC LIMIT ?", (limit,)))

    def stats(self) -> dict[str, int]:
        self.flush()
        out = {k: 0 for k in KIND_LABEL}
        for r in self.db.execute("SELECT kind, COUNT(*) AS n FROM devices GROUP BY kind"):
            out[r["kind"]] = r["n"]
        out["events"] = self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        return out

    def export_csv(self) -> Path:
        self.flush()
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = EXPORT_DIR / f"logbuch-{stamp}.csv"
        rows = self.db.execute("SELECT * FROM devices ORDER BY kind, last_seen DESC")
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Art", "Adresse", "Name", "Hersteller", "Zuerst", "Zuletzt", "Sichtungen",
                        "Bester RSSI", "Verdacht", "Notiz", "Favorit"])
            for r in rows:
                w.writerow([KIND_LABEL.get(r["kind"], r["kind"]), r["address"], r["name"],
                            r["vendor"], fmt_time(r["first_seen"]), fmt_time(r["last_seen"]),
                            r["sightings"], r["best_rssi"], r["suspect"], r["note"],
                            "ja" if r["favorite"] else ""])
        return path


def fmt_time(ts: float | None) -> str:
    return time.strftime("%d.%m.%y %H:%M", time.localtime(ts)) if ts else ""
