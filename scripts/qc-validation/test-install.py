"""Synthetic prebuilt-only test of the actual installer, never invokes real systemctl."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
SOURCE = Path(__file__).resolve().parents[2]
class InstallTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        t=Path(self.temp.name)
        self.root=t/"source"
        self.home=t/"home with space"
        self.bin=self.home/".local/bin"
        self.core=self.home/".local/share/intentos-install/current"
        self.home.mkdir()
        self.env={"HOME":str(self.home),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"}
        for r in ("desktop","packaging","skills/builtin","docs/tasks/quick-chat/examples","agent/pi-adapter","modules/builtin"):
            shutil.copytree(SOURCE/r,self.root/r)
        for r in ("scripts/install-ubuntu.sh","scripts/install-user.py","scripts/intentos_asr_runner.py"):
            (self.root/r).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(SOURCE/r,self.root/r)
        (self.root/"bin").mkdir()
        for n in ("intentosctl","intentosd"):
            f=self.root/"bin"/n
            f.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            f.chmod(0o755)
    def install(self,*extra,ok=True):
        proc=subprocess.run(["bash",str(self.root/"scripts/install-ubuntu.sh"),"--prebuilt","--no-activate",*extra],cwd="/",env=self.env,capture_output=True,text=True)
        self.assertEqual(proc.returncode==0,ok,proc.stderr)
        return proc
    def test_transaction_and_compatibility(self):
        prefs=self.home/".config/intentos/user.conf"; prefs.parent.mkdir(parents=True)
        prefs.write_text("keep")
        self.install()
        first=os.readlink(self.core)
        self.assertTrue((self.core/"desktop/gtk-fallback/launcher_style.css").is_file())
        self.assertFalse((self.home/".local/share/gnome-shell/extensions").exists())
        cmd=[self.bin/"intentosd","--no-web"]
        self.assertEqual(subprocess.check_output(cmd, env=self.env,text=True).splitlines(),["--repo-root",str(self.core),"--no-web"])
        self.assertEqual(subprocess.check_output(cmd+["--repo-root","/fixture"],env=self.env,text=True).splitlines(),["--no-web","--repo-root","/fixture"])
        self.install()
        self.assertNotEqual(first,os.readlink(self.core))
        self.install("--rollback")
        self.assertEqual(first,os.readlink(self.core))
        self.install("--uninstall")
        self.assertFalse((self.bin/"intentosd").exists())
        self.assertEqual("keep",prefs.read_text())
    def test_migration_pair(self):
        src=self.root/"scripts/intentos-quick-chat-migrate"
        src.write_text("#!/bin/sh\nprintf 'fixture:%s' \"$1\"\n")
        src.chmod(0o755)
        self.install(ok=False)
        self.assertFalse(self.core.exists())
        helper=self.root/"bin/intentos-import-redact"
        helper.write_text("#!/bin/sh\nexit 0\n")
        helper.chmod(0o755)
        self.install()
        self.assertTrue((self.core/"bin/intentos-import-redact").is_file())
        self.assertEqual((self.core/"bin").stat().st_mode & 0o022, 0)
        self.assertEqual(subprocess.check_output([self.bin/src.name,"preview"],env=self.env,text=True),"fixture:preview")
    def test_collision_and_legacy(self):
        self.bin.mkdir(parents=True)
        ctl=self.bin/"intentosctl"
        ctl.write_text("prior")
        self.install(ok=False)
        self.assertFalse(self.core.exists())
        self.assertEqual("prior",ctl.read_text())
        self.install("--adopt-legacy","--legacy-extension")
        ext=self.home/".local/share/gnome-shell/extensions/intent-shell@intentos.org"
        self.assertTrue((ext/"metadata.json").is_file())
        mod=self.bin/"intentos-settings"
        mod.write_text("user changed")
        self.install("--uninstall")
        self.assertEqual("prior",ctl.read_text())
        self.assertEqual("user changed",mod.read_text())
        self.assertTrue(ext.is_dir())
if __name__=="__main__":
    unittest.main()
