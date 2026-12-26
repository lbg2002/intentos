"""Q02/Q03 pure activation contract and isolated (in-memory) GSettings."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"desktop/gtk-fallback"))
os.environ["GSETTINGS_BACKEND"]="memory"
import quick_chat_activation as act
import quick_chat_shortcut as shortcut
import quick_chat_fast as fast


class Activation(unittest.TestCase):
    def test_forward(self):
        self.assertTrue(act.parse(["--toggle"],public=True).toggle)
        self.assertEqual(act.parse(["--show","--layout=launcher"],public=True).layout, "launcher")
        with self.assertRaises(SystemExit):
            act.parse(["--send","sensitive-text"],public=True)
    def test_pure_warm_path(self):
        self.assertEqual(fast.pure_request(["--show","--layout=launcher"]), "show:launcher")
        self.assertEqual(fast.pure_request(["--toggle"]), "toggle:")
        for args in ([],["--show","draft"],["--clipboard-ask"],["--approve"],["--toggle","--layout=bogus"],["--show","--layout=classic","sensitive"]):
            self.assertIsNone(fast.pure_request(args))
    def test_private_payload(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["XDG_RUNTIME_DIR"]=d
            token=act.stage("中文草稿")
            self.assertEqual((Path(d)/"intentos-launcher-drafts"/token).stat().st_mode & 0o777, 0o600)
            self.assertEqual(act.consume(token), "中文草稿")
            with self.assertRaises(FileNotFoundError): act.consume(token)
            with self.assertRaises(ValueError): act.stage("a"*32769)
            with self.assertRaises(ValueError): act.consume("../outside")
    def test_shortcut(self):
        fake=shortcut.Gio.Settings.new(shortcut.BASE)
        fake.set_strv("custom-keybindings", [])
        # Use an uncommon, nonexisting binding; never touch the session's actual dconf database.
        key="<Control><Shift><Alt>F11"
        shortcut.run("enable",key)
        shortcut.run("enable",key)
        self.assertEqual(list(fake.get_strv("custom-keybindings")), [shortcut.PATH])
        shortcut.run("disable",key)
        self.assertEqual(list(fake.get_strv("custom-keybindings")), [])
        with self.assertRaises(ValueError): shortcut.run("check","<Super>space")

if __name__ == "__main__": unittest.main()
