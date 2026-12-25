"""A bounded, in-memory presentation index; never scans, executes or sends a prompt."""
from dataclasses import dataclass
import heapq
from decimal import Decimal, DecimalException, localcontext
import ast
import operator
import re
import unicodedata


def norm(text):
    return unicodedata.normalize("NFKC", str(text or "")).casefold().strip()


def strip_open(q):
    return re.sub(r"^(?:打开|启动)\s*|^open\s+", "", q, flags=re.I).strip()


@dataclass(frozen=True)
class Hit:
    desktop_id: str
    title: str
    source: str
    terms: tuple
    exact: tuple


class Catalog:
    def __init__(self, raw, default_browser=None):
        self.epoch = raw.get("epoch")
        ttl = raw.get("valid_ms", 0)
        self.valid_seconds = min(ttl / 1000, 120) if type(ttl) is int and ttl > 0 else 0
        apps = raw.get("apps")
        if not self.epoch or not isinstance(apps, list):
            raise ValueError("应用目录不可用")
        self.rows = []
        seen = set()
        for obj in apps[:16384]:
            if not isinstance(obj, dict):
                continue
            ident, title = obj.get("desktop_id"), obj.get("name")
            if not isinstance(ident, str) or not isinstance(title, str) or ident in seen or not ident or not title:
                continue
            seen.add(ident)
            aliases = obj.get("aliases", [])
            aliases = aliases if isinstance(aliases, list) else re.split(r"[,;|]", str(aliases))
            exact = tuple(norm(s) for s in (title, ident.removesuffix(".desktop"), *aliases) if s)
            source = str(obj.get("source") or ident)
            if ident == default_browser:
                exact = (*exact, "浏览器", "默认浏览器", "default browser")
                source += " · 系统默认浏览器"
            self.rows.append(Hit(ident,title,source, tuple(dict.fromkeys((*exact, *(norm(obj.get(k)) for k in ("generic_name","pinyin_full","pinyin_init") if obj.get(k))))), exact))

    def find(self, query, limit=6):
        q = norm(strip_open(query))
        if not q or len(q)>80 or re.search(r"[?？\n]|为什么|怎么|为何|哪[个些]|是否|能不能|吗[。!！]?$|不能|打不开|如何|what |why |how ", q):
            return []
        scored = []
        for row in self.rows:
            rank = 0 if q in row.exact else 1 if q in row.terms else 9
            if rank == 9:
                for term in row.terms:
                    if term.startswith(q):
                        rank = 2
                        break
                    if q in term:
                        rank = 3
            if rank < 9:
                priority = -1 if q in ("浏览器","默认浏览器","default browser") and "系统默认浏览器" in row.source else 0
                scored.append((priority,rank,len(row.title),row.title.casefold(),row.desktop_id,row))
        return [x[-1] for x in heapq.nsmallest(max(0,min(limit,24)),scored)]


OPS = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}


def arithmetic(text):
    """Return (handled, display value or None). Arithmetic never invokes external code."""
    q = text.strip().replace("×","*").replace("÷","/").replace("−","-")
    if not re.fullmatch(r"[\d.() +*/-]+",q,re.ASCII) or not re.search(r"[+*/-]",q):
        return False, None
    if len(q)>96: return True,None
    try:
        expr = ast.parse(q,mode="eval").body
        def visit(n):
            if isinstance(n,ast.Constant) and type(n.value) in (int,float):
                return Decimal(ast.get_source_segment(q,n))
            if isinstance(n,ast.UnaryOp) and type(n.op) in (ast.UAdd,ast.USub):
                return visit(n.operand) * (-1 if isinstance(n.op,ast.USub) else 1)
            if isinstance(n,ast.BinOp) and type(n.op) in OPS:
                return OPS[type(n.op)](visit(n.left),visit(n.right))
            raise ValueError()
        with localcontext() as ctx:
            ctx.prec = 16
            result = visit(expr)
            if not result.is_finite() or abs(result.adjusted()) > 64: return True,None
            return True,format(result.normalize(),"f")
    except (ValueError,DecimalException,TypeError,SyntaxError,RecursionError):
        return True,None
