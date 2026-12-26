#!/usr/bin/env python3
"""Invoke a fixed set of benign Cargo tests individually, with empty user state.
Input: the matching checkout's `cargo test --locked --offline --no-run
--message-format=json` output. This is not a replacement for workspace tests.
"""
import json, os, pathlib, subprocess, sys, tempfile, time

CASES = {
    'intentosd': (
        'diagnostics::tests::dependency_exact_program_does_not_select_same_named_desktop_launcher',
        'diagnostics::tests::m2d_scenario2_static_elf_and_broken_desktop_repair_loop',
        'backend_bridge::tests::test_m1_cli_broker_bridge_executes_tool_call_and_suspends_on_pending_approval',
        'terminal_agent::tests::c2_reversible_write_requires_approval_snapshots_changeset_and_undoes_plus_redacts',
    ),
    'e2e_v0_2_m1': (
        'fixture_uses_simulated_settings_without_host_devices',
        'm1_test1_turn_engine_modularized_and_cli_broker_bridge_unifies_execution',
    ),
    'e2e_v0_2_m1_1_p0': (
        'fixture_uses_simulated_settings_without_host_devices',
        'p0_10_chat_only_allow_broker_tools_false_blocks_system_tools_identically_on_http_and_cli',
        'p0_12_pi_worker_mutates_step1_crashes_step2_coordinator_halts_native_fallback_zero_replay',
    ),
}
# Refuse a checkout that has not yet migrated the physical-setting integration fixtures.
root = pathlib.Path(__file__).resolve().parents[3]
for f in ('e2e_v0_2_m1.rs', 'e2e_v0_2_m1_1_p0.rs'):
    if 'IntentOsCore::initialize_with_simulated_settings(base, repo_root)' not in (root/'crates/intentosd/tests'/f).read_text():
        sys.exit('Unsafe to run hardware-changing integration fixtures without explicit simulation')
binaries = {}
for line in pathlib.Path(sys.argv[1]).read_text().splitlines():
    row = json.loads(line)
    if row.get('reason') != 'compiler-artifact' or not row.get('executable') or not row['profile']['test']:
        continue
    name = row['target']['name']
    kind = ['lib'] if name == 'intentosd' else ['test']
    if name in CASES and row['target']['kind'] == kind and pathlib.Path(row['target']['src_path']).resolve().is_relative_to(root):
        if binaries.setdefault(name, row['executable']) != row['executable']:
            sys.exit('Ambiguous target in the Cargo manifest')
if set(binaries) != set(CASES):
    sys.exit('Manifest missing required targets, or targets were built for a different checkout')
failed = []
for name, cases in CASES.items():
    for case in cases:
        with tempfile.TemporaryDirectory(prefix='i-reg-') as td:
            d = pathlib.Path(td)
            for k in ('h', 't', 'r', 'c', 'd', 's', 'k'):
                (d/k).mkdir(mode=0o700)
            env = dict(PATH='/usr/bin:/bin', HOME=str(d/'h'), TMPDIR=str(d/'t'),
                       XDG_RUNTIME_DIR=str(d/'r'), XDG_CONFIG_HOME=str(d/'c'), XDG_DATA_HOME=str(d/'d'),
                       XDG_STATE_HOME=str(d/'s'), XDG_CACHE_HOME=str(d/'k'), XDG_DATA_DIRS='/nonexistent',
                       LC_ALL='C.UTF-8', GSETTINGS_BACKEND='memory', GIT_CONFIG_NOSYSTEM='1',
                       DBUS_SYSTEM_BUS_ADDRESS='unix:path='+str(d/'r'/'no-system'),
                       DBUS_SESSION_BUS_ADDRESS='unix:path='+str(d/'r'/'no-session'),
                       PIPEWIRE_REMOTE=str(d/'r'/'no-pipewire'), PULSE_SERVER='unix:'+str(d/'r'/'no-pulse'))
            start = time.monotonic()
            proc = subprocess.run([binaries[name], case, '--exact', '--test-threads=1'], env=env,
                                  cwd=d/'t', text=True, capture_output=True, timeout=120)
            ok = proc.returncode == 0 and '1 passed; 0 failed' in proc.stdout
            print(f'{case}: {"PASS" if ok else "FAIL"} ({time.monotonic()-start:.2f}s)', flush=True)
            if not ok:
                failed.append(case)
                print(proc.stdout[-2500:], proc.stderr[-1000:])
                if case == 'fixture_uses_simulated_settings_without_host_devices':
                    sys.exit('Fixture preflight failed: refusing to run settings scenarios')
sys.exit(bool(failed))
