import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"desktop/gtk-fallback"))
from quick_chat_search import Catalog,arithmetic
c=Catalog({"epoch":"c1","apps":[{"name":"终端","desktop_id":x,"pinyin_full":"zhongduan","pinyin_init":"zd","aliases":["terminal"]} for x in ["a.desktop","b.desktop"]]+[{"name":"浏览器","desktop_id":"br.desktop"}]})
assert len(c.find("打开终端"))==2 and c.find("浏览器")[0].desktop_id=="br.desktop"
assert len(c.find("zd"))==len(c.find("ZHONGDUAN"))==2
for query in ["为什么浏览器打不开","如何打开终端？","what is terminal","没有这个应用","", "a"*200]: assert c.find(query)==[]
assert arithmetic("128 × 36")== (True,"4608")
assert arithmetic("(0.1 + 0.2) × 10")== (True,"3")
for q in ["1/0","3**20","+("*90,"(1+)"]: assert arithmetic(q)== (True,None)
for q in ["__import__('os')","exit()","打开终端"]: assert arithmetic(q)== (False,None)
browsers={"epoch":"e","apps":[{"desktop_id":"localized.desktop","name":"浏览器"},{"desktop_id":"default.desktop","name":"Web"}]}
assert Catalog(browsers,"default.desktop").find("打开浏览器")[0].desktop_id=="default.desktop"
assert [h.desktop_id for h in Catalog(browsers,"absent.desktop").find("默认浏览器")]==[]
print("PASS bounded search / ambiguous and question routing / safe arithmetic")
