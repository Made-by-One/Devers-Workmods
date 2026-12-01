from workmods.mod_updates import find_updates
from workmods.models import InstalledMod, Mod
from workmods.registry import Registry


def local(version="1.0", game="game", enabled=True):
    return InstalledMod("mod", "/mods/mod", game_id=game, version=version, enabled=enabled)


def remote(version="1.1", game="game", url="https://example.com/mod.zip"):
    return Mod("mod", game_id=game, version=version, download_url=url)


def test_update_preserves_disabled_state():
    installed = local(enabled=False)
    candidate = remote()
    updates = find_updates([installed], Registry(mods=[candidate]))
    assert len(updates) == 1
    assert updates[0].installed is installed
    assert not updates[0].installed.enabled
    assert updates[0].available is candidate


def test_exact_game_identity():
    assert not find_updates([local()], Registry(mods=[remote(game="other")]))


def test_no_downgrade_or_equal_version():
    for version in ("0.9", "1.0.0", "1.0-beta"):
        assert not find_updates([local()], Registry(mods=[remote(version)]))


def test_unknown_versions_are_skipped():
    assert not find_updates([local("unknown")], Registry(mods=[remote()]))
    assert not find_updates([local()], Registry(mods=[remote("nightly")]))


def test_ambiguous_or_uninstallable_entries_are_skipped():
    assert not find_updates([local()], Registry(mods=[remote(), remote("1.2")]))
    assert not find_updates([local()], Registry(mods=[remote(url="")]))


def test_legacy_and_prerelease_versions():
    assert find_updates([local("1.3b")], Registry(mods=[remote("1.3")]))
    assert find_updates([local("1.3-rc.1")], Registry(mods=[remote("1.3-rc.2")]))
