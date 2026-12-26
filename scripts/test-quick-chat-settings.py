#!/usr/bin/env python3
"""No UI, home-directory or daemon access: emulate mixed-version RPC boundaries."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest

root = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("settings_center", root / "desktop/settings/intentos-settings.py")
module = module_from_spec(spec); spec.loader.exec_module(module)

class Preferences(unittest.TestCase):
    def setUp(self):
        self.state = dict(quick_chat_layout=None, quick_chat_blur="auto", quick_chat_motion="system", quick_chat_notifications=False, default_surface_mode="workspace", ui_scale_percent=124)
        self.requests = []
        self.ignore = False
    def rpc(self, domain, action, payload, timeout):
        self.assertEqual(domain, "config_center")
        if action == "get_domain":
            return {"ok": True, "result":{"data": self.state.copy()}}
        self.requests.append(payload)
        if not self.ignore: self.state.update(payload["data"])
        return {"ok": True}
    def test_roundtrip_clear(self):
        for layout in ("classic","launcher","capsule","immersive",None):
            module.patch_display_preferences(self.state.copy(), {"quick_chat_layout":layout}, self.rpc)
            self.assertEqual(self.state["quick_chat_layout"], layout)
            self.assertEqual(self.state["default_surface_mode"], "workspace")
            self.assertEqual(self.state["ui_scale_percent"], 124)
            self.assertEqual(len(self.requests[-1]["data"]), 1)
    def test_old_daemon(self):
        del self.state["quick_chat_layout"]
        with self.assertRaises(ValueError):
            module.patch_display_preferences({}, {"quick_chat_layout":"classic"}, self.rpc)
        self.assertFalse(self.requests)
    def test_stale(self):
        old = self.state.copy(); self.state["quick_chat_layout"]="capsule"
        with self.assertRaises(ValueError):
            module.patch_display_preferences(old, {"quick_chat_layout":"launcher"}, self.rpc)
        self.assertFalse(self.requests)
    def test_reject_unrelated_or_unknown(self):
        for patch in ({"hotkey":"x"},{"quick_chat_layout":"future"},{"quick_chat_motion":"fast"}):
            with self.assertRaises(ValueError):
                module.patch_display_preferences(self.state.copy(), patch, self.rpc)
        self.assertFalse(self.requests)
    def test_ignored_or_unconfirmed(self):
        self.ignore = True
        with self.assertRaises(ValueError):
            module.patch_display_preferences(self.state.copy(), {"quick_chat_layout":"launcher"}, self.rpc)
    def test_preserve_unknown_on_unrelated_edit(self):
        self.state["quick_chat_layout"]="future"
        module.patch_display_preferences(self.state.copy(), {"quick_chat_blur":"off"}, self.rpc)
        self.assertEqual(self.state["quick_chat_layout"], "future")
    def test_layout_contract_fail_closed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            f=Path(root)/"quick_chat_surface.py"
            self.assertEqual(module.qc_supported_layouts(f,"GdkWaylandDisplay"),set())
            f.write_text("QUICK_CHAT_LAYOUT_CONTRACT = 1\nQUICK_CHAT_PERSISTABLE_LAYOUTS = ('launcher','classic','immersive','capsule','arbitrary')\nraise Exception('must not execute')\n")
            self.assertEqual(module.qc_supported_layouts(f,"GdkWaylandDisplay"),{"launcher","classic","immersive","capsule"})
            self.assertEqual(module.qc_supported_layouts(f,"GdkBroadwayDisplay"),set())
            f.write_text("QUICK_CHAT_LAYOUT_CONTRACT = 2\nQUICK_CHAT_PERSISTABLE_LAYOUTS = ('classic',)\n")
            self.assertEqual(module.qc_supported_layouts(f,"GdkX11Display"),set())
            f.write_text("QUICK_CHAT_LAYOUT_CONTRACT = 1\nQUICK_CHAT_PERSISTABLE_LAYOUTS = __import__('os')\n")
            self.assertEqual(module.qc_supported_layouts(f,"GdkX11Display"),set())
    def test_legacy_links(self):
        self.assertEqual(module.normalize_settings_page_name("quick-chat"),"interaction")
        self.assertEqual(module.normalize_settings_page_name("speech"),"overview")
    def test_appearance_roundtrip_and_bounds(self):
        self.state.update(
            theme="system",
            quick_chat_glass_style="crystal",
            quick_chat_opacity=91,
            quick_chat_reading_opacity=97,
            quick_chat_corner_radius=24,
            quick_chat_width=692,
        )
        changes = dict(
            theme="dark",
            quick_chat_glass_style="frosted",
            quick_chat_opacity=82,
            quick_chat_reading_opacity=93,
            quick_chat_corner_radius=18,
            quick_chat_width=760,
        )
        res = module.patch_display_preferences(self.state.copy(), changes, self.rpc)
        for k, v in changes.items():
            self.assertEqual(res[k], v)
        for bad in (
            {"quick_chat_opacity": 59},
            {"quick_chat_opacity": 101},
            {"quick_chat_opacity": True},
            {"quick_chat_opacity": 80.5},
            {"quick_chat_reading_opacity": 74},
            {"quick_chat_corner_radius": 11},
            {"quick_chat_corner_radius": 35},
            {"quick_chat_width": 519},
            {"quick_chat_width": 901},
            {"quick_chat_glass_style": "neon"},
            {"theme": "sepia"},
        ):
            with self.assertRaises(ValueError):
                module.patch_display_preferences(self.state.copy(), bad, self.rpc)
    def test_appearance_old_daemon_and_cas(self):
        # Old daemon missing appearance keys rejects appearance writes cleanly
        with self.assertRaises(ValueError):
            module.patch_display_preferences(self.state.copy(), {"quick_chat_opacity": 80}, self.rpc)
        self.assertFalse(self.requests)
        # CAS conflict rejected when another window mutated opacity
        self.state["quick_chat_opacity"] = 91
        old = self.state.copy()
        self.state["quick_chat_opacity"] = 85
        with self.assertRaises(ValueError):
            module.patch_display_preferences(old, {"quick_chat_opacity": 78}, self.rpc)
        self.assertFalse(self.requests)

if __name__=="__main__": unittest.main()
