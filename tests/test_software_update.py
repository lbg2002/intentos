"""No network, GUI, privilege escalation or actual package installation."""
from pathlib import Path
from unittest.mock import patch
import hashlib
import io
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'desktop/settings'))
import software_update as u


class StableReleaseTests(unittest.TestCase):
    def setUp(self):
        osrel = patch('platform.freedesktop_os_release', return_value={'ID': 'ubuntu', 'VERSION_ID': '24.04'})
        osrel.start()
        self.addCleanup(osrel.stop)
        self.v = u.target('4.0.0', 'amd64')
        self.name = f'{u.PACKAGE}_{self.v}_amd64.deb'
        self.asset = dict(name=self.name, state='uploaded', size=10, digest='sha256:'+'a'*64,
                          browser_download_url=f'https://github.com/{u.REPO}/releases/download/v4.0.0/{self.name}')
        self.data = dict(draft=False, prerelease=False, tag_name='v4.0.0', body='## 变化\n- **中文**',
                         id=1, assets=[self.asset])

    def test_notes_and_consent(self):
        item = u.offer(self.data, '3.0.0', 'amd64')
        self.assertIn('中文', item['notes'])
        self.data['body'] = 'new'
        self.assertNotEqual(item['token'], u.offer(self.data, '3.0.0', 'amd64')['token'])
        self.assertIsNone(u.offer(None, '3.0.0', 'amd64'))
        self.assertIsNone(u.offer(self.data, self.v, 'amd64'))
        self.assertIsNone(u.offer(self.data, '5.0.0', 'amd64'))

    def test_only_owned_release(self):
        for field in ('draft', 'prerelease'):
            with self.assertRaises(u.UpdateError):
                u.offer(dict(self.data, **{field: True}), '3.0.0', 'amd64')
        for field, value in [('browser_download_url', 'https://example.org/other'), ('digest', None),
                             ('name', 'other.deb'), ('size', 0)]:
            with self.assertRaises(u.UpdateError):
                u.offer(dict(self.data, assets=[dict(self.asset, **{field: value})]), '3.0.0', 'amd64')

    def test_real_deb_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'pkg/DEBIAN').mkdir(parents=True)
            (root/'pkg/DEBIAN/control').write_text(
                f'Package: {u.PACKAGE}\nVersion: {self.v}\nArchitecture: amd64\n'
                'Maintainer: QA <qa@example.invalid>\nDescription: fixture\n')
            subprocess.run(['dpkg-deb', '-b', str(root/'pkg'), str(root/'demo.deb')], check=True)
            raw = (root/'demo.deb').read_bytes()
            self.asset.update(size=len(raw), digest='sha256:'+hashlib.sha256(raw).hexdigest())
            item = u.offer(self.data, '3.0.0', 'amd64')
            def response(*_, **kw):
                obj = io.BytesIO(raw)
                obj.geturl = lambda: 'https://release-assets.githubusercontent.com/fixture'
                return obj
            with patch.object(u, 'urlopen', side_effect=response):
                u.download(item, root/'valid')
                for field, val in [('sha','0'*64), ('version','6.0.0'), ('arch','arm64'), ('size',1)]:
                    with self.assertRaises(u.UpdateError):
                        u.download(dict(item, **{field: val}), root/field)


if __name__ == '__main__':
    unittest.main()
