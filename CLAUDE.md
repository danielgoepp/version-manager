# Version Manager

## Overview
SQLite-based software version monitoring system with multi-instance support for tracking various applications across the Goepp Lab infrastructure.

Note: This is for my specific infrastructure only, not a general purpose app. The only reason I make this a public repository is for reference only. If one were to take this code and try to make it work for them, significant changes would be needed to customize it. Unless of course you run the exact tech stack in the exact same way I do.

## Architecture
- **Database**: SQLite file at `config.DATABASE_PATH` (env: `DATABASE_PATH`, default: `data/version_manager.db` inside the repo) — two tables, `applications` and `transactions` (see `src/db.py`)
- **Terminal UI**: `check_versions.py --tui` launches a full-screen interactive view (`src/tui/app.py`, built with Textual) on top of the same `VersionManager` — no separate data path or business logic
- **Virtual Environment**: Always use `source .venv/bin/activate`
- **API Caching**: LRU caching on GitHub and Docker Hub API calls dedupes lookups for multi-instance apps. The caches are cleared at the start of every `check_all_applications()` run, so they scope to a run, not the process — a long-lived TUI session gets fresh latest-version results on each check-all
- **Checker Dispatch**: `CURRENT_CHECKERS` in `version_manager.py` is a name-keyed registry mapping each application to its current-version checker (small adapter callables over the checker modules). Adding an app's checker is one dict entry; `ssh`/`ssh_apt` rows are dispatched by method instead of name since their names describe host classes (`rpi`, `ubuntu`, ...)
- **Security**: No shell=True in subprocess calls - all commands use list-based construction to prevent command injection
- **Concurrent Execution**: `check_all_applications()` runs checks via `ThreadPoolExecutor` (default 8 workers, `--workers` to override). Each app's output (including nested prints from checker modules, e.g. zigbee2mqtt's MQTT wait) is buffered per-thread and flushed as one atomic write, so concurrent checks can't interleave mid-line. Default output is one condensed summary line per app (`icon name (instance): current -> latest (status)`; apps that track an ESPHome library version show it inline as `2026.6.5 (lib 1.5.8)` via `format_version()`, so a library-only update doesn't look like identical versions flagged as outdated — the same formatting applies to `--list`/`--updates`/`--summary` and the TUI table); pass `--verbose` (CLI) or `verbose=True` to get the full multi-line detail block per app that `--app` single-application checks always show. If a check comes back 📋 (Latest Available) or ❓ (Unknown) — meaning the current-version lookup itself failed — or 📌 (Current Version) on a row whose `check_latest` isn't `none` — meaning the latest-version lookup failed — condensed mode also surfaces any diagnostic lines buffered ahead of the summary (e.g. a checker's `print_error` call), since those would otherwise be silently discarded; a clean ✅/⚠️ result, or 📌 on a `check_latest: none` row, still prints only the one summary line. The shared SQLite connection's write path (`update_row_data`) is guarded by `VersionManager._db_lock` (a `threading.Lock()`) since `sqlite3.Connection` isn't safe for concurrent `execute`/`commit` calls from multiple threads even with `check_same_thread=False`
- **File Logging**: All output (stdout + stderr, including tracebacks) is mirrored to `logs/version_manager.log` (gitignored, appended across runs with a `=== timestamp ===` banner per invocation) via `src/log_utils.py`. CLI invocations tee `sys.stdout`/`sys.stderr` directly (`enable_file_logging()`); the TUI instead writes into the log file from `_LogWriter` (`src/tui/app.py`) so only application-level output reaches the file, not raw Textual terminal-rendering escape codes

## Where the rest lives
- Terminal UI behavior and focus/threading gotchas: `src/tui/CLAUDE.md`
- AWX upgrade methods, version parsing and apt/kernel checks: `src/checkers/CLAUDE.md`. Read it before changing `upgrade_rows()` or the checker registry in `version_manager.py`
- Column list: `src/db.py`. Settings: `config.py`. Commands: `./check_versions.py --help`

## Database Schema

### `applications` table
One row per `{name, instance}` pair (`UNIQUE(name, instance)`). Columns (snake_case) map to PascalCase in code via `FIELD_MAP` in `version_manager.py`:

| Column | PascalCase (code) | Description |
| ------ | ----------------- | ----------- |
| `context` | `Context` | kubectl context (required for kubectl-checked rows) |
| `version_pin` | `Version_Pin` | `latest` = no manifest pin; `pinned` = version hardcoded in manifest; other = channel pin (e.g. `beta`, `18-standard-trixie`) |
| `upgrade` | `Upgrade` | Upgrade method: `ansible-manifest` (update manifest + AWX), `ansible-helm` (update `helm_values_file` + AWX when `pinned`; AWX only when `latest`), `ansible-apt` (apt via AWX), `ansible-cr` (update manifest + kubectl apply), `ansible-esphome` (ESPHome device OTA via AWX), `ansible-llm` (LLM component upgrade via AWX), `ansible-calico` (Calico CNI operator upgrade via AWX), `ansible-uos` (UniFi OS Server firmware upgrade via AWX) |
| `extra_manifests` | `Extra_Manifests` | JSON-encoded list of extra manifest paths (relative to k3s-config root) updated alongside the main manifest during `ansible-cr` upgrades |
| `esphome_key` | `Esphome_Key` | ESPHome Noise PSK (base64-encoded) for encrypted API connections |
| `helm_values_file` | `Helm_Values_File` | Path (relative to k3s-config root) to the Helm values file updated during `ansible-helm` upgrades of `pinned` apps (e.g. vault) |
| `library_github` | `Library_GitHub` | GitHub repo path for the ESPHome project library (e.g. `konnected-io/konnected-esphome`) — used by airgradient and konnected to track library version separately from ESPHome version |
| `notes` | `Notes` | Free-text notes field. The OPNsense check sets it to "Firmware update available" and clears it again once resolved (only that exact string is auto-cleared — other free text is left alone) |

### `transactions` table
One row per upgrade actually triggered (mirrors every `Last_Upgraded` write in `upgrade_rows()`), giving full history instead of a single overwritten timestamp:

`VersionManager.log_transaction()` writes these rows; only real (non-dry-run), successfully-triggered upgrades are logged — not every version check. `VersionManager.get_transaction_history(limit=40, name="", instance="", fuzzy_name=False)` reads them back (most recent first, hard-capped at 40 by default). `name`/`instance` match exactly (case-insensitive), matching the semantics of `find_application_rows_by_name` — except `fuzzy_name=True`, which switches `name` to a substring (`LIKE`) match; used by the TUI's live filter box so a partial app name narrows results while typing instead of requiring the exact name. `VersionManager.show_history()` prints the CLI table view.

### Adding a New Application Row
- `name` should be lowercase with no hyphens where possible (e.g. `homeassistant` not `home-assistant`)
- The AWX app_name key is constructed as `{name}-{instance}` and **must match** the corresponding key in `k3s_applications.yml`
- New rows can be inserted directly via `sqlite3` (e.g. `INSERT OR REPLACE INTO applications (...) VALUES (...)`) — there is currently no TUI/CLI "create" flow, only `e` (edit) and `d` (delete) for existing rows

## Key Patterns

### Multi-Instance Support
Applications can have multiple instances tracked separately (one note per instance):
- **Home Assistant**: prod, morgspi, mudderpi
- **Kopia**: ssd, hdd, b2 (backup nodes)
- **Zigbee2MQTT**: zigbee11, zigbee15
- **Telegraf**: mqtt-to-vms, mqtt-to-graylog, upsd-to-vms
- **Konnected**: car, workshop
- **CNPG** (`cnpg`): doholm-prod, grafana-prod, homeassistant-prod, miniflux-prod (PostgreSQL clusters), operator (CNPG operator itself), plugin-barman-cloud (Barman Cloud plugin)
- **UniFi Network**: application (Network Application version), uos (UniFi OS Server firmware version)
- **Grafana**: prod (the Grafana server itself), mcp (the `grafana/mcp-grafana` MCP server deployment in the same namespace — separate image/deployment, current version read from the running container tag rather than the `/api/health` call the `prod` instance uses; see `get_grafana_version()` in `src/checkers/grafana.py`, which branches on `instance == "mcp"` the same way `vault.py` branches on its `k8s` instance)
- **BLE Proxy**: bedroom, garage, greatroom, studio-a, workshop
- **n8n**: prod (n8n itself; the `runners` sidecar shares its version tag, so the manifest bump covers both), sandbox-prod (Instance AI code sandbox — `n8n-sandbox-service-api`/`-runner-dind`/`-sandbox` images, one release; the checker reads the API and runner running image tags and returns `None` with an error if they differ, since mismatched versions are unsupported), searxng-prod (Instance AI web-search backend). All three are `ansible-manifest` rows in namespace `n8n`; the non-prod instances resolve to `n8n/manifests/n8n-sandbox-prod.yaml` / `n8n-searxng-prod.yaml` and AWX keys `n8n-sandbox-prod` / `n8n-searxng-prod`. `get_n8n_version_kubectl()` in `src/checkers/n8n.py` branches on instance like grafana's `mcp`. The sandbox mTLS bootstrap Job deliberately lives in a separate manifest (`n8n-sandbox-certs-prod.yaml`): a Job's pod template is immutable, so a version bump touching it would fail the AWX apply

### Check Methods (Split Architecture)
The system uses two separate fields for version checking:

#### Source Preference Logic
- **Docker Hub Priority**: When both GitHub and DockerHub fields are populated, system prefers Docker Hub for latest version
- **Automatic Fallback**: Falls back to GitHub if Docker Hub check fails or returns no result
- **Repository Flexibility**: Both GitHub and DockerHub fields can be populated regardless of `check_latest` method

## Upgrades and Kubernetes

### Kubernetes Integration
- **Context-aware**: kubectl context per application via `context` column. Required for every kubectl-checked row: `_kubectl_checker` in `version_manager.py` refuses to run a check without one (prints an error, returns `None`), since kubectl would otherwise silently query whichever cluster is currently active

## Shell Autocomplete
Tab completion for `--app` and `--instance` is provided via `argcomplete`. The registration line lives in `~/.zshrc`:
```zsh
eval "$(/Users/dang/Development/version-manager/.venv/bin/register-python-argcomplete check_versions.py)"
```
`--instance` completions are filtered to the selected `--app` when both are provided.

## Development Patterns

### Adding New Applications
1. Insert a new row into the `applications` table via `sqlite3` directly (e.g. `INSERT OR REPLACE`); use lowercase no-hyphen `name` (e.g. `homeassistant` not `home-assistant`)
2. Set `check_current` and `check_latest` columns plus `target` URL
3. Populate both `github` and `dockerhub` columns when available (Docker Hub preferred automatically)
4. If the app uses AWX upgrade: set `upgrade: ansible-manifest` or `upgrade: ansible-helm`, and add a matching `{name}-{instance}` entry in `k3s_applications.yml`
5. Create or extend checker module in `src/checkers/` if needed
6. Import the checker function in `version_manager.py` and add a one-line entry to the `CURRENT_CHECKERS` registry (use the `_api_checker`/`_kubectl_checker` adapters for standard signatures)
7. Test with `--app` flag

### No Fallback Methods Rule
- **Single method implementation**: Once a working method is identified, implement only that method with proper error handling
- **No alternative approaches**: Avoid fallback logic that tries multiple methods when the primary fails
- **Clean failure**: If the intended method fails, let it fail cleanly rather than masking issues with fallbacks
- **Explicit behavior**: Makes debugging easier and keeps code focused on the intended approach

### Error Handling
- Print descriptive error messages with instance context
- Return None for failed version checks
- Use try/except with specific error types where possible
- Set reasonable timeouts (10-15 seconds)
- All subprocess calls use list-based command construction (never shell=True)
- Thread-safe note writes using threading.Lock() for concurrent operations

## Security Considerations
- **No hardcoded credentials** in version checking logic
- **config.py pattern** for credential centralization
- **Environment variables recommended** for production (.env.example provided)
- **Never commit actual credentials** to repository

## Testing Workflow
1. **Individual app testing**: `--app "name"`
2. **Full system test**: `--check-all`
3. **Status verification**: `--summary` and `--list`
4. **Row validation**: Check timestamps and version columns via `sqlite3 data/version_manager.db` after a check

## Technical Notes
- **Python Version**: Requires Python 3.13.7+ for clean operation (no urllib3 warnings)

## Critical Database Handling Rules
- **NEVER use pandas or openpyxl**: The system uses a SQLite database (`src/db.py`)
- **Column mapping**: DB columns are snake_case; code uses PascalCase via `FIELD_MAP` in `version_manager.py`, translated by `get_row_data()`/`update_row_data()`
- **`enabled`** is stored as `0`/`1`, converted to/from `bool` on read/write
- **`extra_manifests`** is stored as JSON text, converted to/from a `list` on read/write
- **In-memory shape**: `VersionManager.notes` is `[{"id": <row id>, "frontmatter": {...}}, ...]` — the TUI reads `vm.notes[idx]["frontmatter"]` directly, so this shape must be preserved by any future storage change
- **Database path**: Set via `DATABASE_PATH` env var; default is `data/version_manager.db` inside the repo (gitignored)
