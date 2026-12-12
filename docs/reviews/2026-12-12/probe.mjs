// Run at repository root with Node 24. No network, desktop or daemon required.
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const dir = 'crates/intentosd/src/web_ui/assets/js/';
const read = name => readFileSync(dir + name + '.js', 'utf8');
const {renderMarkdown,splitThinkAndReply} = await import('data:text/javascript;base64,' +
  Buffer.from(read('markdown-renderer')).toString('base64'));
const main = read('main');
const start = main.indexOf('  async runFallbackIntentTurn(');
const end = main.indexOf('  recordTurnToMemoryHub(',start);
if (start < 0) {
  if (main.includes("'submit_intent'") || main.includes("'record_conversation_turn'"))
    throw Error('Unsafe client fallback or duplicate writer');
  if (splitThinkAndReply('<think>测试').reply) throw Error('Preview leaked');
  console.log('Legacy fallback removed. Run scripts/test-audit-web.py for live DOM and RPC assertions.');
} else {
  for (const prompt of ['最近的文件','如何暂停音乐？']) {
    const calls = [];
    const client = runInNewContext('({' + main.slice(start,end) + '})',{
      async moduleRpc(domain,action,payload) {
        calls.push([action,payload]);
        return {ok:true,result:{}};
      },
      async rpc(method,params) {
        calls.push([method,params]);
        return {aborted:true};
      }
    });
    client.incognitoMode = true;
    client.populateAssistantBubble = async () => {};
    await client.runFallbackIntentTurn(prompt,prompt,null,{},{},0,new AbortController().signal);
    console.log(prompt,JSON.stringify(calls));
  }
  const partial = '<think>测试';
  console.log('preview',splitThinkAndReply(partial).reply || partial);
}
const chunk = '**结果** abc12345\n';
function trial(batch) {
  const el = {querySelectorAll:()=>[]};
  let input = '', total = 0;
  const t = performance.now();
  for(let i=0;i<512;i+=batch) {
    input += chunk.repeat(batch);
    total += input.length;
    renderMarkdown(el,splitThinkAndReply(input).reply || input);
  }
  return {batch,total,ms:performance.now()-t,html:el.innerHTML};
}
trial(1);
const results = [1,8].map(batch=>Array.from({length:5},()=>trial(batch)).sort((a,b)=>a.ms-b.ms)[2]);
if(results[0].html !== results[1].html) throw Error('Final output differs');
for(const {batch,total,ms} of results) console.log({batch,total,medianMs:ms.toFixed(2)});
