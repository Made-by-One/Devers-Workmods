"""Transactional mod replacement with one retained previous version."""
from pathlib import Path
import tempfile

from workmods.storage import (
    StorageError, download_file, install_package, read_mod_meta, sha256_file,
)
from workmods.updater import is_newer


def _paths(root, mod_id):
    root = Path(root)
    if not mod_id or mod_id.startswith(".") or any(c in mod_id for c in "/\\:"):
        raise StorageError("Invalid mod id")
    target = root / mod_id
    backup = root / ("." + mod_id + ".previous")
    if target.is_symlink() or backup.is_symlink():
        raise StorageError("Symlink mod paths are not supported")
    return target, backup


def update_mod(root, mod, expected_version):
    target, backup = _paths(root, mod.id)
    if not target.is_dir():
        raise StorageError("Installed mod is missing")
    meta = read_mod_meta(target)
    if (meta.get("version") != expected_version
            or meta.get("game_id", "default") != mod.game_id
            or not is_newer(mod.version, expected_version)):
        raise StorageError("Installed mod changed; refresh the list")
    if not mod.sha256:
        raise StorageError("Updates require a registry SHA-256 checksum")
    with tempfile.TemporaryDirectory(prefix=".workmods-update-", dir=target.parent) as tmp:
        tmp = Path(tmp)
        archive = tmp / "package.zip"
        download_file(mod.download_url, archive)
        if sha256_file(archive).lower() != mod.sha256.lower():
            raise StorageError("Checksum mismatch")
        staged = install_package(archive, tmp, mod.id, mod.to_dict())
        # Keep the older backup until replacement succeeds.
        older = tmp / "older"
        if backup.exists():
            backup.rename(older)
        try:
            target.rename(backup)
            try:
                staged.rename(target)
            except Exception:
                backup.rename(target)
                raise
        except Exception:
            if older.exists() and not backup.exists():
                older.rename(backup)
            raise
    return target


def rollback_mod(root, mod_id):
    target, backup = _paths(root, mod_id)
    if not target.is_dir() or not backup.is_dir():
        raise StorageError("No previous version available")
    # Keep both versions, allowing the rollback to be reversed.
    with tempfile.TemporaryDirectory(prefix=".workmods-rollback-", dir=target.parent) as tmp:
        current = Path(tmp) / "current"
        target.rename(current)
        try:
            backup.rename(target)
            try:
                current.rename(backup)
            except Exception:
                target.rename(backup)
                raise
        except Exception:
            current.rename(target)
            raise
    return target
