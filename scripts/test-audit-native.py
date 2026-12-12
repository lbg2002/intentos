"""Exercise both desktop clients without opening a socket, spawning a player, or loading Shell."""
import json
from pathlib import Path
import runpy
import subprocess

root = Path(__file__).resolve().parents[1]
gtk = runpy.run_path(str(root / 'desktop/gtk-fallback/intentos-launcher.py'))
send = gtk['execute_chat_turn_sync']
scenarios = [
    (None, ['send_quick_chat_turn', 'poll_turn_events']),
    ({'status': 'stub'}, ['send_quick_chat_turn', 'poll_turn_events']),
    ({'reply': 'answer'}, ['send_quick_chat_turn']),
    ({'pending_approval': {'approval_id': 'demo'}}, ['send_quick_chat_turn']),
]


def mock(domain, action, payload, **kwargs):
    calls.append(action)
    assert domain == 'backend_bridge' and payload['turn_id'] == 'original'
    if action == 'poll_turn_events':
        return {'ok': True, 'result': {'task_status': 'completed'}}
    assert payload['incognito'] and payload['session_id'] is None
    if response is None:
        raise TimeoutError()
    return {'ok': True, 'result': response}


send.__globals__['call_module_rpc'] = mock
send.__globals__['call_ui_rpc'] = lambda *a, **k: (_ for _ in ()).throw(AssertionError('resubmission'))
for response, expected in scenarios:
    calls = []
    result = send('如何暂停音乐？', 'prior', None, True, 'default', 'original')
    assert calls == expected and result.get('recovery_required', False) == (len(expected) == 2)

subprocess.run(['node', '--input-type=module', '-e', """
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {runInNewContext} from 'node:vm';
const source = readFileSync('desktop/gnome-extension/extension.js', 'utf8');
const method = source.slice(source.indexOf('    async _executeQuickChatTurn('),
                            source.indexOf('    _extractApprovalScope('));
for (const [reply, expected] of JSON.parse(process.argv[1])) {
  const client = runInNewContext('({' + method + '})');
  const calls = [];
  client._incognito = true;
  client._sessionId = 'prior';
  client._moduleRpc = async (domain,action,payload) => {
    calls.push(action);
    assert.equal(domain,'backend_bridge');
    assert.equal(payload.turn_id,'original');
    if (action === 'poll_turn_events') return {task_status:'completed'};
    assert.equal(payload.session_id,null);
    assert.equal(payload.incognito,true);
    if (!reply) throw Error('lost response');
    return reply;
  };
  const result = await client._executeQuickChatTurn('如何暂停音乐？', null, 'original');
  assert.deepEqual(calls,expected);
  assert.equal(Boolean(result.recovery_required),expected.length === 2);
}
""", json.dumps(scenarios)], cwd=root, check=True)
print("PASS GTK and GNOME transport contract (4 scenarios each)")
