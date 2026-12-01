import json
import zipfile

import pytest

from workmods.local_import import import_zip
from workmods.storage import StorageError, read_mod_meta


def package(tmp_path, *, game="game", extra=None, prefix=""):
    path = tmp_path / "mod.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(prefix + "workmod.json", json.dumps(
            {"id": "example", "game_id": game, "version": "1.0"}))
        archive.writestr(prefix + "asset.txt", "hello")
        if extra:
            entry = zipfile.ZipInfo("placeholder")
            entry.filename = extra
            archive.writestr(entry, "bad")
    return path


@pytest.mark.parametrize("prefix", ["", "wrapper/"])
def test_import(tmp_path, prefix):
    target = import_zip(package(tmp_path, prefix=prefix), tmp_path / "mods", "game")
    assert (target / "asset.txt").read_text() == "hello"
    assert read_mod_meta(target)["source"] == "local"


@pytest.mark.parametrize("entry", ["../escape", "/absolute", "C:/bad", "a\\bad"])
def test_unsafe_paths(tmp_path, entry):
    with pytest.raises(StorageError):
        import_zip(package(tmp_path, extra=entry), tmp_path / "mods", "game")


def test_wrong_game(tmp_path):
    with pytest.raises(StorageError, match="different game"):
        import_zip(package(tmp_path), tmp_path / "mods", "other")


@pytest.mark.parametrize("folder", ["example", ".workmods-disabled/example"])
def test_no_overwrite(tmp_path, folder):
    root = tmp_path / "mods"
    target = root / folder
    target.mkdir(parents=True)
    (target / "keep").write_text("original")
    with pytest.raises(StorageError, match="already exists"):
        import_zip(package(tmp_path), root, "game")
    assert (target / "keep").read_text() == "original"
