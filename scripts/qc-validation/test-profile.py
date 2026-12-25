import importlib.util
from pathlib import Path
import unittest
spec = importlib.util.spec_from_file_location("profile_pid", Path(__file__).with_name("profile-pid.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
class SampleTest(unittest.TestCase):
    def test_nearest_rank(self):
        self.assertEqual(95, mod.nearest_rank(list(range(1,101)), .95))
    def test_identity_and_partial(self):
        for end in (2, 1):
            ids = iter([1, end])
            now = iter([0,0,0,0,1,1])
            r = mod.sample(lambda: {"identity": next(ids), "ticks":0,"rss_bytes":12,"threads":1,"fd":3}, 1, 2, lambda: next(now), lambda _:None)
            self.assertEqual(end == 1, r["complete"])
            self.assertEqual(0 if end == 1 else 1, len(r["failures"]))
if __name__ == "__main__":
    unittest.main()
