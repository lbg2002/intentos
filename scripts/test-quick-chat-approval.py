"""Independent synthetic contract tests; no real commands, approvals, or chat history."""
import ast
import importlib.util
from pathlib import Path
import unittest

P=Path(__file__).resolve().parents[1]/"desktop/gtk-fallback/intentos-launcher.py"
spec=importlib.util.spec_from_file_location("launcher",P)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
class Scope(unittest.TestCase):
    def test_stop_missing(self):
        self.assertIn("未发送",m.cancel_scoped_turn(None,lambda *a,**k:self.fail("RPC")))
    def test_stop_indeterminate(self):
        calls=[]
        def rpc(_,method,payload,**kwargs):
            calls.append((method,payload))
            if len(calls)==1: raise TimeoutError("offline")
            return {"ok": True,"result":{"turn_id":"other","done":True}}
        self.assertIn("待核验",m.cancel_scoped_turn("a",rpc))
        self.assertEqual(calls,[("cancel_turn",{"turn_id":"a"}),("poll_turn_events",{"turn_id":"a","wait_ms":0})])
    def test_approval_contract(self):
        pa=dict(approval_id="first",nonce="test",digest="bound",scope_value="/",approved=True)
        result=m.bound_approval_payload(pa,"deny","s")
        self.assertEqual(result,dict(approval_id="first",nonce="test",digest="bound",decision="deny",session_id="s"))
        for key in ["approval_id","nonce","digest"]:
            with self.assertRaises(ValueError):m.bound_approval_payload({**pa,key:""},"once","s")
    def test_no_fallback(self):
        tree=ast.parse(P.read_text())
        for node in ast.walk(tree):
            if isinstance(node,ast.FunctionDef) and node.name in {"_handle_inline_approval","_abort_active_turn"}:
                strs={n.value for n in ast.walk(node) if isinstance(n,ast.Constant) and isinstance(n.value,str)}
                self.assertFalse(strs.intersection({"stop_all","approve","translate_and_execute","grant_session_scope"}))
if __name__=="__main__": unittest.main()
