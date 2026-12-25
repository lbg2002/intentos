"""Comparative pure-memory candidate search. Synthetic data, no desktop scanning; NOT rendering latency."""
import argparse,importlib.util,json,math,sys,time
from pathlib import Path
def bench(path,sizes):
    spec=importlib.util.spec_from_file_location("qc_index_fixture", path)
    mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
    result={}
    for n in sizes:
        data={"epoch":"synthetic","valid_ms":120000,"apps":[{"name":f"相机工具 {i:05}","desktop_id":f"org.fixture.Photo{i:05}.desktop","source":"fixture","generic_name":"素材管理","pinyin_full":"xiangjigongju","pinyin_init":"xjgj","aliases":["图库","photoflow"]} for i in range(n)]}
        start=time.monotonic_ns(); catalog=mod.Catalog(data);build=(time.monotonic_ns()-start)/1e6
        queries=["图库","phot","0","工具77","相机","why is it slow?","xj","材","fixture","没有这个匹配"]*10
        rows=[];hits=[]
        for q in queries:
            start=time.monotonic_ns(); found=catalog.find(q);rows.append((time.monotonic_ns()-start)/1e6)
            hits.append([x.desktop_id for x in found])
        ranked=sorted(rows)
        result[n]={"build_ms":build,"n":len(rows),"p50_ms":ranked[math.ceil(len(rows)*.5)-1],"p95_ms":ranked[math.ceil(len(rows)*.95)-1],"max_ms":max(rows),"samples":rows,"hits":hits}
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("before",type=Path);p.add_argument("after",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    old=bench(a.before,[100,1000,10000,16384]);new=bench(a.after,[100,1000,10000,16384])
    for n in old:
        if old[n].pop("hits")!=new[n].pop("hits"):raise AssertionError(f"candidate order changed at {n}")
    a.output.write_text(json.dumps({"metric":"in-memory search only, 100 synthetic queries per size; identical top six result ids verified","before":old,"after":new},indent=2)+"\n")
