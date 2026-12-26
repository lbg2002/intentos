#!/usr/bin/env python3
"""Run the normal six-scenario diagnostic flow without seeing host processes,
home files, system buses, hardware devices or network. Needs Ubuntu merged-/usr
and bubblewrap with usable namespaces. Takes local Cargo JSON build output."""
import json
from pathlib import Path
import subprocess
import sys

case = 'm2_test4_six_real_diagnostic_and_software_provider_scenarios'
repo = Path(__file__).resolve().parents[3]
target = 'e2e_v0_2_m2'
binaries = set()
for line in Path(sys.argv[1]).read_text().splitlines():
    r = json.loads(line)
    if (r.get('reason') == 'compiler-artifact' and r.get('executable')
        and r['profile']['test'] and r['target']['name'] == target
        and Path(r['target']['src_path']).resolve().is_relative_to(repo)):
        binaries.add(r['executable'])
if len(binaries) != 1:
    sys.exit('Missing or ambiguous diagnostic test executable for this checkout')

cmd = ['/usr/bin/bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--clearenv',
       '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
       '--symlink', 'usr/lib64', '/lib64', '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp',
       '--dir', '/etc', '--ro-bind', '/etc/ld.so.cache', '/etc/ld.so.cache',
       '--ro-bind', '/etc/os-release', '/etc/os-release', '--tmpfs', '/lab',
       '--ro-bind', str(repo), str(repo), '--ro-bind', binaries.pop(), '/lab/test', '--chdir', '/lab']
env = {'PATH':'/usr/bin:/bin', 'LC_ALL':'C.UTF-8', 'HOME':'/lab/home', 'TMPDIR':'/lab/tmp',
       'XDG_DATA_DIRS':'/usr/share', 'XDG_RUNTIME_DIR':'/lab/run', 'XDG_STATE_HOME':'/lab/state',
       'XDG_CONFIG_HOME':'/lab/cfg', 'XDG_DATA_HOME':'/lab/data', 'XDG_CACHE_HOME':'/lab/cache',
       'GSETTINGS_BACKEND':'memory', 'GIT_CONFIG_NOSYSTEM':'1',
       'DBUS_SYSTEM_BUS_ADDRESS':'unix:path=/lab/absent', 'DBUS_SESSION_BUS_ADDRESS':'unix:path=/lab/absent',
       'PULSE_SERVER':'unix:/lab/absent'}
for key, value in env.items():
    cmd.extend(['--setenv', key, value])
bootstrap = ('mkdir -m700 -p /lab/home /lab/cfg /lab/run /lab/state /lab/data /lab/cache /lab/tmp; '
             'exec /lab/test "$1" --exact --test-threads=1')
result = subprocess.run(cmd + ['--', '/bin/sh', '-ec', bootstrap, 'fixture', case],
                        timeout=90, text=True, capture_output=True)
print(result.stdout)
print(result.stderr, file=sys.stderr)
sys.exit(0 if result.returncode == 0 and '1 passed; 0 failed' in result.stdout else 1)
