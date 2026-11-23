import os
import sys
from pathlib import Path

# Try to load .env file if it exists
env_path = Path(__file__).parent / '.env'
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            if line.strip() and not line.startswith('#'):
                key, value = line.strip().split('=', 1)
                os.environ[key] = value

def get_required_env(key, description):
    """Get required environment variable or exit with error"""
    value = os.getenv(key)
    if not value:
        print(f"ERROR: Required environment variable '{key}' not set")
        print(f"This should contain: {description}")
        print("Please check your .env file or set the environment variable")
        sys.exit(1)
    return value

def get_optional_env(key, default, description):
    """Get optional environment variable with default"""
    return os.getenv(key, default)

# Home Assistant tokens - REQUIRED
HA_TOKENS = {
    "prod": get_required_env('HA_TOKEN_PROD', 'Home Assistant production API token'),
    "morgspi": get_required_env('HA_TOKEN_MORGSPI', 'Home Assistant morgspi API token'), 
    "mudderpi": get_required_env('HA_TOKEN_MUDDERPI', 'Home Assistant mudderpi API token'),
}

# OPNsense API credentials - REQUIRED
OPNSENSE_API_KEY = get_required_env('OPNSENSE_API_KEY', 'OPNsense API key')
OPNSENSE_API_SECRET = get_required_env('OPNSENSE_API_SECRET', 'OPNsense API secret')

# MQTT credentials - with sensible defaults
MQTT_BROKER = get_optional_env('MQTT_BROKER', 'mosquitto-prod.goepp.net', 'MQTT broker hostname')
MQTT_USERNAME = get_required_env('MQTT_USERNAME', 'MQTT username')
MQTT_PASSWORD = get_required_env('MQTT_PASSWORD', 'MQTT password')

# Proxmox API credentials - REQUIRED
PROXMOX_API_TOKEN = get_required_env('PROXMOX_API_TOKEN', 'Proxmox API token (format: user@realm!tokenid=uuid)')

# Proxmox node used to read available package versions (any one cluster node)
PROXMOX_APT_VERSIONS_URL = get_optional_env('PROXMOX_APT_VERSIONS_URL', 'https://pve11.goepp.net:8006', 'Base URL of the Proxmox node used for apt version checks')
PROXMOX_APT_VERSIONS_NODE = get_optional_env('PROXMOX_APT_VERSIONS_NODE', 'pve11', 'Node name of the Proxmox node used for apt version checks')

# Tailscale API credentials - REQUIRED for Tailscale checking
TAILSCALE_ACCESS_TOKEN = get_optional_env('TAILSCALE_ACCESS_TOKEN', None, 'Tailscale API access token for device management')
TAILSCALE_TAILNET = get_optional_env('TAILSCALE_TAILNET', None, 'Tailscale tailnet name (e.g., example.com)')

# Graylog API credentials - OPTIONAL (fallback to basic auth if not provided)
GRAYLOG_TOKENS = {}
# Individual instance tokens can be set in environment variables
graylog_prod_token = get_optional_env('GRAYLOG_TOKEN_PROD', None, 'Graylog production API token')
if graylog_prod_token:
    GRAYLOG_TOKENS['graylog-prod'] = graylog_prod_token

# Fallback basic auth credentials for Graylog
GRAYLOG_USERNAME = get_optional_env('GRAYLOG_USERNAME', None, 'Graylog username for basic auth')
GRAYLOG_PASSWORD = get_optional_env('GRAYLOG_PASSWORD', None, 'Graylog password for basic auth')

# UniFi Network credentials - OPTIONAL (for version checking)
UNIFI_NETWORK_API_KEY = get_optional_env('UNIFI_NETWORK_API_KEY', None, 'UniFi Network API key for authentication')

# Syncthing API credentials - OPTIONAL (for version checking)
SYNCTHING_API_KEYS = {}
# Individual instance API keys can be set in environment variables
syncthing_prod_key = get_optional_env('SYNCTHING_API_KEY_PROD', None, 'Syncthing production API key')
if syncthing_prod_key:
    SYNCTHING_API_KEYS['prod'] = syncthing_prod_key

# AWX base URL (upgrade job/workflow launches)
AWX_BASE_URL = get_optional_env('AWX_BASE_URL', 'https://awx-prod.goepp.net', 'AWX base URL')

# AWX API credentials - OPTIONAL (for version checking)
AWX_API_TOKENS = {}
# Individual instance API tokens can be set in environment variables
awx_prod_token = get_optional_env('AWX_API_TOKEN_PROD', None, 'AWX production API token')
if awx_prod_token:
    AWX_API_TOKENS['prod'] = awx_prod_token

# Uptime Kuma credentials - OPTIONAL (for version checking)
UPTIME_KUMA_USERNAME = get_optional_env('UPTIME_KUMA_USERNAME', None, 'Uptime Kuma username')
UPTIME_KUMA_PASSWORD = get_optional_env('UPTIME_KUMA_PASSWORD', None, 'Uptime Kuma password')

# GitHub API credentials - OPTIONAL (for rate limit avoidance)
GITHUB_API_TOKEN = get_optional_env('GITHUB_TOKEN', None, 'GitHub personal access token for API rate limit avoidance')

# SQLite database file (application state + upgrade transaction history)
DATABASE_PATH = get_optional_env('DATABASE_PATH', str(Path(__file__).parent / 'data' / 'version_manager.db'), 'Path to SQLite database file')

# k3s-config repository root (for manifest-based upgrades)
K3S_CONFIG_FOLDER = get_optional_env('K3S_CONFIG_FOLDER', '/Users/dang/Development/k3s-config', 'Path to k3s-config repository root')