import pytest

from workmods.registry_cache import RegistryCache


def test_roundtrip_and_source_isolation(tmp_path):
    cache = RegistryCache(tmp_path)
    cache.save("https://a.example", {"mods": [{"id": "test", "version": "1.0"}]})
    assert RegistryCache(tmp_path).load("https://a.example").mods[0].id == "test"
    assert cache.load("https://b.example") is None


def test_invalid_payload_keeps_previous(tmp_path):
    cache = RegistryCache(tmp_path)
    cache.save("a", {"mods": [{"id": "test"}]})
    with pytest.raises(ValueError):
        cache.save("a", {"error": "unavailable"})
    assert cache.load("a").mods[0].id == "test"


def test_corrupt_cache(tmp_path):
    cache = RegistryCache(tmp_path)
    cache.path("a").write_text("{broken")
    assert cache.load("a") is None


def test_legacy_registry(tmp_path):
    cache = RegistryCache(tmp_path)
    cache.save("a", [{"id": "legacy"}])
    assert cache.load("a").mods[0].id == "legacy"
