"""Built-in and configured quick prompts. Choosing a template edits a draft only."""
from __future__ import annotations
import re

# Reuse the donor Quick Chat's interaction vocabulary plus existing IntentOS use cases.
DEFAULT_PROMPTS = (
    ("explain_cmd","解释命令或报错","/explain","请帮我解释下面这段 Linux 命令或终端报错的含义，并给出解决建议：\n"),
    ("ubuntu_tips","Ubuntu 效率技巧","","请告诉我几个 Ubuntu 与 GNOME 的实用高频快捷键或终端技巧。"),
    ("polish_translate","润色或翻译文本","/polish","请帮我润色或翻译下面这段内容，使其表达更加自然准确：\n"),
    ("translate","翻译","/translate","请将以下内容自然准确地翻译，保留代码与专有术语：\n"),
    ("summarize","总结","/summarize","请帮我总结以下内容的核心要点：\n"),
    ("review","代码检查","/review","请审查以下代码中的潜在缺陷、边界条件和性能问题：\n"),
    ("error","报错分析","/error","请分析以下异常日志的根本原因并给出可验证的排查步骤：\n"),
    ("academic","学术润色","/academic","请以严谨、客观、精炼的学术语言润色以下段落：\n"),
    ("recent_files","最近与常用文件","","我之前说的文件和长期高频使用的文件有哪些？"),
    ("installed_apps","已装与常用软件","","我电脑上装了哪些软件？最常用的软件是什么？"),
    ("music","控制当前音乐播放","","用软件转译层查看或暂停当前正在播放的音乐"),
    ("screen","调暗屏幕与护眼","","屏幕太亮了，帮我把亮度调低一点并开启护眼模式"),
)
ALIASES = {"/解释":"/explain","/exp":"/explain","/翻译":"/translate","/tr":"/translate",
           "/润色":"/polish","/pol":"/polish","/总结":"/summarize","/sum":"/summarize",
           "/代码检查":"/review","/cr":"/review","/check":"/review","/报错分析":"/error",
           "/err":"/error","/fix":"/error","/学术润色":"/academic","/acad":"/academic","/paper":"/academic"}

def defaults():
    return [dict(id=i,label=l,slash=s,prompt=p) for i,l,s,p in DEFAULT_PROMPTS]


def validate(items):
    if items is None:return defaults()
    if not isinstance(items,list) or len(items)>12:
        raise ValueError("快捷模板最多12条。")
    clean=[]; ids=set(); slashes=set()
    for item in items:
        if not isinstance(item,dict) or any(not isinstance(item.get(k),str) for k in ("id","label","slash","prompt")):
            raise ValueError("快捷模板格式无效。")
        i,l,s,p=(item[k] for k in ("id","label","slash","prompt"))
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}",i) or i in ids:
            raise ValueError("模板 ID 无效或重复。")
        if not l.strip() or not p.strip() or len(l)>40 or len(p)>2048:
            raise ValueError("模板名称最多40字，正文最多2048字，均不能为空。")
        if s:
            token=s.removeprefix("/").lower()
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,24}",token) or "/"+token in slashes:
                raise ValueError("快捷命令需为唯一 /英文标识，例如 /explain。")
            s="/"+token
        ids.add(i)
        if s:slashes.add(s)
        clean.append(dict(id=i,label=l,slash=s,prompt=p))
    return clean


def matches(items, draft):
    # Slash is only treated as an optional template selector until whitespace.
    q=draft.strip()
    if not q.startswith("/") or not re.fullmatch(r"/[\w.-]{0,24}",q):return []
    q=q.lower(); alias=ALIASES.get(q,q)
    return [x for x in items if x["slash"] and (x["slash"].startswith(q) or x["slash"]==alias)][:12]
