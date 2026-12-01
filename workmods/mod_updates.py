"""Read-only discovery of available mod updates; never modifies installed files."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from workmods.models import InstalledMod, Mod
from workmods.registry import Registry
from workmods.updater import is_newer

_VERSION = re.compile(
    r"v?\d+\.\d+(?:\.\d+)?(?:[a-d]|-(?:alpha|beta|rc)(?:\.\d+)?)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ModUpdate:
    installed: InstalledMod
    available: Mod


def find_updates(installed: Iterable[InstalledMod], registry: Registry) -> list[ModUpdate]:
    """Match exact game/mod identities, including disabled mods.

    Unknown versions and ambiguous registry identities are skipped rather than
    risking a downgrade or installing a package for a different game.
    """
    candidates: dict[tuple[str, str], list[Mod]] = {}
    for mod in registry.mods:
        candidates.setdefault((mod.game_id, mod.id), []).append(mod)
    result = []
    for local in installed:
        matches = candidates.get((local.game_id, local.mod_id), [])
        if len(matches) != 1:
            continue
        remote = matches[0]
        if not remote.is_installable:
            continue
        if not _VERSION.fullmatch(local.version.strip()) or not _VERSION.fullmatch(remote.version):
            continue
        if is_newer(remote.version, local.version):
            result.append(ModUpdate(local, remote))
    return result
