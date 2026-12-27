#!/usr/bin/env python3
"""
Online SQLite backup + optional AES-256-CBC (PBKDF2) encryption + SHA-256 checksum
+ retention pruning + isolated restore & PRAGMA integrity_check verification.

Env vars:
  BACKUP_PASSPHRASE  Optional. When set, encrypts the backup with OpenSSL AES-256-CBC PBKDF2
                     and runs a full decrypt -> restore -> integrity_check verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DB = ROOT / "data" / "football.db"
BACKUP_DIR = ROOT / ".cache" / "backups"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def prune_old_backups(keep: int) -> int:
    files = sorted(
        [p for p in BACKUP_DIR.glob("football-*") if p.suffix in (".db", ".enc")],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for old in files[keep:]:
        old.unlink(missing_ok=True)
        sidecar = old.with_suffix(old.suffix + ".sha256")
        sidecar.unlink(missing_ok=True)
        removed += 1
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description="Backup, optionally encrypt, and verify SQLite database")
    parser.add_argument("--keep", type=int, default=10, help="Number of recent backups to retain")
    args = parser.parse_args()

    if not SRC_DB.exists():
        print(f"ERROR: Database not found at {SRC_DB}")
        return 1

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_backup = BACKUP_DIR / f"football-{ts}.db"

    src = sqlite3.connect(SRC_DB)
    dst = sqlite3.connect(raw_backup)
    try:
        src.backup(dst)
        src_fixtures = src.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0]
    finally:
        dst.close()
        src.close()

    passphrase = os.environ.get("BACKUP_PASSPHRASE", "")
    encrypted = False
    artifact_path = raw_backup

    with tempfile.TemporaryDirectory() as tmpdir:
        restore_path = Path(tmpdir) / "restored.db"

        if passphrase:
            enc_path = BACKUP_DIR / f"football-{ts}.db.enc"
            env = {**os.environ, "BACKUP_PASSPHRASE": passphrase}
            subprocess.run(
                [
                    "openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000",
                    "-salt", "-in", str(raw_backup), "-out", str(enc_path),
                    "-pass", "env:BACKUP_PASSPHRASE",
                ],
                check=True,
                env=env,
            )
            # Remove unencrypted backup immediately after encryption
            raw_backup.unlink(missing_ok=True)
            artifact_path = enc_path
            encrypted = True

            # Decrypt into temp DB for true end-to-end restore test
            subprocess.run(
                [
                    "openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000",
                    "-in", str(enc_path), "-out", str(restore_path),
                    "-pass", "env:BACKUP_PASSPHRASE",
                ],
                check=True,
                env=env,
            )
        else:
            b_conn = sqlite3.connect(raw_backup)
            r_conn = sqlite3.connect(restore_path)
            try:
                b_conn.backup(r_conn)
            finally:
                r_conn.close()
                b_conn.close()

        r_conn = sqlite3.connect(restore_path)
        try:
            integrity = r_conn.execute("PRAGMA integrity_check").fetchone()[0]
            restored_fixtures = r_conn.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0]
        finally:
            r_conn.close()

    checksum = sha256_file(artifact_path)
    artifact_path.with_suffix(artifact_path.suffix + ".sha256").write_text(
        f"{checksum}  {artifact_path.name}\n", encoding="utf-8"
    )
    pruned = prune_old_backups(max(1, args.keep))

    ok = integrity == "ok" and restored_fixtures == src_fixtures
    print(json.dumps({
        "backupFile": str(artifact_path.relative_to(ROOT)),
        "sizeBytes": artifact_path.stat().st_size,
        "encrypted": encrypted,
        "sha256": checksum,
        "integrityCheck": integrity,
        "sourceFixtures": src_fixtures,
        "restoredFixtures": restored_fixtures,
        "prunedOldBackups": pruned,
        "verified": ok,
    }))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
