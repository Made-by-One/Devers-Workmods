import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from workmods.bridge import apply_profile, publish
from workmods.config import WorkmodsConfig
from workmods.game_lock import acquire
from workmods.models import Game
from workmods.profiles import ModProfileStore
from workmods.storage import StorageError


class BridgeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, WORKMODS_CONFIG_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(tmp.name) / "mods"
        (self.root / "theme").mkdir(parents=True)
        self.cfg = WorkmodsConfig(github_token="fake-token")
        self.cfg.add_game(Game("mbo-demo", "Demo", str(self.root)))
        self.store = ModProfileStore()
        self.store.create("Off", game_id="mbo-demo", disabled=["theme"])

    def test_apply_and_snapshot(self):
        data = apply_profile(self.cfg, "mbo-demo", self.store, "Off")
        self.assertEqual(data["profile"], "Off")
        self.assertEqual(data["profiles"], ["Off"])
        self.assertEqual(data["disabled_count"], 1)
        self.assertNotIn("fake-token", str(data))
        self.assertNotIn("github_token", self.cfg.to_dict())

    def test_rollback(self):
        self.store.create("Bad", game_id="mbo-demo", disabled=["theme", "missing"])
        with self.assertRaises(StorageError):
            apply_profile(self.cfg, "mbo-demo", self.store, "Bad")
        self.assertTrue((self.root / "theme").is_dir())

    def test_busy(self):
        with acquire("mbo-demo"), self.assertRaises(OSError):
            apply_profile(self.cfg, "mbo-demo", self.store, "Off")

    def test_reject_other_game(self):
        with self.assertRaises(ValueError):
            apply_profile(self.cfg, "another", self.store, "Off")
        with self.assertRaises(ValueError):
            publish(self.cfg, "../invalid", self.store)

    def test_legacy_token_is_removed_even_without_keyring(self):
        path = self.root / "preferences.json"
        path.write_text('{"github_token":"fake-token","language":"ru"}')
        with patch("workmods.config.CONFIG_FILE", path), patch(
                "workmods.credentials.store_token", return_value=False):
            loaded = WorkmodsConfig.load()
            self.assertEqual(loaded.github_token, "fake-token")
            self.assertEqual(loaded.language, "ru")
            self.assertNotIn("fake-token", path.read_text())
