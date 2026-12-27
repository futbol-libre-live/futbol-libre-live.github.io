#!/usr/bin/env python3
"""
Online SQLite backup + automated restoration & integrity verification for Fútbol Libre.
Uses sqlite3's safe online backup API (safe under WAL mode) and restores into a temp DB
to verify row counts and PRAGMA integrity_check.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DB = ROOT / "data" / "football.db"
BACKUP_DIR = ROOT / ".cache" / "backups"


def main() -> int:
    if not SRC_DB.exists():
        print(f"ERROR: Database not found at {SRC_DB}")
        return 1

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = BACKUP_DIR / f"football-{ts}.db"

    src = sqlite3.connect(SRC_DB)
    dst = sqlite3.connect(backup_path)
    try:
        src.backup(dst)
        src_fixtures = src.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0]
    finally:
        dst.close()
        src.close()

    # Restore test into an isolated temporary file
    with tempfile.TemporaryDirectory() as tmpdir:
        restore_path = Path(tmpdir) / "restored.db"
        b_conn = sqlite3.connect(backup_path)
        r_conn = sqlite3.connect(restore_path)
        try:
            b_conn.backup(r_conn)
            integrity = r_conn.execute("PRAGMA integrity_check").fetchone()[0]
            restored_fixtures = r_conn.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0]
        finally:
            r_conn.close()
            b_conn.close()

    ok = integrity == "ok" and restored_fixtures == src_fixtures
    print(json.dumps({
        "backupFile": str(backup_path.relative_to(ROOT)),
        "sizeBytes": backup_path.stat().st_size,
        "integrityCheck": integrity,
        "sourceFixtures": src_fixtures,
        "restoredFixtures": restored_fixtures,
        "verified": ok,
    }))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
