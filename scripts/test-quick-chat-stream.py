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
