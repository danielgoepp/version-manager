import json
import time
import requests
import config
from .utils import http_get

CHECK_TIMEOUT = 120


def refresh_firmware_status(url, auth):
    # /firmware/status only returns the result cached by the last check, so start
    # a fresh one (same as the GUI's "Check for updates") and wait for it to finish.
    try:
        requests.post(f"{url}/api/core/firmware/check", auth=auth, json={}, timeout=15).raise_for_status()
    except requests.RequestException:
        return False
    deadline = time.monotonic() + CHECK_TIMEOUT
    while time.monotonic() < deadline:
        progress = http_get(f"{url}/api/core/firmware/upgradestatus", auth=auth, timeout=15)
        if progress and progress.get('status') != 'running':
            return True
        time.sleep(2)
    return False

def get_opnsense_version(instance, url=None):
    if not url:
        print(f"  {instance}: No URL configured")
        return None
        
    auth = (config.OPNSENSE_API_KEY, config.OPNSENSE_API_SECRET)
    
    info_url = f"{url}/api/core/firmware/info"
    info_data = http_get(info_url, auth=auth, timeout=15)
    if not info_data:
        print(f"  {instance}: Error getting version info")
        return None
        
    current_version = info_data.get('product_version')
    if not current_version:
        print(f"  {instance}: product_version missing from firmware info response")
        return None
    full_version = info_data.get('product_version_string') or current_version
    print(f"  {instance}: Current version {current_version} (full: {full_version})")
    
    if not refresh_firmware_status(url, auth):
        print(f"  {instance}: Firmware check failed or did not finish within {CHECK_TIMEOUT}s; using cached status")

    status_url = f"{url}/api/core/firmware/status"
    status_data = http_get(status_url, auth=auth, timeout=15)
    if not status_data:
        print(f"  {instance}: Could not check for updates")
        return {'current_version': current_version, 'full_version': full_version,
               'firmware_update_available': False, 'update_details': ''}
    
    if status_data.get('status') == 'update':
        upgrade_packages = status_data.get('upgrade_packages', [])
        for pkg in upgrade_packages:
            if pkg.get('name') == 'opnsense':
                full_version = pkg.get('new_version', current_version)
                break
        print(f"  {instance}: Updates available")
        return {'current_version': current_version, 'full_version': full_version,
               'firmware_update_available': True, 'update_details': json.dumps(status_data)}
    elif status_data.get('status') in ('ok', 'none'):
        print(f"  {instance}: Up to date")
    else:
        print(f"  {instance}: Status unknown ({status_data.get('status')})")
        
    return {'current_version': current_version, 'full_version': full_version,
           'firmware_update_available': False, 'update_details': json.dumps(status_data)}