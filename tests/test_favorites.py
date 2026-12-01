import pytest
from workmods.favorites import Favorites


def test_persistence_and_toggle(tmp_path):
    path = tmp_path / "favorites.json"
    assert Favorites(path).toggle("source", "game", "mod")
    saved = Favorites(path)
    assert saved.contains("source", "game", "mod")
    assert not saved.toggle("source", "game", "mod")
    assert not Favorites(path).contains("source", "game", "mod")


def test_identity_isolation(tmp_path):
    saved = Favorites(tmp_path / "favorites.json")
    saved.toggle("a", "game", "mod")
    assert not saved.contains("b", "game", "mod")
    assert not saved.contains("a", "other", "mod")


def test_corrupt_file(tmp_path):
    path = tmp_path / "favorites.json"
    path.write_text("{bad")
    assert not Favorites(path).items


def test_failed_write_does_not_change_state(tmp_path, monkeypatch):
    saved = Favorites(tmp_path / "favorites.json")
    def fail(*args):
        raise OSError("disk failure")
    monkeypatch.setattr("workmods.favorites.os.replace", fail)
    with pytest.raises(OSError):
        saved.toggle("a", "game", "mod")
    assert not saved.items
