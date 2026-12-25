"""L1: real presentation reducer and single-frame dispatcher, offline synthetic events."""
import importlib.util
from pathlib import Path
import unittest

P = Path(__file__).resolve().parents[1] / "desktop/gtk-fallback/intentos-launcher.py"
spec = importlib.util.spec_from_file_location("qc_launcher", P)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def snap(*items, turn="A", done=False):
    return dict(found=True, turn_id=turn, events=[dict(seq=n, event="message_delta", delta=s) for n,s in items], done=done)


class Streams(unittest.TestCase):
    def test_duplicate_foreign_gap_and_late(self):
        c = m.TurnPreview("A")
        self.assertIsNone(c.accept(snap((1, "foreign"), turn="B")))
        self.assertEqual(c.accept(snap((1,"第一段\n"), (1,"duplicate"), (2,"```"))), "第一段\n```")
        self.assertIn("不完整", c.accept(snap((4,"lost"))))
        self.assertIsNone(c.accept(snap((3,"late"))))
        self.assertEqual(c.seq, 2)

    def test_bounds_and_final(self):
        c = m.TurnPreview("A")
        self.assertIsNotNone(c.accept(snap((1,"文"*20000),done=True)))
        self.assertEqual(len(c.text), c.LIMIT)
        self.assertIsNone(c.accept(snap((2,"late"))))

    def test_exact_receipt_read_after_transport_failure(self):
        original=m.call_module_rpc
        calls=[]
        mode=["receipt"]
        def rpc(domain,action,payload,**kwargs):
            calls.append((action,payload,kwargs["timeout"]))
            if action=="send_quick_chat_turn":
                if mode[0]=="error":return {"ok":False,"error":"explicit failure"}
                if mode[0]=="structured_failure":return {"ok":True,"result":{"ok":False,"task_status":"failed","reply_markdown":"visible structured error"}}
                raise TimeoutError("synthetic disconnected response")
            saved={"turn_id":"T","session_id":"S" if mode[0]=="receipt" else "FOREIGN","reply_markdown":"saved reply"}
            return {"ok":True,"result":{"turn_id":"T","task_status":"completed","result":saved}}
        m.call_module_rpc=rpc
        try:
            r=m.execute_chat_turn_sync("synthetic","S",None,False,"default","T")
            self.assertEqual(r["reply_markdown"],"saved reply")
            self.assertEqual([x[0] for x in calls],["send_quick_chat_turn","poll_turn_events"])
            self.assertEqual(calls[1][1]["session_id"],"S")
            self.assertGreaterEqual(calls[0][2],100)
            calls.clear();mode[0]="foreign"
            r=m.execute_chat_turn_sync("synthetic","S",None,False,"default","T")
            self.assertFalse(r["ok"]);self.assertNotIn("saved reply",r["reply_markdown"])
            calls.clear();mode[0]="error"
            r=m.execute_chat_turn_sync("synthetic","S",None,False,"default","T")
            self.assertEqual(r["task_status"],"failed")
            self.assertIn("核心拒绝",r["reply_markdown"]);self.assertNotIn("explicit failure",r["reply_markdown"])
            calls.clear();mode[0]="structured_failure"
            r=m.execute_chat_turn_sync("synthetic","S",None,False,"default","T")
            self.assertFalse(r["ok"]);self.assertEqual(r["task_status"],"failed")
            calls.clear();mode[0]="error"
            r=m.execute_chat_turn_sync("private","S",None,True,"default","T")
            self.assertEqual(len(calls),1)
            self.assertFalse(r["ok"])
            self.assertIsNone(calls[0][1]["session_id"])
        finally:m.call_module_rpc=original

    def test_frame_coalesces(self):
        jobs, drawn = [], []
        f = m.LatestFrame(jobs.append, drawn.append)
        for i in range(1000): f.offer(i)
        self.assertEqual(len(jobs), 1)
        jobs.pop()()
        self.assertEqual(drawn, [999])
        f.offer(1000)
        jobs.pop()()
        self.assertEqual(drawn, [999,1000])

if __name__ == "__main__": unittest.main()
