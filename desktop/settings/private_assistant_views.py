"""Local, on-demand settings panels for personal context. No implicit system scan or cloud call."""
from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path

# All writes go through core policy and require exact readback. On an older
# core missing a field no write is attempted.
DOMAIN = "memory_config"
RECENT_KEYS = ("recent_file_history_enabled", "recent_file_history_all_local", "recent_file_history_roots")
CATEGORY_KEYS = ("all","document","pdf","word","spreadsheet","presentation","markdown","image","video","audio","code","archive","package","other")
CATEGORY_NAMES = ("全部类型","文档","PDF","Word","表格","演示文稿","Markdown","图片","视频","音频","代码","压缩包","安装包","其他")
MEMORY_CATEGORIES = ("identity", "preference", "project", "fact", "legacy")
MEMORY_NAMES = ("身份", "偏好", "项目", "事实", "旧条目")
IDENTITIES = ("user.name", "user.identity", "assistant.name", "assistant.identity","user.occupation")
IDENTITY_NAMES = ("我的称呼", "我的身份", "助手称呼", "助手身份","我的职业或角色")


class ViewError(ValueError):
    pass


def result(response):
    if not isinstance(response, dict) or response.get("ok") is not True:
        raise ViewError("核心未确认操作，请重新读取；未确认结果不会视为成功。")
    return response.get("result")


def config_read(rpc, keys):
    data = result(rpc("config_center", "get_domain", {"domain_key": DOMAIN}, timeout=4))
    if not isinstance(data, dict) or not isinstance(data.get("data"), dict) or not set(keys) <= data["data"].keys():
        raise ViewError("当前核心尚不支持此配置。")
    return data["data"]


def config_write(rpc, previous, changes):
    keys = tuple(changes)
    if not keys or not set(keys) <= previous.keys():
        raise ViewError("请先读取当前设置。")
    current = config_read(rpc, keys)
    expected = {k: previous[k] for k in keys}
    if any(current[k] != v for k, v in expected.items()):
        raise ViewError("设置已由其他窗口修改，请重新读取。")
    result(rpc("config_center", "update_domain", {
        "domain_key": DOMAIN, "expected_memory_config": expected, "data": changes,
    }, timeout=6))
    readback = config_read(rpc, keys)
    if any(readback[k] != v for k, v in changes.items()):
        raise ViewError("写入结果和设置读回不同，请重新读取。")
    return readback


def category_of(subject):
    if subject in IDENTITIES:
        return "identity"
    if subject.startswith("preference.fact."):return "fact"
    for prefix in ("preference.", "project.", "fact."):
        if subject.startswith(prefix):
            return prefix[:-1]
    return "legacy"


def memory_subject(category, raw):
    tag = raw.strip()
    if category == "identity":
        if tag in IDENTITIES:
            return tag
        raise ViewError("请选择身份字段。")
    if category == "legacy":
        raise ViewError("旧条目可读取、编辑及忘记；新增时请选择明确分类。")
    if not 1 <= len(tag) <= 90 or not re.fullmatch(r"[\w.-]+", tag):
        raise ViewError("主题使用简短字母、数字、汉字及点号；不包含路径或空格。")
    if category == "project" and (tag.count(".") < 1 or any(not x for x in tag.split("."))):
        raise ViewError("项目主题使用 项目标识.事实标签，例如 LensFlow.目标。")
    return category + "." + tag


def memory_rows(ui):
    rows = result(ui("list_memories", timeout=5))
    if not isinstance(rows, list):
        raise ViewError("无法读取记忆列表。")
    return [x for x in rows[:100] if isinstance(x, dict) and isinstance(x.get("id"), str)
            and isinstance(x.get("subject"), str) and isinstance(x.get("value"), str)]


def memory_save(ui, subject, value, previous=None, loaded_rows=()):
    if not value.strip() or len(value) > 2048:
        raise ViewError("记忆值需为 1–2048 字。不要保存密钥、口令或认证凭据。")
    old = next((x for x in loaded_rows if x["subject"] == subject), None)
    current = next((x for x in memory_rows(ui) if x["subject"] == subject), None)
    if previous is None and (old is not None or current is not None):
        raise ViewError("已有同名主题，请从列表选择并编辑，不会覆盖现有记忆。")
    if previous is not None and (current is None or current["id"] != previous["id"]
        or current["value"] != previous["value"] or current.get("updated_at") != previous.get("updated_at")):
        raise ViewError("记忆已更新，请重新读取后编辑。")
    expected={"kind":"existing",**{k:previous.get(k) for k in ("id","updated_at","value")}} if previous is not None else {"kind":"absent"}
    ack = result(ui("upsert_memory_checked", {"subject": subject, "value": value,"expected_memory":expected}, timeout=6))
    rows = memory_rows(ui)
    if not isinstance(ack, dict) or not any(x["id"] == ack.get("id") and x["subject"] == subject
                    and x["value"] == value for x in rows):
        raise ViewError("尚未核对保存结果，请重新读取。")
    return rows


def memory_forget(ui, previous):
    current = next((x for x in memory_rows(ui) if x["id"] == previous["id"]), None)
    if current is None or current["value"] != previous["value"] or current.get("updated_at") != previous.get("updated_at"):
        raise ViewError("记忆已经变化，请重新读取。")
    expected={"kind":"existing",**{k:previous.get(k) for k in ("id","updated_at","value")}}
    ack = result(ui("delete_memory_checked", {"id": previous["id"],"expected_memory":expected}, timeout=5))
    rows = memory_rows(ui)
    if not isinstance(ack, dict) or ack.get("deleted") is not True or any(x["id"] == previous["id"] for x in rows):
        raise ViewError("尚未确认已忘记，请重新读取。")
    return rows


def clear(box):
    while (child := box.get_first_child()) is not None:
        box.remove(child)


def text(Gtk, value="", muted=False, max_width=None):
    lbl=Gtk.Label(label=value, xalign=0, wrap=True, hexpand=True)
    if muted: lbl.add_css_class("intentos-muted-lbl")
    if max_width: lbl.set_max_width_chars(max_width)
    return lbl


def entry(Gtk, title, placeholder="", limit=0):
    e=Gtk.Entry(placeholder_text=placeholder, hexpand=True)
    if limit:e.set_max_length(limit)
    e.update_property([Gtk.AccessibleProperty.LABEL], [title])
    return e


def editor(app, Gtk, title, height=90):
    buf=Gtk.TextBuffer()
    sw,tv=app._make_scrolled_textview(buf, editable=True,min_height=height)
    tv.update_property([Gtk.AccessibleProperty.LABEL], [title])
    return sw,buf


def buf_text(buf):
    return buf.get_text(buf.get_start_iter(),buf.get_end_iter(),False)


def button(Gtk,label,fn=None,primary=False):
    b=Gtk.Button(label=label)
    if primary:b.add_css_class("intentos-primary-btn")
    if fn:b.connect("clicked",lambda *_:fn())
    return b


def work_runner(GLib, owner, status, controls):
    """Bounded workers per panel; never invoke GTK from a worker thread."""
    state={"running":False,"generation":0}
    def start(job, done):
        if state["running"]:return
        state["running"]=True
        ticket=state["generation"]
        status.set_text("正在读取或核对…")
        status.set_focusable(True);status.grab_focus()
        for w in controls:w.set_sensitive(False)
        def worker():
            try: value,error=job(),None
            except ViewError as exc:value,error=None,str(exc)
            except Exception:value,error=None,"核心暂不可用；未确认操作不会视为成功。"
            def finish():
                state["running"]=False
                if ticket!=state["generation"]:return False
                for w in controls:w.set_sensitive(True)
                if error:status.set_text(error)
                else:done(value)
                return False
            GLib.idle_add(finish)
        threading.Thread(target=worker,daemon=True).start()
    # When a compact settings page is replaced, never write to its destroyed widgets.
    def detached(*_):
        state["generation"]+=1
    owner.connect("unrealize",detached)
    return start,state


def add_memory_panel(app, Gtk, GLib, page, ui):
    card=app._make_card("长期记忆")
    card.append(text(Gtk,"身份、偏好、项目、事实。仅在允许读取长期记忆的标准对话中按需使用；无痕/临时会话不读取或写入长期记忆。记忆与提示词都不是系统操作授权。",True))
    action=Gtk.Box(spacing=8)
    reload=button(Gtk,"读取记忆")
    new=button(Gtk,"新建",primary=True)
    action.append(reload);action.append(new);card.append(action)
    picker=Gtk.DropDown.new_from_strings(["全部记忆",*MEMORY_NAMES]);picker.update_property([Gtk.AccessibleProperty.LABEL],["记忆分类筛选"])
    card.append(picker)
    lst=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
    results=Gtk.ScrolledWindow(min_content_height=105,max_content_height=255,propagate_natural_height=True)
    results.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC);results.set_child(lst);card.append(results)
    status=text(Gtk,"尚未读取记忆。")
    card.append(status)
    form=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=7,visible=False)
    type_dd=Gtk.DropDown.new_from_strings(list(MEMORY_NAMES[:4]))
    type_dd.update_property([Gtk.AccessibleProperty.LABEL],["新记忆分类"])
    identity=Gtk.DropDown.new_from_strings(list(IDENTITY_NAMES))
    identity.update_property([Gtk.AccessibleProperty.LABEL],["身份字段"])
    subject=entry(Gtk,"记忆主题","例如 editor 或 LensFlow.目标",90)
    form.append(type_dd);form.append(identity);form.append(subject)
    sw,buf=editor(app,Gtk,"记忆内容",90);form.append(sw)
    source=text(Gtk,"",True);form.append(source)
    row=Gtk.Box(spacing=7)
    save=button(Gtk,"保存并读回",primary=True);forget=button(Gtk,"忘记此项");close=button(Gtk,"取消")
    for b in (save,forget,close):row.append(b)
    form.append(row)
    confirm_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=5,visible=False)
    confirm_box.append(text(Gtk,"忘记只删除当前明确选定的长期记忆，不会删除原文件或对话。"))
    confirm=button(Gtk,"确认忘记");confirm.add_css_class("intentos-danger-btn")
    confirm_box.append(confirm);form.append(confirm_box);card.append(form);page.append(card)
    state={"rows":[],"loaded":False,"editing":None}
    def fields(*_):
        new_entry=state["editing"] is None
        i=type_dd.get_selected()
        identity.set_visible(new_entry and i==0)
        subject.set_visible(not new_entry or i!=0)
        subject.set_sensitive(new_entry)
        type_dd.set_visible(new_entry)
    def choose(item=None):
        if busy["running"]:return
        state["editing"]=item
        form.set_visible(True);confirm_box.set_visible(False)
        forget.set_visible(item is not None)
        if item:
            subject.set_text(item["subject"]);buf.set_text(item["value"])
            defined=item.get("source")
            origin={"user_explicit":"用户明确填写","confirmed_candidate":"用户确认候选"}.get(defined,defined) if isinstance(defined,str) else "核心未返回来源字段"
            source.set_text("来源："+str(origin)[:100]+" · 更新："+str(item.get("updated_at") or "未知"))
        else:
            type_dd.set_selected(0);identity.set_selected(0);subject.set_text("");buf.set_text("")
            source.set_text("来源：用户主动填写（待保存）")
        fields()
    def draw(rows=None):
        if rows is not None:
            state["rows"]=rows;state["loaded"]=True
        clear(lst)
        sel=picker.get_selected()
        kind=MEMORY_CATEGORIES[sel-1] if 1<=sel<=len(MEMORY_CATEGORIES) else None
        found=[x for x in state["rows"] if kind is None or category_of(x["subject"])==kind]
        results.set_min_content_height(min(255,max(105,len(found)*55)))
        if not found:
            lst.append(text(Gtk,"没有符合的记忆。" if state["loaded"] else "请主动读取已有记忆。",True))
        for item in found:
            b=Gtk.Button()
            box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=3)
            kind_key=category_of(item["subject"])
            display=IDENTITY_NAMES[IDENTITIES.index(item["subject"])] if kind_key=="identity" else "对话中的明确事实" if item["subject"].startswith("preference.fact.") else item["subject"].split(".",1)[-1]
            box.append(text(Gtk,display+" · "+MEMORY_NAMES[MEMORY_CATEGORIES.index(kind_key)]))
            clipped=item["value"].replace("\n"," ")
            box.append(text(Gtk,clipped[:100]+("…" if len(clipped)>100 else ""),True))
            b.set_child(box);b.connect("clicked",lambda _,i=item:choose(i));lst.append(b)
        if rows is not None: status.set_text(f"已读取 {len(rows)} 条记忆。列表最多展示核心返回的100条。")
    run,busy=work_runner(GLib,card,status,(reload,new,picker,form,lst))
    def load():run(lambda:memory_rows(ui),draw)
    def write():
        if not state["loaded"]:
            status.set_text("请先读取当前记忆，避免覆盖已有条目。");return
        try:
            p=state["editing"]
            cat=MEMORY_CATEGORIES[type_dd.get_selected()]
            key=p["subject"] if p else memory_subject(cat,IDENTITIES[identity.get_selected()] if cat=="identity" else subject.get_text())
            value=buf_text(buf)
        except ViewError as exc:status.set_text(str(exc));return
        def saved(rows):
            draw(rows);new.grab_focus();form.set_visible(False);status.set_text("已保存并读回，内容一致。")
        run(lambda:memory_save(ui,key,value,p,state["rows"]),saved)
    def remove():
        item=state["editing"]
        if not item or not confirm_box.get_visible():return
        def forgotten(rows):
            draw(rows);new.grab_focus();form.set_visible(False);status.set_text("已忘记并读回，条目不再存在。")
        run(lambda:memory_forget(ui,item),forgotten)
    reload.connect("clicked",lambda *_:load())
    new.connect("clicked",lambda *_:choose())
    picker.connect("notify::selected",lambda *_:draw())
    type_dd.connect("notify::selected",fields)
    save.connect("clicked",lambda *_:write())
    forget.connect("clicked",lambda *_:confirm_box.set_visible(True))
    confirm.connect("clicked",lambda *_:remove())
    close.connect("clicked",lambda *_:form.set_visible(False))
    draw()
    card._assistant_controls=dict(reload=reload,new=new,filter=picker,list=lst,form=form,category=type_dd,identity=identity,
        subject=subject,buffer=buf,save=save,forget=forget,confirm=confirm,close=close,status=status,state=state)
    return card


def add_recent_panel(app,Gtk,GLib,page,rpc):
    card=app._make_card("最近打开记录 · 元数据")
    card.append(text(Gtk,"独立授权 Ubuntu 最近使用记录和 IntentOS 已确认的打开记录。只检索文件名、路径、时间与类型；不读取内容，不授予整个 HOME 访问权限。记录可能遗漏或已经失效。",True))
    enabled=Gtk.CheckButton(label="允许按需检索最近打开记录")
    all_local=Gtk.CheckButton(label="明确同意检索全部非敏感本地记录")
    auth=Gtk.Expander(label="查看或修改授权范围",expanded=True)
    auth_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=7)
    auth_box.append(enabled);auth_box.append(all_local)
    auth_box.append(text(Gtk,"或仅授权下列具体绝对目录（每行一个），空目录且关闭全部本地记录时不会读取历史。",True))
    root_sw,root_buf=editor(app,Gtk,"最近记录授权目录",72);auth_box.append(root_sw)
    actions=Gtk.Box(spacing=8);reload=button(Gtk,"读取授权");save=button(Gtk,"保存授权",primary=True)
    actions.append(reload);actions.append(save);auth_box.append(actions);auth.set_child(auth_box);card.append(auth)
    q=entry(Gtk,"检索文件名","文件名或关键词")
    category=Gtk.DropDown.new_from_strings(list(CATEGORY_NAMES));category.update_property([Gtk.AccessibleProperty.LABEL],["文件类型"])
    after=entry(Gtk,"起始日期","YYYY-MM-DD")
    before=entry(Gtk,"结束日期（不含）","YYYY-MM-DD")
    scope=entry(Gtk,"缩小目录范围","可选：进一步指定绝对目录")
    q.set_width_chars(12)
    filter_row=Gtk.Box(spacing=7);filter_row.append(q);filter_row.append(category);card.append(filter_row)
    card.append(text(Gtk,"打开时间范围（结束日期为排除上界）",True))
    dates=Gtk.Box(spacing=6);dates.append(after);dates.append(before);card.append(dates);card.append(scope)
    query=button(Gtk,"按授权检索",primary=True);card.append(query)
    records=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
    listing=Gtk.ScrolledWindow(min_content_height=90,max_content_height=280,propagate_natural_height=True)
    listing.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC);listing.set_child(records)
    card.append(listing)
    status=text(Gtk,"尚未读取授权。");card.append(status);page.append(card)
    state={"config":{}}
    controls=(reload,save,enabled,all_local,root_sw,q,category,after,before,scope,query)
    run,busy=work_runner(GLib,card,status,controls)
    def render(cfg):
        state["config"]=cfg
        enabled.set_active(cfg["recent_file_history_enabled"] is True)
        all_local.set_active(cfg["recent_file_history_all_local"] is True)
        roots=cfg["recent_file_history_roots"]
        root_buf.set_text("\n".join(roots) if isinstance(roots,list) else "")
        clear(records)
        auth.set_label("当前授权："+("已开启" if enabled.get_active() else "关闭")+" · 查看或修改")
        status.set_text("已读取授权；未读取文件历史。")
    def set_cfg():
        if not state["config"]:status.set_text("请先读取当前授权。");return
        roots=list(dict.fromkeys(x.strip() for x in buf_text(root_buf).splitlines() if x.strip()))
        if any(not Path(x).is_absolute() or Path(x) in (Path("/"),Path.home()) or ".." in Path(x).parts for x in roots) or len(roots)>32:
            status.set_text("请指定不超过32个具体绝对目录，不能使用根目录或整个 HOME。");return
        changes={"recent_file_history_enabled":enabled.get_active(),"recent_file_history_all_local":all_local.get_active(),"recent_file_history_roots":roots}
        previous=dict(state["config"])
        def saved(cfg):
            render(cfg);q.grab_focus();auth.set_expanded(False);status.set_text("授权已保存并读回；文件内容权限没有改变。")
        run(lambda:config_write(rpc,previous,changes),saved)
    def read_records():
        if not state["config"].get("recent_file_history_enabled"):
            status.set_text("尚未开启元数据检索，请先保存独立授权。");return
        if not state["config"].get("recent_file_history_all_local") and not state["config"].get("recent_file_history_roots"):
            status.set_text("请先明确授权至少一个目录或全部本地记录。");return
        params={"limit":50}
        for key,w in (("query",q),("opened_after",after),("opened_before",before),("scope_path",scope)):
            val=w.get_text().strip()
            if val:params[key]=val
        if category.get_selected()>0:params["category"]=CATEGORY_KEYS[category.get_selected()]
        try:
            from datetime import date
            dates=[date.fromisoformat(params[k]) if k in params else None for k in ("opened_after","opened_before")]
            if dates[0] and dates[1] and dates[0]>=dates[1]:raise ValueError()
        except ValueError:
            status.set_text("请输入有效的 YYYY-MM-DD 日期，结束日期须晚于起始日期。");return
        if "scope_path" in params and not Path(params["scope_path"]).is_absolute():
            status.set_text("缩小范围请输入绝对目录。");return
        def draw(data):
            clear(records)
            if not isinstance(data,dict):
                status.set_text("历史结果格式无法确认。");return
            st=data.get("status")
            message={"disabled":"元数据权限关闭；未读取。","no_scope":"未授权可检索的目录；未读取。","unavailable":"历史记录不可用。","empty":"没有匹配记录，不代表文件不存在。","privacy_blocked":"当前隐私模式禁止读取最近记录。","ok":"已按当前授权检索。"} 
            status.set_text(message.get(st,"历史状态未确认。")+(" 记录可能不完整或已截断。" if data.get("may_be_incomplete") or data.get("matches_truncated") else ""))
            names={"ubuntu_xbel_visit":"Ubuntu XBEL · 访问时间","ubuntu_xbel_recorded":"Ubuntu XBEL · 记录时间（非确切打开）","intentos_confirmed_open":"IntentOS · 已确认打开"}
            files=(data.get("files") or [])[:50]
            listing.set_min_content_height(min(280,max(90,len(files)*68)))
            for f in files:
                if not isinstance(f,dict):continue
                row=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=2)
                title=text(Gtk,str(f.get("title") or "未命名"),max_width=42);title.set_selectable(True);row.append(title)
                label=text(Gtk,str(f.get("path") or ""),True,max_width=42);label.set_selectable(True);row.append(label)
                row.append(text(Gtk,names.get(f.get("source"),"来源未确认")+" · "+str(f.get("last_recorded_at") or "时间未知"),True))
                records.append(row)
        run(lambda:result(rpc("memory_hub","query_recently_opened_files",params,timeout=5)),draw)
    reload.connect("clicked",lambda *_:run(lambda:config_read(rpc,RECENT_KEYS),render))
    save.connect("clicked",lambda *_:set_cfg())
    query.connect("clicked",lambda *_:read_records())
    card._assistant_controls=dict(reload=reload,save=save,enabled=enabled,all_local=all_local,roots=root_buf,query=query,
        keyword=q,category=category,after=after,before=before,scope=scope,status=status,records=records,state=state)
    return card


def prompt_helpers():
    import sys
    folder=Path(__file__).resolve().parent.parent/"gtk-fallback"
    if str(folder) not in sys.path:sys.path.insert(0,str(folder))
    from quick_chat_prompts import validate,defaults
    return validate,defaults


def review_prompt_candidate(project):
    # Only explicitly selected, already imported/redacted candidate DB row.
    # Do not inspect old GSettings, extension sessions, or other projects.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}",project) or project in (".",".."):
        raise ViewError("请填写已有迁移候选的明确项目标识。")
    import subprocess,shutil
    helper=shutil.which("intentos-quick-chat-migrate")
    if not helper:
        source=Path(__file__).resolve().parents[2]/"scripts/intentos-quick-chat-migrate"
        if source.is_file():helper=str(source)
    if not helper:raise ViewError("迁移工具不可用。")
    args=["/usr/bin/python3",helper,"preferences","--group","prompts","--mode","review","--project",project]
    import os
    if os.environ.get("INTENTOS_BASE_DIR"):
        args.extend(["--db",str(Path(os.environ["INTENTOS_BASE_DIR"])/"data"/"memory_hub.db")])
    proc=subprocess.run(args,
        capture_output=True,timeout=5,check=False)
    if proc.returncode or len(proc.stdout)>128*1024:
        raise ViewError("无法读取已导入的迁移候选。")
    raw=json.loads(proc.stdout).get("candidates",{}).get("quick-prompts-json")
    if not raw: return []
    rows=json.loads(raw) if isinstance(raw,str) else raw
    if not isinstance(rows,list) or len(rows)>12:raise ViewError("候选格式不兼容，请在原工具审阅后手动新建。")
    normalized=[]
    for item in rows:
        if not isinstance(item,dict):raise ViewError("候选格式不兼容。")
        normalized.append({"id":"import_"+uuid.uuid4().hex[:16],"label":item.get("label"),
                           "slash":item.get("slash",""),"prompt":item.get("prompt")})
    validate,_=prompt_helpers()
    try:return validate(normalized)
    except ValueError as exc:raise ViewError("候选超过当前安全长度或格式要求，请手动整理后新建。") from exc


def add_prompt_panel(app,Gtk,GLib,page,rpc,candidate_review=review_prompt_candidate):
    card=app._make_card("个人提示与快捷模板")
    card.append(text(Gtk,"个人提示保存在本机，仅在单独允许后随标准会话发送给当前模型；不会覆盖系统指令、审批或隐私边界。快捷模板只填入草稿，由你决定是否发送。",True))
    reload=button(Gtk,"读取个人提示与模板")
    card.append(reload)
    status=text(Gtk,"尚未读取。");card.append(status)
    area=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=9,visible=False)
    area.append(text(Gtk,"个人提示（最多2048字；不要填写密钥、口令或认证信息）"))
    sw,persona=editor(app,Gtk,"个人提示",108);area.append(sw)
    share_prompt=Gtk.CheckButton(label="允许将个人提示随普通会话发送给当前模型");area.append(share_prompt)
    p_row=Gtk.Box(spacing=6);p_save=button(Gtk,"保存个人提示",primary=True);p_reset=button(Gtk,"恢复默认")
    p_row.append(p_save);p_row.append(p_reset);area.append(p_row)
    area.append(text(Gtk,"快捷模板 · 可编辑名称、/命令和正文"))
    lst=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
    listing=Gtk.ScrolledWindow(min_content_height=100,max_content_height=235,propagate_natural_height=True)
    listing.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC);listing.set_child(lst);area.append(listing)
    top=Gtk.Box(spacing=7);new=button(Gtk,"新建模板",primary=True);reset=button(Gtk,"恢复内置模板")
    top.append(new);top.append(reset);area.append(top)
    form=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6,visible=False)
    name=entry(Gtk,"模板名称","名称",40);slash=entry(Gtk,"可选快捷命令","/explain",25)
    form.append(name);form.append(slash)
    tpl_sw,tpl=editor(app,Gtk,"模板正文",110);form.append(tpl_sw)
    frow=Gtk.Box(spacing=6); save=button(Gtk,"保存模板",primary=True);delete=button(Gtk,"删除模板");cancel=button(Gtk,"取消")
    for b in (save,delete,cancel):frow.append(b)
    form.append(frow);area.append(form)
    # Destructive choices require a separate explicit confirm, no implicit reset.
    confirm_area=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6,visible=False)
    confirm_text=text(Gtk);confirm_area.append(confirm_text)
    confirm_row=Gtk.Box(spacing=6);confirm=button(Gtk,"确认");dismiss=button(Gtk,"返回")
    confirm_row.append(confirm);confirm_row.append(dismiss);confirm_area.append(confirm_row);area.append(confirm_area)
    imported=Gtk.Expander(label="审阅已导入的旧随问模板候选")
    import_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6)
    import_box.append(text(Gtk,"只读取你明确指定项目下已导入的非活动候选，不扫描旧配置或对话。确认应用后才替换模板。",True))
    project=entry(Gtk,"迁移候选项目标识","已有迁移项目标识")
    read=button(Gtk,"读取该项目候选")
    preview=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
    activate=button(Gtk,"应用已审阅候选");activate.set_sensitive(False)
    import_box.append(project);import_box.append(read);import_box.append(preview);import_box.append(activate)
    imported.set_child(import_box);area.append(imported);card.append(area);page.append(card)
    state={"config":{},"templates":[],"editing":None,"confirmation":None,"candidates":None}
    validate,defaults=prompt_helpers()
    keys=("assistant_prompt","quick_prompts","share_assistant_prompt")
    def pick(item=None):
        if busy["running"]:return
        if item is None and len(state["templates"])>=12:
            status.set_text("最多12条模板，请先删除不用的模板。");return
        state["editing"]=item;form.set_visible(True);confirm_area.set_visible(False)
        name.set_text(item["label"] if item else "");slash.set_text(item["slash"] if item else "")
        tpl.set_text(item["prompt"] if item else "");delete.set_visible(item is not None)
        name.grab_focus()
    def redraw_templates(items):
        state["templates"]=items;clear(lst)
        if not items:lst.append(text(Gtk,"没有自定义模板。仍可恢复内置模板。",True))
        for item in items:
            b=button(Gtk,item["label"]+("   "+item["slash"] if item["slash"] else ""))
            b.set_halign(Gtk.Align.FILL)
            b.connect("clicked",lambda _,i=item:pick(i));lst.append(b)
    def loaded(cfg):
        try:templates=validate(cfg["quick_prompts"])
        except ValueError:
            status.set_text("当前模板格式异常，未覆盖现有数据。");return
        state["config"]=cfg;area.set_visible(True)
        share_prompt.set_active(cfg["share_assistant_prompt"]);persona.set_text(str(cfg["assistant_prompt"] or ""));redraw_templates(templates)
        form.set_visible(False);confirm_area.set_visible(False)
        status.set_text("已读取当前个人提示与模板。")
    run,busy=work_runner(GLib,card,status,(reload,area))
    def update(changes):
        before=dict(state["config"])
        def after(cfg):
            state["config"]=cfg
            # Respect unsaved edits in the other editor.
            if "assistant_prompt" in changes:persona.set_text(cfg["assistant_prompt"])
            if "quick_prompts" in changes:redraw_templates(validate(cfg["quick_prompts"]));new.grab_focus();form.set_visible(False)
            confirm_area.set_visible(False);status.set_text("已保存并读回。")
        run(lambda:config_write(rpc,before,changes),after)
    def save_persona():
        value=buf_text(persona)
        if len(value)>2048:status.set_text("个人提示最多2048字。");return
        update({"assistant_prompt":value,"share_assistant_prompt":share_prompt.get_active()})
    def ask(message,fn):
        confirm_text.set_text(message);state["confirmation"]=fn;confirm_area.set_visible(True)
    def save_template():
        p=state["editing"]
        row=dict(id=p["id"] if p else "custom_"+uuid.uuid4().hex[:16],
            label=name.get_text().strip(),slash=slash.get_text().strip().lower(),prompt=buf_text(tpl))
        if row["slash"] and not row["slash"].startswith("/"):row["slash"]="/"+row["slash"]
        items=[row if p and x["id"]==p["id"] else x for x in state["templates"]]
        if not p:items.append(row)
        try:items=validate(items)
        except ValueError as exc:status.set_text(str(exc));return
        update({"quick_prompts":items})
    def confirm_delete():
        p=state["editing"]
        if p:ask("确认删除所选模板？不会删除原对话。",lambda:update({"quick_prompts":[x for x in state["templates"] if x["id"]!=p["id"]]}))
    def import_read():
        state["candidates"]=None;activate.set_sensitive(False);clear(preview)
        value=project.get_text().strip()
        def rendered(items):
            if project.get_text().strip()!=value:return
            state["candidates"]=items;clear(preview)
            if not items:preview.append(text(Gtk,"没有该项目的非活动模板候选。",True))
            for item in items:
                preview.append(text(Gtk,item["label"]+" "+item["slash"]))
                lbl=text(Gtk,item["prompt"],True,max_width=40);lbl.set_selectable(True);preview.append(lbl)
            activate.set_sensitive(bool(items))
            status.set_text("候选仅供审阅，尚未应用。")
        run(lambda:candidate_review(value),rendered)
    reload.connect("clicked",lambda *_:run(lambda:config_read(rpc,keys),loaded))
    p_save.connect("clicked",lambda *_:save_persona())
    p_reset.connect("clicked",lambda *_:ask("清空个人提示并恢复默认回答方式？",lambda:update({"assistant_prompt":""})))
    new.connect("clicked",lambda *_:pick())
    reset.connect("clicked",lambda *_:ask("确认用内置模板替换自定义模板？",lambda:update({"quick_prompts":None})))
    save.connect("clicked",lambda *_:save_template());delete.connect("clicked",lambda *_:confirm_delete())
    cancel.connect("clicked",lambda *_:form.set_visible(False))
    confirm.connect("clicked",lambda *_:state["confirmation"]() if state["confirmation"] else None)
    dismiss.connect("clicked",lambda *_:confirm_area.set_visible(False))
    read.connect("clicked",lambda *_:import_read())
    def changed(*_):
        state["candidates"]=None;activate.set_sensitive(False);state["confirmation"]=None;confirm_area.set_visible(False);clear(preview)
    project.connect("changed",changed)
    activate.connect("clicked",lambda *_:ask("确认使用已审阅候选替换当前快捷模板？",lambda:update({"quick_prompts":state["candidates"]})))
    card._assistant_controls=dict(reload=reload,area=area,persona=persona,persona_save=p_save,share_prompt=share_prompt,new=new,list=lst,form=form,
        name=name,slash=slash,template=tpl,save=save,delete=delete,reset=reset,confirm=confirm,project=project,candidate_read=read,
        candidate_apply=activate,candidate_expander=imported,status=status,state=state)
    return card


def add_share_memory_control(app,Gtk,GLib,card,rpc):
    # Separate read/participation preference from saving records.
    share=Gtk.CheckButton(label="允许在普通会话将与当前问题相关的长期记忆发送给当前模型")
    row=Gtk.Box(spacing=6);reload=button(Gtk,"读取记忆用法");save=button(Gtk,"保存")
    row.append(reload);row.append(save)
    status=text(Gtk,"尚未读取记忆使用策略。",True)
    card.append(share);card.append(row);card.append(status)
    state={"cfg":{}}
    share.set_sensitive(False);save.set_sensitive(False)
    run,_=work_runner(GLib,row,status,(reload,))
    def show(cfg):
        state["cfg"]=cfg;share.set_sensitive(True);save.set_sensitive(True)
        share.set_active(cfg["share_explicit_memories"]);status.set_text("已读取设置。")
    # Never read GTK widgets in worker threads.
    def safe_submit():
        if not state["cfg"]:status.set_text("请先读取记忆使用策略。");return
        value=share.get_active();prev=dict(state["cfg"])
        run(lambda:config_write(rpc,prev,{"share_explicit_memories":value}),lambda v:(show(v),status.set_text("已保存并读回。")))
    reload.connect("clicked",lambda *_:run(lambda:config_read(rpc,("share_explicit_memories",)),show))
    save.connect("clicked",lambda *_:safe_submit())
    return dict(reload=reload,save=save,share=share,status=status)
