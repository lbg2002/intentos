"""Only explicit user actions access the local notification-only reminder store."""
from datetime import datetime, timedelta, timezone
from threading import Thread
from uuid import uuid4


STATUS = {"pending": "已安排", "paused": "已暂停", "delivering": "正在发送状态提醒",
          "completed": "已到期", "cancelled": "已取消"}
RESULT = {"not_due": "尚未到期", "attempting": "正在发送", "accepted": "本地服务已接受",
          "unavailable": "本地通知不可用", "unknown": "送达未确认，不自动重发"}


def add_reminder_panel(app, Gtk, GLib, page, rpc):
    card=Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
    card.add_css_class("intentos-section-card")
    page.append(card)
    header=Gtk.Label(label="本地提醒",xalign=0)
    header.add_css_class("intentos-section-header");card.append(header)
    card.append(Gtk.Label(label="到期仅提醒，不执行任务、不调用模型。锁屏通知不含名称或正文。",xalign=0,wrap=True))
    form=Gtk.Grid(column_spacing=10,row_spacing=6,column_homogeneous=False)
    card.append(form)
    title=Gtk.Entry(placeholder_text="提醒事项",hexpand=True,max_length=160)
    when=Gtk.DropDown.new_from_strings(["5 分钟后","15 分钟后","1 小时后","指定日期和时间"])
    due=Gtk.Entry(placeholder_text="例如 2027-01-02T09:30:00+08:00",hexpand=True)
    due.set_visible(False)
    when.connect("notify::selected",lambda w,*_:due.set_visible(w.get_selected()==3))
    time_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=5)
    time_box.append(when);time_box.append(due)
    repeat=Gtk.SpinButton.new_with_range(0,44640,1);repeat.set_value(0)
    channel=Gtk.DropDown.new_from_strings(["系统通知","灵动岛（需已开启）"])
    for i,(_key,label,widget) in enumerate([("title","名称",title),("due","提醒时间",time_box),
                                           ("repeat","重复间隔（分钟，0为一次）",repeat),("channel","通知途径",channel)]):
        form.attach(Gtk.Label(label=label,xalign=0,wrap=True),0,i,1,1)
        form.attach(widget,1,i,1,1)
    status=Gtk.Label(label="按「刷新提醒」查看已安排的提醒。",xalign=0,wrap=True)
    buttons=Gtk.Box(spacing=6);card.append(buttons);card.append(status)
    list_box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6);card.append(list_box)
    nav=Gtk.Box(spacing=6);card.append(nav)
    state={"busy":False,"items":[],"offset":0,"total":0}

    def clear(container):
        while container.get_first_child() is not None: container.remove(container.get_first_child())
    def button(container,label,fn):
        b=Gtk.Button(label=label);b.connect("clicked",lambda *_:fn());container.append(b);return b
    def confirm(text, perform):
        # The confirmation presents user-provided details locally. Nothing auto-runs.
        modal=Gtk.Window(title="确认本地提醒操作",modal=True,transient_for=app.win)
        modal.set_default_size(420,200)
        body=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12,margin_top=14,margin_bottom=14,margin_start=14,margin_end=14)
        body.append(Gtk.Label(label=text,xalign=0,wrap=True,selectable=True))
        row=Gtk.Box(spacing=8);body.append(row)
        button(row,"返回",modal.close)
        def approved():
            modal.close();perform()
        button(row,"确认",approved).add_css_class("suggested-action")
        modal.set_child(body);modal.present()

    def job(action,payload,requested=None):
        if state["busy"]:return
        page_offset=state["offset"] if requested is None else requested
        state["busy"]=True
        card.set_sensitive(False)
        def consume(data,error):
            state["busy"]=False
            card.set_sensitive(True)
            if error:
                status.set_text(error); return False
            state["items"]=data.get("reminders",[])
            state["total"]=data["total"]
            state["offset"]=data["offset"]
            status.set_text(f"共 {state['total']} 项。"+("" if data.get("scheduler_active") else " 调度器未启动。"))
            render()
            return False
        def read():
            saved=False
            try:
                if action!="reminder_list":
                    out=rpc("execution_hub",action,payload,timeout=5)
                    if not out.get("ok"):
                        raise ValueError("提醒操作未确认："+str(out.get("error","拒绝"))[:160])
                    saved=True
                rows=rpc("execution_hub","reminder_list",{"limit":20,"offset":page_offset},timeout=5)
                if not rows.get("ok") or "total" not in rows.get("result",{}):
                    raise ValueError("无法读取此页，请确认核心已更新后刷新。")
                GLib.idle_add(consume,rows.get("result",{}),"")
            except Exception as e:
                GLib.idle_add(consume,{},("操作已保存，请刷新核对；" if saved else "未确认：")+str(e)[:180])
        Thread(target=read,daemon=True).start()

    def create():
        try:
            t=title.get_text().strip()
            choice=when.get_selected()
            # Compute relative deadlines now, not when the settings window opened.
            # Use UTC elapsed time then convert back for a correct offset across DST.
            if choice < 3:
                d=(datetime.now(timezone.utc)+timedelta(minutes=(5,15,60)[choice])).astimezone().replace(microsecond=0)
            else:
                d=datetime.fromisoformat(due.get_text().strip().replace("Z","+00:00"))
            if not t or d.tzinfo is None or d<=datetime.now().astimezone():raise ValueError("请输入有效名称和未来的含时区时间。")
            r=repeat.get_value_as_int() or None
            c=["desktop","island"][channel.get_selected()]
            payload={"id":str(uuid4()),"title":t,"due_at":d.isoformat(),"repeat_minutes":r,"channel":c,"confirmed":True}
            confirm(f"{t}\n{d.astimezone():%Y-%m-%d %H:%M:%S %Z (%z)} · "+(f"每 {r} 分钟" if r else "一次")+"\n仅"+("灵动岛" if c=="island" else "系统")+"状态通知，不含名称或正文。",
                    lambda:job("reminder_create",payload))
        except (ValueError,IndexError) as e:status.set_text(str(e))
    def action(item,kind,label,ask=False):
        payload={"id":item["id"],"confirmed":True}
        perform=lambda:job("reminder_"+kind,payload)
        if ask:confirm(f"{label}「{item['title']}」？若此前正在发送，通知可能已出现，后续不重发。",perform)
        else:perform()
    def render():
        clear(list_box);clear(nav)
        items=state["items"]
        if not items:
            list_box.append(Gtk.Label(label="没有已安排的提醒",xalign=0));return
        start=state["offset"]
        for item in items:
            row=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
            row.append(Gtk.Label(label=("● " if item.get("unread") else "")+str(item["title"]),xalign=0,wrap=True,selectable=True))
            try: h=datetime.fromisoformat(item["due_at"]).astimezone().strftime("%Y-%m-%d %H:%M %Z")
            except ValueError:h=item["due_at"]
            st=item["status"];r=item.get("repeat_minutes")
            row.append(Gtk.Label(label=f"{STATUS.get(st,st)}  ·  {h}  ·  "+(f"每 {r} 分钟" if r else "一次")+"  ·  "+RESULT.get(item.get("last_result"),"送达未知"),xalign=0,wrap=True))
            actions=Gtk.Box(spacing=5)
            def add(kind,label,ask=False):
                button(actions,label,lambda i=item,k=kind,l=label,a=ask:action(i,k,l,a))
            if st=="pending":add("pause","暂停")
            if st=="paused":add("resume","恢复")
            if st in ("pending","paused","delivering"):add("cancel","取消",True)
            if item.get("unread"):add("ack","标记已读")
            if st in ("completed","cancelled"):add("delete","删除",True)
            row.append(actions);list_box.append(row)
            list_box.append(Gtk.Separator())
        def move(delta):
            job("reminder_list",{},requested=start+delta)
        if start:button(nav,"上一页",lambda:move(-20))
        nav.append(Gtk.Label(label=f"{start+1}–{start+len(items)} / {state['total']}"))
        if start+len(items)<state["total"]:button(nav,"下一页",lambda:move(20))
    button(buttons,"新建提醒",create)
    button(buttons,"刷新提醒",lambda:job("reminder_list",{}))
