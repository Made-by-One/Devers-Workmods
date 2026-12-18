import json
from pathlib import Path

import pytest


KEYS = """mod_updates mod_rollback mod_working mod_registry_missing mod_no_updates
mod_update_all registry_cached favorites_only favorite_toggle import_zip
import_zip_confirm job_pending job_cancel_remaining job_running job_completed
job_failed job_cancelled job_close job_history job_retry job_retry_confirm mod_recover mod_recover_none mod_recover_pick""".split()


@pytest.mark.parametrize("language", ["en", "ru", "de", "fr", "es", "zh", "uk", "pt"])
def test_v14_translations(language):
    path = Path(__file__).resolve().parents[1] / "data" / "localization" / (language + ".json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert all(isinstance(data.get(key), str) and data[key].strip() for key in KEYS)
