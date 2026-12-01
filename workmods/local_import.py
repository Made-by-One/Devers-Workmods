"""Import local packages without overwriting existing mods."""
import json
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import zipfile

from workmods.storage import StorageError, write_mod_meta, disabled_root

MAX_FILES = 20000
MAX_BYTES = 2 * 1024**3


def import_zip(archive_path, root, game_id):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".workmods-import-", dir=root) as tmp:
        stage = Path(tmp) / "package"
        stage.mkdir()
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            if len(members) > MAX_FILES or sum(m.file_size for m in members) > MAX_BYTES:
                raise StorageError("Archive exceeds import limits")
            seen = set()
            for member in members:
                name = member.orig_filename
                path = PurePosixPath(name)
                if (not path.parts or path.is_absolute() or "\\" in name or "\x00" in name
                        or any(p in (".", "..") or ":" in p or p.endswith((" ", "."))
                               for p in path.parts)
                        or stat.S_ISLNK(member.external_attr >> 16)):
                    raise StorageError("Unsafe archive entry")
                key = str(path).casefold()
                if key in seen:
                    raise StorageError("Duplicate archive entry")
                seen.add(key)
            archive.extractall(stage)
        if not (stage / "workmod.json").is_file():
            entries = list(stage.iterdir())
            if len(entries) == 1 and entries[0].is_dir():
                stage = entries[0]
        manifest = stage / "workmod.json"
        if not manifest.is_file() or manifest.stat().st_size > 1024**2:
            raise StorageError("A valid workmod.json is required")
        try:
            meta = json.loads(manifest.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError) as exc:
            raise StorageError("Invalid manifest") from exc
        if not isinstance(meta, dict):
            raise StorageError("Invalid manifest")
        mod_id = meta.get("id")
        if not isinstance(mod_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", mod_id):
            raise StorageError("Invalid mod id")
        if meta.get("game_id") != game_id:
            raise StorageError("Package belongs to a different game")
        if not isinstance(meta.get("version"), str) or not meta["version"].strip():
            raise StorageError("Package version is required")
        target = root / mod_id
        for parent in (root, disabled_root(root)):
            if parent.is_dir() and any(p.name.casefold() == mod_id.casefold() for p in parent.iterdir()):
                raise StorageError("Mod already exists")
        write_mod_meta(stage, {**meta, "source": "local"})
        stage.rename(target)
        return target
