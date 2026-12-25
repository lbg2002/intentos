import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"desktop/gtk-fallback"))
from quick_chat_notifications import TurnNotifications

class Cases(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        self.n=TurnNotifications(None,lambda *args:self.calls.append(args))
    def fire(self,state,tid="private title or path",hidden=True,private=False):
        return self.n.event(tid,state,hidden=hidden,private=private)
    def test_fail_closed_and_foreground(self):
        self.assertFalse(self.fire("approval"));self.n.enabled=True
        for private in (True,None):
            self.assertFalse(self.fire("approval",private=private))
        self.assertFalse(self.fire("completed",hidden=False))
        self.assertFalse(self.fire("completed"))
        self.assertFalse(self.fire("invalid"))
        self.assertEqual(self.calls,[])
    def test_replace_and_deduplicate(self):
        self.n.enabled=True
        self.assertTrue(self.fire("approval"));self.assertFalse(self.fire("approval"))
        self.assertTrue(self.fire("completed"));self.assertFalse(self.fire("approval"))
        self.assertFalse(self.fire("failed"));self.assertEqual(len(self.calls),2)
        self.assertEqual(self.calls[0][0],self.calls[1][0])
        self.assertNotIn("private",str(self.calls))
    def test_requested_short_status_and_privacy(self):
        assert self.n.event("internal-id","failed",hidden=False,private=False,foreground_error=True)
        assert not self.n.event("internal-id","failed",hidden=False,private=False,foreground_error=True)
        assert not self.n.event("private-id","failed",hidden=False,private=True,foreground_error=True)
        assert self.n.event("launch-id","launch_verified",hidden=False,private=False,foreground_error=True)
        assert self.n.event("launch-id2","launch_unverified",hidden=True,private=False,foreground_error=True)
        assert "internal-id" not in str(self.calls) and "private-id" not in str(self.calls)
    def test_bound_and_no_retry(self):
        self.n.enabled=True
        self.n._deliver=lambda *args:(_ for _ in ()).throw(RuntimeError("missing desktop"))
        self.assertFalse(self.fire("failed"));self.assertFalse(self.fire("failed"))
        for i in range(260):self.fire("completed",str(i),hidden=False)
        self.assertEqual(len(self.n._turns),256)
if __name__=="__main__":unittest.main()
