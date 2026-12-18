"""Workmods is the only writer of local mod state. No credentials in snapshots."""
import json
import os
from pathlib import Path
import tempfile

from .game_lock import acquire, bridge_dir, valid_id
from .storage import (StorageError, disable_mod, enable_mod, scan_disabled_mods,
                      scan_installed_mods)


def snapshot(config, game_id, profiles):
    if not valid_id(game_id):
        raise ValueError("Invalid game ID")
    root = config.install_dir_for(game_id).resolve()
    enabled = {m.mod_id for m in scan_installed_mods(root, game_id)}
    disabled = {m.mod_id for m in scan_disabled_mods(root, game_id)}
    matching = [p.name for p in profiles.collection.profiles.values()
                if p.game_id == game_id and set(p.enabled) == enabled
                and set(p.disabled) == disabled]
    names = sorted(p.name for p in profiles.collection.profiles.values()
                   if p.game_id == game_id and len(p.name) <= 80 and p.name.isprintable())
    return {"schema_version": 1, "game_id": game_id, "mods_root": str(root),
            "profiles": names[:100],
            "enabled_count": len(enabled), "disabled_count": len(disabled),
            "profile": matching[0] if len(matching) == 1 else ""}


def publish(config, game_id, profiles):
    data = snapshot(config, game_id, profiles)
    root = bridge_dir()
    root.mkdir(parents=True, exist_ok=True)
    dest = root / (game_id + ".json")
    payload = json.dumps(data, ensure_ascii=False)
    if dest.exists() and dest.read_bytes() == payload.encode():
        return data
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as handle:
        temp = Path(handle.name)
        handle.write(payload.encode())
    try:
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)
    return data


def apply_profile(config, game_id, profiles, name):
    profile = profiles.get(name)
    if profile is None or profile.game_id != game_id:
        raise ValueError("Profile does not belong to this game")
    root = config.install_dir_for(game_id)
    if set(profile.enabled) & set(profile.disabled):
        raise ValueError("Conflicting profile entries")
    if not valid_id(game_id):
        # Local pre-v2 profiles, including 'default', are never shared.
        from .storage import apply_mod_state
        apply_mod_state(root, enabled=profile.enabled, disabled=profile.disabled)
        return {}
    with acquire(game_id):
        undo = []
        try:
            for ids, move, revert, desired in (
                (profile.disabled, disable_mod, enable_mod, root / ".workmods-disabled"),
                (profile.enabled, enable_mod, disable_mod, root),
            ):
                for mod_id in ids:
                    if move(root, mod_id):
                        undo.append((revert, mod_id))
                    elif not (desired / mod_id).is_dir():
                        raise StorageError(f"Mod missing: {mod_id}")
            return publish(config, game_id, profiles)
        except Exception:
            for revert, mod_id in reversed(undo):
                revert(root, mod_id)
            raise
