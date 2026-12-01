# v1.4 initial audit and implementation plan

This is a preliminary source review, not a completed security audit.

## Findings
- The registry already supports legacy schema migration and game profiles.
- Client self-updates and rollback already exist; mod updates are a separate feature.
- RegistryStore caches only in memory. Add a URL-scoped persistent cache with atomic writes and explicit stale status.
- Mod identity must include game ID; Registry.mods_by_id alone is insufficient for cross-game update discovery.
- Existing CI runs Python tests and Unity SDK stub tests on pull requests.
- Configuration contains an embedded OAuth client secret and stores tokens in JSON. Rotate the exposed credential, evaluate device flow and OS credential storage before stable release. Do not copy credentials into logs.
- Review archive size limits, path validation, replacement recovery and concurrent installation before enabling bulk updates.

## Increment 1
Read-only mod update discovery and regression tests. No UI or installation changes yet. Unsupported version strings and ambiguous identities are skipped conservatively.

## Next increments
1. Integrate update discovery into installed/catalog UI and CLI.
2. Add transactional update/rollback preserving enabled state.
3. Add sequential download queue and cancellation.
4. Add persistent registry cache and offline status.
5. Add favorites and local ZIP import with existing validation.
6. Run cross-platform UI and Unity integration checks before release.
