"""Offline browser regression. Requires Python Playwright and Chromium."""
import os
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ASSETS = Path(__file__).resolve().parents[1] / "crates/intentosd/src/web_ui/assets"
calls, errors = [], []


def respond(route):
    req = route.request
    path = urlsplit(req.url).path
    if path == "/api/rpc":
        body = req.post_data_json
        params = body.get("params", {})
        action = params.get("action", body["method"])
        calls.append(action)
        if action == "send_quick_chat_turn":
            assert params["payload"]["incognito"]
            return route.abort()
        return route.fulfill(json={"id": body["id"], "ok": True, "result": {}})
    if path == "/api/turn-events":
        return route.fulfill(content_type="text/event-stream", body="")
    asset = (ASSETS / ("index.html" if path == "/" else path.removeprefix("/assets/"))).resolve()
    if ASSETS in asset.parents and asset.is_file():
        return route.fulfill(path=asset, content_type=mimetypes.guess_type(asset)[0])
    route.fulfill(status=404)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = browser.new_page(reduced_motion="reduce")
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.route("**/*", respond)
    page.goto("http://localhost/", wait_until="networkidle")
    page.set_default_timeout(3000)
    for width in [360, 1080, 1280]:
        page.set_viewport_size({"width": width, "height": 800})
        bounds = page.evaluate("""() => [...document.querySelectorAll('.qc-header button')].map(
          b => [b.id,b.getBoundingClientRect().left,b.getBoundingClientRect().right])""")
        assert all(x >= 0 and y <= width for _, x, y in bounds), bounds
    page.set_viewport_size({"width": 360, "height": 800})
    page.click("#btn-engine-pill")
    page.click("#qc-eco")
    assert page.eval_on_selector("#quick-chat-dialog", "e=>getComputedStyle(e).backdropFilter") == "none"
    page.click("#btn-engine-pill")
    page.click("#btn-incognito")
    calls.clear()
    page.evaluate("() => window.__INTENTOS_APP__.sendTurn('如何暂停音乐？最近的文件')")
    assert calls.count("send_quick_chat_turn") == 1 and set(calls) <= {
        "send_quick_chat_turn", "poll_turn_events"
    }, calls
    page.click(".qc-verification button")
    assert calls[-1] == "poll_turn_events", calls
    page.click("#btn-incognito")
    assert page.evaluate("() => window.__INTENTOS_APP__.turns.length") == 0
    assert not page.evaluate("() => window.__INTENTOS_APP__.inputHistory.length")
    page.evaluate("""async () => {
      const app = window.__INTENTOS_APP__;
      const {renderPreview,renderMarkdown,splitThinkAndReply} = await import('/assets/js/markdown-renderer.js');
      const el = document.createElement('div');
      for (const text of ['<thi','<think>隐藏','<think>隐藏</think>']) {
        renderPreview(el,text);
        if (el.textContent) throw Error(el.textContent);
      }
      const example = '`<think>示例</think>`';
      if (splitThinkAndReply(example).reply !== example) throw Error('literal code');
      const md = '第一段\\n\\n第二段';
      renderPreview(el,md);
      const old = el.firstChild;
      renderPreview(el,md+'更多');
      if (old !== el.firstChild) throw Error('stable paragraph replaced');
      renderMarkdown(el, md);
      const ref = document.createElement('div');
      renderMarkdown(ref, md);
      if (el.innerHTML !== ref.innerHTML) throw Error('final render');
    }""")
    # Keep the transport entirely in page memory for deterministic race tests.
    page.evaluate("""async () => {
      const app = window.__INTENTOS_APP__;
      const replies = [];
      const actions = [];
      window.EventSource = class extends EventTarget {
        constructor() { super(); window.bus = this; }
        close() { this.closed = true; }
      };
      window.fetch = (_, opts) => {
        const {params} = JSON.parse(opts.body);
        actions.push(params.action);
        return new Promise(resolve => replies.push(result => resolve(Response.json({ok:true,result}))));
      };
      const fire = (seq,delta) => window.bus.dispatchEvent(new MessageEvent('message_delta',{
        data: JSON.stringify({seq,delta,event:'message_delta'})
      }));
      const tick = () => new Promise(resolve=>requestAnimationFrame(resolve));
      const first = app.sendTurn('check');
      fire(1,'<thi'); fire(2,'nk>hidden'); fire(3,'</think>hello'); fire(3,'again');
      await tick();
      const body = document.querySelector('.qc-md-body');
      if (body.textContent.trim() !== 'hello') throw Error('duplicate stream: '+body.textContent);
      fire(5,'missing');
      if (!body.textContent.includes('同步') || !window.bus.closed) throw Error('gap');
      replies.shift()({reply_markdown:'correct',status:'completed'});
      await first;
      fire(6,'late');
      await tick();
      if (body.textContent.trim() !== 'correct') throw Error('late delta');
      const pending = app.sendTurn('approval');
      app.toggleIncognito();
      if (app.incognitoMode) throw Error('private mode changed mid-turn');
      replies.shift()({status:'awaiting_approval', pending_approval:{
        approval_id:'demo', capability_id:'file.rename', arguments:{path:'/demo/test.txt'},
        summary:'rename', nonce:'fake', digest:'fake'
      }});
      await pending;
      const scope = document.querySelector('.qc-btn-scope');
      if (!scope || scope.closest('details')?.open !== false) throw Error('scope exposed');
      document.querySelector('.qc-btn-deny').click();
      if (actions.at(-1) !== 'resume_approved_turn') throw Error('missing decision');
      replies.shift()({status:'completed',task_status:'cancelled',reply:'denied'});
      await tick();
      if (actions.join(',') !== 'send_quick_chat_turn,send_quick_chat_turn,resume_approved_turn')
        throw Error('unexpected '+actions);
      for (let i = 0; app.isBusy && i < 30; i++) await tick();
      if (app.isBusy) throw Error('stuck after denial: ' + actions);
    }""")
    assert not errors, errors
    print("PASS viewport, eco, private disconnect, read-only verification, preview, duplicate, gap, approval denial")
    browser.close()
