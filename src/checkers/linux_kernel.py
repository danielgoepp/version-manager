#!/usr/bin/env python

import subprocess

_STATUS_NO_UPDATE = 'No updates'


def is_reboot_only_update(latest_version):
    # latest_version from get_latest_linux_kernel_version is "N packages",
    # "N packages + kernel" or "N packages + reboot". Zero packages means there is
    # nothing for `apt upgrade` to do: the host only needs a reboot, either into an
    # installed kernel or to finish an earlier upgrade.
    return (latest_version or "").strip() in ("0 packages + kernel", "0 packages + reboot")


def get_latest_linux_kernel_version(current_kernel, target_host):
    # Failures return None (status becomes "Current Version"), never
    # "No updates" — an unreachable host must not look up to date.
    if not target_host:
        return None
    try:
        return _check_apt_upgradable(target_host, current_kernel)
    except Exception as e:
        print(f"  Error checking apt updates: {e}")
        return None


def _check_apt_upgradable(target_host, current_kernel):
    print(f"    Checking for apt updates on {target_host}...")

    # Ubuntu delivers kernel updates as new versioned packages installed via the
    # linux-image-generic metapackage — they never appear in apt list --upgradable.
    # We detect them by comparing the metapackage's Depends to the running kernel.
    # Every installed linux-image-generic* metapackage is considered (GA and HWE,
    # e.g. linux-image-generic-hwe-24.04) and the newest kernel they depend on wins —
    # that's what GRUB boots after a reboot. Checking only linux-image-generic
    # falsely flags hosts running the HWE kernel line.
    # RPi kernels upgrade in-place and DO appear in apt list --upgradable.
    #
    # The REBOOT section lists why upgrading would leave /var/run/reboot-required
    # behind: it already exists, a kernel image is pending, or a pending package's
    # installed postinst requests a reboot (e.g. libc6). Login shells may be zsh, so
    # this avoids unquoted globs and relying on $var word splitting.
    remote_cmd = (
        'sudo -n apt-get update -q > /dev/null 2>&1; '
        'pkgs=$(apt list --upgradable 2>/dev/null); '
        'printf "%s\\n" "$pkgs"; '
        'echo "===KERNEL==="; '
        'for p in $(dpkg-query -W -f=\'${db:Status-Abbrev} ${Package}\\n\' '
        '\'linux-image-generic*\' 2>/dev/null | awk \'$1=="ii"{print $2}\'); do '
        'apt-cache show "$p" 2>/dev/null | grep "^Depends:" '
        '| grep -o \'linux-image-[0-9][^, ]*\'; '
        'done | sort -V | tail -1; '
        'echo "===REBOOT==="; '
        'if [ -e /var/run/reboot-required ]; then echo "already pending"; fi; '
        'if [ -x /usr/share/update-notifier/notify-reboot-required ]; then '
        'printf "%s\\n" "$pkgs" | grep "upgradable from" | cut -d/ -f1 '
        '| while read -r p; do case "$p" in linux-image-*) echo "$p";; '
        '*) if dpkg-query --control-show "$p" postinst 2>/dev/null '
        '| grep -q reboot-required; then echo "$p"; fi;; esac; done; fi; true'
    )

    # Keepalives make a dropped connection fail in ~30s with an ssh error instead
    # of idling until the timeout. stdin is detached so ssh never shares the
    # terminal with the TUI.
    cmd = [
        'ssh', '-o', 'ConnectTimeout=10', '-o', 'StrictHostKeyChecking=no',
        '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=3',
        target_host, remote_cmd
    ]

    try:
        result = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60
        )
    except subprocess.TimeoutExpired as e:
        # Whether output arrived separates a slow host from an ssh session that
        # stalled after the remote work was done.
        received = len(e.stdout or b'')
        print(f"    apt check on {target_host} timed out after {e.timeout}s "
              f"({received} bytes of output received)")
        return None

    if result.returncode != 0:
        print(f"    apt check on {target_host} failed: {result.stderr.strip()}")
        return None

    parts = result.stdout.split('===KERNEL===\n', 1)
    pkg_lines = [l for l in parts[0].splitlines() if l and not l.startswith('Listing')]
    kernel_section, _, reboot_section = (
        parts[1].partition('===REBOOT===') if len(parts) > 1 else ('', '', '')
    )
    kernel_section = kernel_section.strip()
    reboot_reasons = [r for r in reboot_section.splitlines() if r]

    count = len(pkg_lines)
    kernel_update = _has_kernel_update(pkg_lines, kernel_section, current_kernel)

    # With no packages pending, the only possible reason is an existing reboot flag.
    if count == 0 and not kernel_update and not reboot_reasons:
        return _STATUS_NO_UPDATE

    # A kernel update already implies a reboot, so it takes the suffix on its own.
    suffix = ''
    if kernel_update:
        suffix = ' + kernel'
    elif reboot_reasons:
        suffix = ' + reboot'
        if count:
            print(f"    Upgrade is expected to need a reboot: {', '.join(reboot_reasons)}")
        else:
            print("    Nothing to install, but a reboot is pending")
    return f"{count} packages{suffix}"


def _has_kernel_update(pkg_lines, kernel_section, current_kernel):
    # RPi: kernel packages upgrade in-place and appear directly in apt list --upgradable
    if any('raspberrypi-kernel' in l or 'linux-image-rpi-' in l for l in pkg_lines):
        return True

    # LXC containers share the Proxmox host kernel (-pve suffix); they can't update it
    if current_kernel and current_kernel.endswith('-pve'):
        return False

    # Ubuntu: compare the newest kernel the installed metapackages depend on vs the
    # running kernel. kernel_section is e.g. "linux-image-6.8.0-110-generic"
    if kernel_section and current_kernel:
        latest_kernel = kernel_section.replace('linux-image-', '')  # "6.8.0-110-generic"
        return latest_kernel != current_kernel

    return False
