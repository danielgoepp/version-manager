# Version Manager

## Overview
SQLite-based software version monitoring system with multi-instance support for tracking various applications across the Goepp Lab infrastructure.

Note: This is for my specific infrastructure only, not a general purpose app. The only reason I make this a public repository is for reference only. If one were to take this code and try to make it work for them, significant changes would be needed to customize it. Unless of course you run the exact tech stack in the exact same way I do.

## Architecture
- **Language**: Python
- **Database**: SQLite file at `config.DATABASE_PATH` (env: `DATABASE_PATH`, default: `data/version_manager.db` inside the repo) — two tables, `applications` and `transactions` (see `src/db.py`)
- **Modular Design**: Individual checkers in `src/checkers/` directory with shared utilities
- **CLI Interface**: `check_versions.py` for command-line operations
- **Terminal UI**: `check_versions.py --tui` launches a full-screen interactive view (`src/tui/app.py`, built with Textual) on top of the same `VersionManager` — no separate data path or business logic
- **Virtual Environment**: Always use `source .venv/bin/activate`
- **Unified Kernel Checking**: Single `linux_kernel.py` handles all Linux distributions
- **API Caching**: LRU caching on GitHub and Docker Hub API calls dedupes lookups for multi-instance apps. The caches are cleared at the start of every `check_all_applications()` run, so they scope to a run, not the process — a long-lived TUI session gets fresh latest-version results on each check-all
- **Checker Dispatch**: `CURRENT_CHECKERS` in `version_manager.py` is a name-keyed registry mapping each application to its current-version checker (small adapter callables over the checker modules). Adding an app's checker is one dict entry; `ssh`/`ssh_apt` rows are dispatched by method instead of name since their names describe host classes (`rpi`, `ubuntu`, ...)
- **Security**: No shell=True in subprocess calls - all commands use list-based construction to prevent command injection
- **Concurrent Execution**: `check_all_applications()` runs checks via `ThreadPoolExecutor` (default 8 workers, `--workers` to override). Each app's output (including nested prints from checker modules, e.g. zigbee2mqtt's MQTT wait) is buffered per-thread and flushed as one atomic write, so concurrent checks can't interleave mid-line. Default output is one condensed summary line per app (`icon name (instance): current -> latest (status)`; apps that track an ESPHome library version show it inline as `2026.6.5 (lib 1.5.8)` via `format_version()`, so a library-only update doesn't look like identical versions flagged as outdated — the same formatting applies to `--list`/`--updates`/`--summary` and the TUI table); pass `--verbose` (CLI) or `verbose=True` to get the full multi-line detail block per app that `--app` single-application checks always show. If a check comes back 📋 (Latest Available) or ❓ (Unknown) — meaning the current-version lookup itself failed — or 📌 (Current Version) on a row whose `check_latest` isn't `none` — meaning the latest-version lookup failed — condensed mode also surfaces any diagnostic lines buffered ahead of the summary (e.g. a checker's `print_error` call), since those would otherwise be silently discarded; a clean ✅/⚠️ result, or 📌 on a `check_latest: none` row, still prints only the one summary line. The shared SQLite connection's write path (`update_row_data`) is guarded by `VersionManager._db_lock` (a `threading.Lock()`) since `sqlite3.Connection` isn't safe for concurrent `execute`/`commit` calls from multiple threads even with `check_same_thread=False`
- **File Logging**: All output (stdout + stderr, including tracebacks) is mirrored to `logs/version_manager.log` (gitignored, appended across runs with a `=== timestamp ===` banner per invocation) via `src/log_utils.py`. CLI invocations tee `sys.stdout`/`sys.stderr` directly (`enable_file_logging()`); the TUI instead writes into the log file from `_LogWriter` (`src/tui/app.py`) so only application-level output reaches the file, not raw Textual terminal-rendering escape codes

## Database Schema

### `applications` table
One row per `{name, instance}` pair (`UNIQUE(name, instance)`). Columns (snake_case) map to PascalCase in code via `FIELD_MAP` in `version_manager.py`:

| Column | PascalCase (code) | Description |
| ------ | ----------------- | ----------- |
| `name` | `Name` | Application identifier (lowercase, hyphenated) |
| `enabled` | `Enabled` | Boolean (stored as 0/1) to enable/disable from checks |
| `context` | `Context` | kubectl context (required for kubectl-checked rows) |
| `namespace` | `Namespace` | Kubernetes namespace override |
| `instance` | `Instance` | Instance name (e.g., prod, morgspi) |
| `type` | `Type` | Application type |
| `category` | `Category` | Category grouping |
| `version_pin` | `Version_Pin` | `latest` = no manifest pin; `pinned` = version hardcoded in manifest; other = channel pin (e.g. `beta`, `18-standard-trixie`) |
| `upgrade` | `Upgrade` | Upgrade method: `ansible-manifest` (update manifest + AWX), `ansible-helm` (update `helm_values_file` + AWX when `pinned`; AWX only when `latest`), `ansible-apt` (apt via AWX), `ansible-cr` (update manifest + kubectl apply), `ansible-esphome` (ESPHome device OTA via AWX), `ansible-llm` (LLM component upgrade via AWX), `ansible-calico` (Calico CNI operator upgrade via AWX), `ansible-uos` (UniFi OS Server firmware upgrade via AWX) |
| `extra_manifests` | `Extra_Manifests` | JSON-encoded list of extra manifest paths (relative to k3s-config root) updated alongside the main manifest during `ansible-cr` upgrades |
| `target` | `Target` | Full URL (`https://hostname:port`) |
| `esphome_key` | `Esphome_Key` | ESPHome Noise PSK (base64-encoded) for encrypted API connections |
| `github` | `GitHub` | GitHub repo path (owner/repo) |
| `dockerhub` | `DockerHub` | Docker Hub repo path (org/image) |
| `current_version` | `Current_Version` | Detected current version |
| `latest_version` | `Latest_Version` | Latest available version |
| `status` | `Status` | Status string (see Status Icons) |
| `last_checked` | `Last_Checked` | Timestamp of last check |
| `last_upgraded` | `Last_Upgraded` | Timestamp of last successful upgrade (also recorded per-event in `transactions`) |
| `check_current` | `Check_Current` | Method for current version detection |
| `check_latest` | `Check_Latest` | Method for latest version lookup |
| `helm_values_file` | `Helm_Values_File` | Path (relative to k3s-config root) to the Helm values file updated during `ansible-helm` upgrades of `pinned` apps (e.g. vault) |
| `library_github` | `Library_GitHub` | GitHub repo path for the ESPHome project library (e.g. `konnected-io/konnected-esphome`) — used by airgradient and konnected to track library version separately from ESPHome version |
| `current_library_version` | `Current_Library_Version` | Current version of the ESPHome project library running on the device |
| `latest_library_version` | `Latest_Library_Version` | Latest available version of the ESPHome project library |
| `notes` | `Notes` | Free-text notes field. The OPNsense check sets it to "Firmware update available" and clears it again once resolved (only that exact string is auto-cleared — other free text is left alone) |

### `transactions` table
One row per upgrade actually triggered (mirrors every `Last_Upgraded` write in `upgrade_rows()`), giving full history instead of a single overwritten timestamp:

| Column | Description |
| ------ | ----------- |
| `id` | Autoincrement primary key |
| `application_id` | FK to `applications.id` |
| `name`, `instance` | Denormalized so history survives even if the app row is later edited/removed |
| `upgrade_method` | The concrete method used (`ansible-manifest`, `ansible-helm`, `ansible-apt`, `ansible-cr`, `ansible-esphome`, `ansible-llm`, `ansible-calico`, `ansible-uos`) |
| `from_version`, `to_version` | `Current_Version`/`Latest_Version` at the moment the upgrade was triggered |
| `timestamp` | When the upgrade was triggered |
| `detail` | Optional free text (e.g. "covered by shared vault upgrade workflow") |

`VersionManager.log_transaction()` writes these rows; only real (non-dry-run), successfully-triggered upgrades are logged — not every version check. `VersionManager.get_transaction_history(limit=40, name="", instance="", fuzzy_name=False)` reads them back (most recent first, hard-capped at 40 by default). `name`/`instance` match exactly (case-insensitive), matching the semantics of `find_application_rows_by_name` — except `fuzzy_name=True`, which switches `name` to a substring (`LIKE`) match; used by the TUI's live filter box so a partial app name narrows results while typing instead of requiring the exact name. `VersionManager.show_history()` prints the CLI table view.

### Field Name Mapping
The codebase uses PascalCase internally; the database uses snake_case columns. The `FIELD_MAP` dict in `version_manager.py` handles bidirectional translation via `get_row_data()`/`update_row_data()`.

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

#### Current Version Methods (`check_current`)
| Method | Description | Example Applications |
| ------ | ----------- | -------------------- |
| `api` | REST API calls for version info | Web-based applications with API endpoints |
| `ssh` | SSH connections showing OS + kernel | Remote servers and systems |
| `kubectl` | Kubernetes operations (pod queries, node info) | Containerized applications in Kubernetes |
| `command` | Shell commands | Applications with command-line version output |
| `mqtt` | MQTT subscription | Applications publishing version via MQTT |

#### Latest Version Methods (`check_latest`)
| Method | Description | Example Applications |
| ------ | ----------- | -------------------- |
| `github_release` | GitHub releases API | Open source projects with GitHub releases |
| `github_tag` | GitHub tags API | Projects using Git tags for versioning |
| `docker_hub` | Docker Hub/container tags | Containerized applications on Docker Hub |
| `ssh_apt` | SSH apt update checking | Linux systems with APT package manager |
| `proxmox` | Proxmox-specific API | Proxmox virtualization platforms |
| `opnsense` | OPNsense firmware update logic — triggers a fresh firmware check (`POST /api/core/firmware/check`, polled via `/upgradestatus`, ~15s) before reading `/firmware/status`, since that endpoint only returns the result cached by the last check | OPNsense firewall systems |
| `tailscale` | Tailscale device update tracking | Tailscale VPN networks |
| `helm_chart` | Helm chart app version | Applications distributed via Helm |
| `unifi_network` | UniFi Network community GraphQL API | UniFi Network Application |
| `unifi_os_server` | UniFi Network community GraphQL API | UniFi OS Server firmware |
| `graylog_compat` | Graylog compatibility matrix | OpenSearch version compatible with Graylog |
| `none` | No latest version checking | Applications without available update sources |

#### Source Preference Logic
- **Docker Hub Priority**: When both GitHub and DockerHub fields are populated, system prefers Docker Hub for latest version
- **Automatic Fallback**: Falls back to GitHub if Docker Hub check fails or returns no result
- **Repository Flexibility**: Both GitHub and DockerHub fields can be populated regardless of `check_latest` method

### Status Icons & Meanings
- **✅ Up to Date**: Current matches latest
- **⚠️ Update Available**: Current behind latest
- **📋 Latest Available**: Only latest known (no current)
- **📌 Current Version**: Only current known (no comparison)
- **❓ Unknown**: Unable to determine

## Modular Architecture

### Checker Organization
- **Individual modules**: Each service type has its own file in `src/checkers/`
- **Shared utilities**: Common HTTP helper functions in `src/checkers/utils.py`
- **Clean imports**: Main manager imports from modular checkers
- **Key modules**:
  - `src/checkers/base.py`: Base classes (KubernetesChecker, APIChecker)
  - `src/checkers/github.py`: GitHub release and tag API functions
  - `src/checkers/kubectl.py`: Kubernetes-based version checkers
  - `src/checkers/dockerhub.py`: Docker Hub tag lookups (with beta support)
  - `src/checkers/utils.py`: Shared utilities (HTTP requests, version parsing, error handling)

## Configuration Patterns

### Repository Field Management
- **Separate fields**: GitHub and DockerHub repository paths in dedicated columns
- **GitHub field**: `owner/repository-name` format
- **DockerHub field**: `organization/image-name` format
- **Direct usage**: Field values used by checkers based on `check_latest` method without hardcoding

### URL Handling
- **Rows store complete URLs**: Full URLs with https:// protocols in `target` column
- **Direct usage**: URLs passed directly to HTTP request functions
- **Format**: `https://hostname.domain.com` or `https://ip-address:port`

### Configuration Management
- **config.py**: Centralized configuration and credential storage (loads `.env` file)
- **Database**: `config.DATABASE_PATH` (env: `DATABASE_PATH`, default: `data/version_manager.db` inside the repo)
- **MQTT**: `config.MQTT_BROKER`, `config.MQTT_USERNAME`, `config.MQTT_PASSWORD`
- **Proxmox**: `config.PROXMOX_API_TOKEN` (required; format `user@realm!tokenid=uuid`); `config.PROXMOX_APT_VERSIONS_URL`/`config.PROXMOX_APT_VERSIONS_NODE` (env-overridable, default `https://pve11.goepp.net:8006`/`pve11`) pick the cluster node whose apt data is used for latest-version checks
- **Home Assistant**: `config.HA_TOKENS` dictionary by instance
- **OPNsense**: `config.OPNSENSE_API_KEY`, `config.OPNSENSE_API_SECRET`
- **AWX**: `config.AWX_API_TOKENS` dict by instance (env: `AWX_API_TOKEN_PROD`, etc.); `config.AWX_BASE_URL` (env: `AWX_BASE_URL`, default `https://awx-prod.goepp.net`)
- **k3s-config**: `config.K3S_CONFIG_FOLDER` (env: `K3S_CONFIG_FOLDER`, default: `/Users/dang/Development/k3s-config`) — root of the k3s manifest repository used for pinned-version upgrades
- **GitHub API**: `config.GITHUB_API_TOKEN` for rate limit avoidance (60/hour unauthenticated vs 5,000/hour authenticated)
- **Tailscale**: `config.TAILSCALE_ACCESS_TOKEN`, `config.TAILSCALE_TAILNET`
- **Graylog**: `config.GRAYLOG_TOKENS` dict by instance, `config.GRAYLOG_USERNAME`/`config.GRAYLOG_PASSWORD`
- **UniFi Network**: `config.UNIFI_NETWORK_API_KEY`
- **Syncthing**: `config.SYNCTHING_API_KEYS` dict by instance
- **Uptime Kuma**: `config.UPTIME_KUMA_USERNAME`, `config.UPTIME_KUMA_PASSWORD`

### AWX Upgrade Integration
- **AWX base URL**: `config.AWX_BASE_URL` (env: `AWX_BASE_URL`, default `https://awx-prod.goepp.net`). All launches go through one `_launch_awx_job()` helper in `src/checkers/upgrade.py` (the per-method `trigger_awx_*` functions are thin wrappers over it). Job template IDs: k3s Application Update 32, ESPHome 31, server apt upgrade 47, LLM component upgrade 48, UniFi OS Server upgrade (`ui_network_upgrade`) 42; vault upgrades go through **workflow** job template 50 (`/api/v2/workflow_job_templates/`, a different endpoint than the rest)
- **No hosts matched is a failure**: Ansible exits 0 when a play matches no hosts, so AWX reports the job as `successful`. `wait_for_awx_job()` treats an empty `host_status_counts` as a failure (once `event_processing_finished` is true), so the upgrade isn't recorded. This usually means the AWX inventory hasn't been synced since the host was added. Not covered: jobs that aren't waited on (`ansible-esphome`, `ansible-uos`) and the vault workflow
- **app_name key**: Constructed as `{name}-{instance}` (e.g. `homeassistant-prod`) — **must match** the key in `k3s_applications.yml`
- **extra_vars**: Sent as a JSON string: `{"extra_vars": "{\"app_name\": \"homeassistant-prod\"}"}`
- **AWX survey**: Uses free `text` type — no hardcoded allowlist, accepts any app_name
- **AWX trigger**: Automatic when `upgrade` is `ansible-manifest` or `ansible-helm`; no separate `awx` field needed
- **`ansible-manifest`** upgrade method: updates the manifest file in k3s-config repo (git add/commit/push), then triggers AWX
- **Manifest already at latest is not a skip**: if the manifest/values file already holds `Latest_Version` (a prior run bumped it but the push or AWX launch failed), `_update_version_in_file()` returns success and the upgrade continues — `git_commit_push_manifest()` still runs `git push` even with nothing new to commit (pushing any stranded local commit), then AWX/kubectl apply fires. Previously this case silently skipped the upgrade, leaving the app stuck at `Update Available` until `--force`
- **`ansible-helm`** upgrade method: behavior depends on `version_pin`. For `latest`: triggers AWX directly, no manifest update. For `pinned`: first updates the file at `helm_values_file` (git add/commit/push, same shape as `ansible-manifest`), then triggers AWX — **except** for `app_name == "vault"`, which instead triggers the dedicated AWX vault-upgrade **workflow** (template 50) via `trigger_vault_upgrade_workflow()`. Vault's `k8s` and `prod` instances share one Helm values file/release, so vault rows are **deferred**: each instance's values update is committed/pushed during the loop, then the workflow fires exactly once at the end of the run (`upgrade_rows()` collects them in `vault_pending`) — this holds no matter how the rows were selected (CLI or TUI multi-select) and guarantees the workflow only runs after every instance's version bump is pushed. All covered rows get `Last_Upgraded` + a transaction; rows beyond the first carry `detail: "covered by shared vault upgrade workflow"`
- **`ansible-llm`** upgrade method: triggers AWX job template 48 with `extra_vars={"llm_upgrade_component": <app_name>}` via `trigger_awx_llm_upgrade()`
- **`ansible-esphome`** upgrade method: triggers AWX job template 31 (does not wait for job completion due to long compile times). Target selection is run-scoped: if the run contains **every** enabled instance of the app, one job fires with the base `target_pattern` (covering all devices; remaining rows are logged as covered); otherwise each row in the run fires its own targeted `{target}-{instance}` job. Base targets come from `esphome_target_map` (e.g. `konnected` → `garage-door-opener`)
- **`ansible-apt`** upgrade method: triggers AWX job template 47 (server apt upgrade). For k3s servers (`category: Kubernetes`), a **reboot-only** pending update (`latest_version` == `0 packages + kernel` or `0 packages + reboot`) is skipped — those nodes reboot via separate orchestration, and a plain `apt upgrade` holds back the new kernel anyway. k3s servers still upgrade when real packages are pending (`N packages`, `N packages + kernel` or `N packages + reboot`); the playbook never reboots them, so a needed reboot is left for the cluster upgrade playbook. Other servers do reboot when the upgrade requires it. `--force` bypasses this skip.
- **`ansible-calico`** upgrade method: triggers AWX job template 32 (same K3s Application Update template, not a separate one) with `app_name=calico` plus a second extra_var `calico_target_version=v<Latest_Version>` (`v` prefix added since `Latest_Version` is stored without it, GitHub-release-style). Routes through `k3s_applications.yml`'s `calico` entry (`deployment_method: calico-operator`) → `tasks/k3s-update-calico.yaml` in the ansible repo, which applies the versioned Tigera operator CRDs/manifest server-side and waits for `TigeraStatus` to report `Available`. No local k3s-config manifest is updated — the manifest URLs are computed from `calico_target_version` at runtime, so this method skips the manifest-update/git-commit step entirely. Exception to the `{name}-{instance}` `k3s_applications.yml` keying convention: the entry is keyed as plain `calico` (single instance, no suffix)
- **`ansible-uos`** upgrade method: triggers AWX job template 42 (`ui_network_upgrade`) with no `extra_vars` (self-contained playbook/inventory); fires once, does not wait for job completion. Used for `ui-network` instance `uos` only (the `application` instance remains `Manual`)
- **`--force`** flag: skips version comparison and manifest file update, goes straight to AWX trigger
- **k3s_applications.yml**: All entries are individual `manifest` or `helm` entries — no `manifest-multi` looping. Each entry is `{name}-{instance}` keyed independently (except `calico`, see above)

### Kubernetes Integration
- **Context-aware**: kubectl context per application via `context` column. Required for every kubectl-checked row: `_kubectl_checker` in `version_manager.py` refuses to run a check without one (prints an error, returns `None`), since kubectl would otherwise silently query whichever cluster is currently active
- **Namespace-aware**: Namespace per application via `namespace` column
- **Pod discovery**: `kubectl get pods` with JSON output parsing
- **Command execution**: `kubectl exec` for version commands

## Version Parsing Patterns

### GitHub Releases
- Remove 'v' prefix: `v1.5.0` → `1.5.0`
- Use `tag_name` from latest release API

### Application-Specific Parsing
- **Telegraf**: `Telegraf 1.35.4 (git: HEAD@c93eb6a0)` → `1.35.4`
- **K3s**: `v1.33.2+k3s1` → `1.33.2+k3s1`
- **Kopia**: Strip build info after version number
- **ESPHome**: JSON response with version field
- **pgAdmin**: `dpage/pgadmin4:9.16` → `9.16` (Docker Hub tag; `check_latest: docker_hub`, current version also read from the running container image tag)
- **PostgreSQL**: `PostgreSQL 17.2 (Debian...)` → `17.2` (SQL query parsing)
- **CloudNativePG**: `ghcr.io/cloudnative-pg/cloudnative-pg:1.25.0` → `1.25.0` (container image tag)
- **Grafana**: `{"version":"12.0.2",...}` → `12.0.2` (internal health API JSON parsing; the `mcp` instance instead reads `grafana/mcp-grafana:0.17.2` → `0.17.2` from the running container image tag, see Multi-Instance Support above)
- **Vault**: `hashicorp/vault:1.18.4` / `hashicorp/vault-k8s:1.7.5` → `1.18.4` / `1.7.5` (running container image tag, not an API call — `src/checkers/vault.py`)
- **SearXNG** (`n8n` instance `searxng-prod`): `ghcr.io/searxng/searxng:2026.11.21-c6ee3e9fd` → `2026.11.21-c6ee3e9fd` — the **whole** tag is the version, since the commit suffix is required for a pullable image (a bare date would make the manifest upgrade write an invalid tag) and several builds share a date. Latest comes from `get_dockerhub_latest_dated_tag()` (`src/checkers/dockerhub.py`, newest by date then push time), selected for repos listed in `DATED_TAG_DOCKERHUB_REPOS` in `version_manager.py`. SearXNG publishes near-daily, so this row will usually show Update Available
- **Hermes Agent** (`hermes`): `nousresearch/hermes-agent:v1.0.3` → `1.0.3` (running image tag; the manifest bump keeps the `v`). Latest uses `github_release` on `NousResearch/hermes-agent` with the `dockerhub` column left empty on purpose: the repo pushes ~10 canary/rc/arch/`-desktop` tags per build, so the first 100-tag Docker Hub page covers only a few days and can miss the last release. GitHub flags canaries as prereleases, which `/releases/latest` skips
- **n8n sandbox** (`n8n` instance `sandbox-prod`): `ghcr.io/n8n-io/n8n-sandbox-service-api:1.8.1` → `1.8.1`; latest from Docker Hub `n8nio/n8n-sandbox-service-api` (same tags as ghcr). Not GitHub: its releases are tagged `service/vX.Y.Z` alongside `-staging` builds

### MQTT Version Discovery
- **Topic pattern**: `{instance}/bridge/info`
- **JSON payload**: Extract `version` field
- **Timeout**: 2-second wait for message

### SSH-based Kernel Checking (ssh_apt method)
- **current_version**: Shows "OS Name - Kernel Version" (e.g. "Ubuntu 24.04.3 LTS - 6.8.0-79-generic")
- **latest_version**: `"No updates"`, or `"N packages"` / `"N packages + kernel"` / `"N packages + reboot"` (e.g. `"14 packages + kernel"`) — never the literal string "Update available". A failed check (SSH error, nonzero exit) returns `None` so the row shows 📌 Current Version instead of a false ✅ — `"No updates"` always means the check genuinely ran clean
- **Unified Logic**: Single `linux_kernel.py` handles Ubuntu and Raspberry Pi
- **Package Detection**: RPi kernel updates appear directly in `apt list --upgradable` (`raspberrypi-kernel`/`linux-image-rpi-`); Ubuntu kernel updates don't, so they're detected by comparing the running kernel against the newest kernel that any installed `linux-image-generic*` metapackage (GA `linux-image-generic` and HWE `linux-image-generic-hwe-*`) points to via `Depends:` — the kernel GRUB would boot after a reboot. Checking only `linux-image-generic` falsely flags hosts running the HWE kernel line
- **Reboot prediction**: `+ reboot` means no kernel update is pending but the upgrade is expected to leave `/var/run/reboot-required` behind: the flag already exists, a `linux-image-*` package is pending, or a pending package's installed postinst requests a reboot (e.g. `libc6`, `dbus`). It's a best guess, since a new package version can change its own scripts. `+ kernel` already implies a reboot, so the two are never combined. With nothing left to install, an existing flag shows as `0 packages + reboot` (Update Available), so a host upgraded without rebooting doesn't look finished. Hosts without `notify-reboot-required` (Raspberry Pis) only get it from an existing flag
- **LXC containers**: a running kernel ending in `-pve` means the container shares the Proxmox host's kernel and can't update it independently — always reported as no kernel update regardless of what the metapackage depends on
- **SSH session handling**: the apt check runs ssh with stdin detached (`subprocess.DEVNULL`, so it never shares the TUI's terminal) and keepalives (`ServerAliveInterval=10`, `ServerAliveCountMax=3`, so a dropped connection fails in ~30s). Hitting the 60s timeout prints how many bytes of output had arrived, which separates a slow host from a session that stalled after finishing
- **apt update**: Runs `sudo -n apt-get update -q > /dev/null 2>&1` silently before `apt list --upgradable` to ensure fresh package data

## Shell Autocomplete
Tab completion for `--app` and `--instance` is provided via `argcomplete`. The registration line lives in `~/.zshrc`:
```zsh
eval "$(/Users/dang/Development/version-manager/.venv/bin/register-python-argcomplete check_versions.py)"
```
`--instance` completions are filtered to the selected `--app` when both are provided.

## Terminal UI
`check_versions.py --tui` (or `check_versions.py` with no arguments at all — `main()` in `check_versions.py` sets `args.tui = True` when `len(sys.argv) == 1`) launches a full-screen Textual app (`src/tui/app.py`) that wraps `VersionManager` — it calls the exact same `check_all_applications()` / `upgrade_rows()` methods the CLI path uses, no parallel logic. It starts in an "Updates" view (only apps with `status: Update Available`), which is a read filter over `vm.notes`, not a separate data source.
- **Navigation**: `↑`/`↓` moves the DataTable cursor; `Space` toggles selection (marked with `✓`) on the highlighted row; `a` selects/deselects all currently visible rows
- **`v`**: cycles through "Updates" → "All Applications" → "Disabled" views (in that order). "Disabled" shows only apps with `enabled: False`, overriding the usual enabled-only filter applied to the other two views
- **`c`**: runs a full check-all (`vm.check_all_applications()`, condensed one-line-per-app output since the TUI doesn't pass `verbose=True`) in a background thread; stdout from the manager (including the atomic per-app writes from `check_all_applications`'s internal worker pool) is redirected into the on-screen `RichLog` panel via `contextlib.redirect_stdout`
- **`C`** (Shift+C): rechecks only the selected rows (or the highlighted row if nothing is selected) via `vm.check_single_application(idx)` per row — avoids a full check-all just to see whether one app changed. Bound as literal `"C"`, not `"shift+c"` — most terminals send a bare capital letter for Shift+(any letter) rather than a distinct modifier combo, and Textual's `"shift+c"` binding only matches terminals using an extended keyboard protocol (e.g. Kitty), so it silently never fires in a normal terminal
- **`u`**: upgrades the selected rows via a **single** `vm.upgrade_rows(idxs)` call (no `force`, so existing skip logic for "already up to date" / reboot-only apt updates still applies); one call for the whole selection so run-scoped dedup works — selecting both vault rows fires the shared workflow once (after both values updates), and selecting every instance of an ESPHome app fires one base-pattern job. Requires confirmation via a modal dialog before running (upgrades can commit/push to the k3s-config repo and trigger AWX jobs, so confirmation is deliberate). Disabled rows in the selection are skipped with a message. After all upgrades are triggered, each affected row is automatically rechecked — since AWX upgrades run asynchronously, this recheck may still show the pre-upgrade version if the job hasn't rolled out yet; use `C` later to check again
- **`U`** (Shift+U): same flow as `u`, but calls `vm.upgrade_rows(..., force=True)`, bypassing the "already up to date" / reboot-only-apt skip checks — mirrors CLI `--upgrade --force`. Useful when a prior upgrade attempt already bumped the version but failed partway, so a plain `u` would be skipped as a no-op. Bound as literal `"U"`, not `"shift+u"`, for the same terminal-keyboard-protocol reason as `C` (see above). Same confirmation modal as `u`, with "Force upgrade" in the prompt text
- **`e`**: opens `EditScreen`, a modal form (`src/tui/app.py`) with every field from `vm.get_row_data(idx)` on the single highlighted row (`Enabled` is a `Switch`, everything else an `Input`; `Extra_Manifests` is edited as one manifest path per line). Save diffs the form against the original values and calls `vm.update_row_data(idx, updates)` with only the changed fields; Cancel/Escape discards. This is a synchronous DB write with no network/subprocess calls, so it runs on the main thread — not through `_run_background()`
- **`d`**: deletes the single highlighted row after a `ConfirmScreen` (confirm button labeled "Delete"; focus defaults to Cancel like the upgrade dialog) via `vm.delete_row(idx)`, which removes the `applications` row under `_db_lock` and pops it from `vm.notes`. Since that shifts every later index in `vm.notes`, the TUI clears `self.selected` afterward so no stale index points at the wrong row. `transactions` rows are kept (their denormalized `name`/`instance` keep history readable; `application_id` becomes dangling, which is harmless since foreign keys aren't enforced). Synchronous main-thread DB write, like `e`
- **`h`**: opens `HistoryScreen`, a full-screen modal listing rows from the `transactions` table (most recent first, hard-capped at 40 — `HISTORY_LIMIT` in `src/tui/app.py`) via `vm.get_transaction_history()` — Timestamp, Name, Instance, Method, From, To, Detail columns. Focus starts in a filter `Input` at the top; typing live-narrows results by app name (substring match, `fuzzy_name=True`) via `on_input_changed`, re-querying and clearing/repopulating the table on every keystroke. Read-only; `Escape` closes it. Not scoped to the row highlighted in the main table — it always starts unfiltered
- **`r`**: refreshes the visible list from current in-memory row state
- Long-running operations (`c`, `C`, `u`) run via `App.run_worker(..., thread=True)` since the underlying checks/upgrades are blocking network/subprocess calls; UI updates from the worker thread go through `call_from_thread`
- **Confirm dialog default**: the upgrade confirmation modal defaults focus to "Cancel" (not the destructive action) so pressing Enter without deliberately tabbing to "Upgrade" is safe
- **Background work always clears busy state**: Textual widgets treat `disabled or loading` as "non-interactive", so `table.loading = True` while a background op runs also blocks arrow-key/selection input on the DataTable. All background work goes through `_run_background()`, which wraps the call in `try/except` (logging any exception into the RichLog instead of losing it) and a `finally` that guarantees `_on_background_done()` — and therefore `table.loading = False` — always runs, even if `vm.check_single_application()` / `vm.upgrade_application()` raises. Without this, any exception (a real possibility against live infra — timeouts, unexpected API responses) permanently freezes the table with no visible error
- **Focus must be explicitly restored after background work**: Textual's `Widget.focusable` excludes any widget with `loading = True`, so during a long-running check/upgrade the DataTable becomes unfocusable and focus can drift elsewhere (e.g. to the `RichLog`, which is also focusable). Textual does not automatically restore focus once `loading` clears, so a long real-world wait (AWX jobs can poll for minutes) can leave focus stranded off the table — arrow keys then get consumed by whatever now has focus (or nothing) instead of moving the table cursor, while unrelated app-level bindings (`v`, `c`, `q`) keep working since they don't depend on which widget is focused. `_on_background_done()` explicitly calls `self.query_one(DataTable).focus()` to make the restoration deterministic instead of relying on Textual's focus-chain behavior
- **Live progress lines**: some checker code (e.g. `wait_for_awx_job` in `upgrade.py`) uses `print(..., end="")` to append dots to the same terminal line while polling. `RichLog.write()` has no such concept — every call adds a new line — so `_LogWriter` buffers any text with no trailing newline and shows it in a separate one-line `#status` `Static` widget that gets updated in place; only completed (newline-terminated) lines get appended to the scrolling `RichLog`
- **`_LogWriter` thread-safety**: `redirect_stdout` patches `sys.stdout` process-wide, not per-thread, so a stray `print()` on the app's own thread during a background operation must fall back to a direct widget write instead of `call_from_thread` (which raises if called from the app's own thread)

## Command Interface
```bash
# Check all applications
./check_versions.py --check-all

# Check all with custom worker count
./check_versions.py --check-all --workers 20

# Check all with full per-application detail instead of condensed summary lines
./check_versions.py --check-all --verbose

# Launch the interactive terminal UI (starts in Updates view)
./check_versions.py --tui

# Show summary with status counts
./check_versions.py --summary

# List all applications in table format
./check_versions.py --list

# List only applications with updates available
./check_versions.py --updates

# Show upgrade history (most recent 40 transactions)
./check_versions.py --history

# Show upgrade history filtered to one app (and optionally one instance) — reuses --app/--instance
./check_versions.py --history --app "grafana"
./check_versions.py --history --app "homeassistant" --instance prod

# Check specific application (all instances)
./check_versions.py --app "homeassistant"
./check_versions.py --app "kopia"
./check_versions.py --app "cnpg"
./check_versions.py --app "grafana"
./check_versions.py --app "vault"

# Check specific application, specific instance
./check_versions.py --app "homeassistant" --instance prod

# Use a custom database file
./check_versions.py --db /path/to/version_manager.db --check-all

# Upgrade an application (use --app with --upgrade flag)
# - version_pin='latest': triggers AWX job directly (if upgrade is ansible-manifest or ansible-helm)
# - version_pin='pinned': updates k3s manifest, then triggers AWX (if upgrade is ansible-manifest)
./check_versions.py --app "grafana" --upgrade
./check_versions.py --app "victoriametrics" --upgrade

# Upgrade a specific instance only
./check_versions.py --app "homeassistant" --instance prod --upgrade

# Dry-run upgrade (shows what would change without modifying anything)
./check_versions.py --app "grafana" --upgrade --dry-run

# Force AWX trigger even if already up to date or manifest unchanged
# For pinned: skips manifest update and goes straight to AWX
./check_versions.py --app "grafana" --upgrade --force
./check_versions.py --app "homeassistant" --instance prod --upgrade --force
```

## Development Patterns

### Adding New Applications
1. Insert a new row into the `applications` table via `sqlite3` directly (e.g. `INSERT OR REPLACE`); use lowercase no-hyphen `name` (e.g. `homeassistant` not `home-assistant`)
2. Set `check_current` and `check_latest` columns plus `target` URL
3. Populate both `github` and `dockerhub` columns when available (Docker Hub preferred automatically)
4. If the app uses AWX upgrade: set `upgrade: ansible-manifest` or `upgrade: ansible-helm`, and add a matching `{name}-{instance}` entry in `k3s_applications.yml`
5. Create or extend checker module in `src/checkers/` if needed
6. Import the checker function in `version_manager.py` and add a one-line entry to the `CURRENT_CHECKERS` registry (use the `_api_checker`/`_kubectl_checker` adapters for standard signatures)
7. Test with `--app` flag

### Repository Field Strategy
- **Populate Both**: Add both GitHub and DockerHub repositories when available
- **Docker Hub Preference**: System automatically prefers Docker Hub for containerized applications
- **Fallback Safety**: GitHub used as backup if Docker Hub fails
- **Method Independence**: `check_latest` can be `github_release`/`github_tag` while still preferring Docker Hub when both are populated

### Modular Development
- **New checker creation**: Add file to `src/checkers/` with focused functionality
- **Shared utilities**: Use `from .utils import http_get` for HTTP requests
- **Clean separation**: Keep service-specific logic in dedicated modules
- **Import pattern**: Import checker functions in `version_manager.py` and register them in `CURRENT_CHECKERS`
- **Unified approach**: `linux_kernel.py` handles all Linux distributions
- **Shared ESPHome device access**: `src/checkers/esphome_device.py` owns the aioesphomeapi connect/read logic; `ble_proxy.py`, `konnected.py`, and `airgradient.py` are thin wrappers over it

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
- **Virtual Environment**: Recreate with new Python versions for optimal compatibility (~50MB smaller without pandas)
- **SSL/TLS**: Uses system OpenSSL with urllib3 v2.5.0+ for secure HTTPS requests
- **Code Organization**: Modular architecture with optimized checker modules
- **Row Persistence**: Rows are written individually after each check (no single save-all operation); `save_workbook()` is a no-op stub for interface compatibility
- **API Efficiency**: GitHub and Docker Hub API calls are cached using @lru_cache to dedupe lookups for multi-instance apps; caches are cleared at the start of each check-all run
- **Security**: All subprocess calls use list-based command construction to prevent command injection vulnerabilities
- **Concurrency**: ThreadPoolExecutor enables parallel version checking with thread-safe row writes via threading.Lock()
- **Kubernetes Integration**: Uses kubectl JSON output parsing instead of shell pipes for better performance and security
- **Thread-safe Output**: Concurrent checks buffer stdout per thread and flush atomically to avoid interleaved output

## Critical Database Handling Rules
- **NEVER use pandas or openpyxl**: The system uses a SQLite database (`src/db.py`)
- **Column mapping**: DB columns are snake_case; code uses PascalCase via `FIELD_MAP` in `version_manager.py`, translated by `get_row_data()`/`update_row_data()`
- **`enabled`** is stored as `0`/`1`, converted to/from `bool` on read/write
- **`extra_manifests`** is stored as JSON text, converted to/from a `list` on read/write
- **In-memory shape**: `VersionManager.notes` is `[{"id": <row id>, "frontmatter": {...}}, ...]` — the TUI reads `vm.notes[idx]["frontmatter"]` directly, so this shape must be preserved by any future storage change
- **Database path**: Set via `DATABASE_PATH` env var; default is `data/version_manager.db` inside the repo (gitignored)
