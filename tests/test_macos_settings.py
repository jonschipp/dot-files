import importlib.util
import plistlib
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "settings", Path(__file__).parent.parent / "macos" / "settings.py"
)
settings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(settings)

HOTKEY = {"enabled": True, "value": {"parameters": [110, 45, 1179648], "type": "standard"}}


class FakeDefaults:
    def __init__(self, domains):
        self.domains = domains
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == "export":
            return plistlib.dumps(self.domains.get(args[1], {}))
        _, domain, key, *rest = args
        d = self.domains.setdefault(domain, {})
        if rest[0] == "-dict-add":
            d.setdefault(key, {})[rest[1]] = parse(rest[2])
        else:
            d[key] = parse(rest[0])
        return b""


def parse(fragment):
    return plistlib.loads(f'<plist version="1.0">{fragment}</plist>'.encode())


def test_export_keeps_only_allowlisted_keys(tmp_path):
    fake = FakeDefaults(
        {"NSGlobalDomain": {"KeyRepeat": 2, "NSUserDictionaryReplacementItems": ["private"]}}
    )
    settings.export(tmp_path, run=fake)
    saved = plistlib.loads((tmp_path / "NSGlobalDomain.plist").read_bytes())
    assert saved == {"KeyRepeat": 2}


def test_export_removes_file_for_emptied_domain(tmp_path):
    (tmp_path / "com.apple.dock.plist").write_bytes(plistlib.dumps({"autohide": True}))
    settings.export(tmp_path, run=FakeDefaults({}))
    assert not (tmp_path / "com.apple.dock.plist").exists()


def test_round_trip_preserves_types_and_untouched_settings(tmp_path):
    src = FakeDefaults(
        {
            "com.apple.symbolichotkeys": {"AppleSymbolicHotKeys": {"81": HOTKEY}},
            "com.apple.dock": {"mru-spaces": False, "wvous-bl-corner": 13},
        }
    )
    saved = tmp_path / "saved"
    settings.export(saved, run=src)
    dst = FakeDefaults(
        {
            "com.apple.symbolichotkeys": {"AppleSymbolicHotKeys": {"64": {"enabled": False}}},
            "com.apple.dock": {"persistent-apps": ["x"]},
        }
    )
    settings.apply(saved, tmp_path / "backup", run=dst)
    assert dst.domains["com.apple.symbolichotkeys"]["AppleSymbolicHotKeys"] == {
        "64": {"enabled": False},
        "81": HOTKEY,
    }
    assert dst.domains["com.apple.dock"] == {
        "persistent-apps": ["x"],
        "mru-spaces": False,
        "wvous-bl-corner": 13,
    }
    assert dst.domains["com.apple.dock"]["mru-spaces"] is False


def test_apply_backs_up_before_writing(tmp_path):
    saved = tmp_path / "saved"
    settings.export(saved, run=FakeDefaults({"com.apple.dock": {"autohide": True}}))
    settings.apply(saved, tmp_path / "backup", run=FakeDefaults({"com.apple.dock": {"autohide": False}}))
    old = plistlib.loads((tmp_path / "backup" / "com.apple.dock.plist").read_bytes())
    assert old == {"autohide": False}


def test_dry_run_writes_nothing(tmp_path):
    saved = tmp_path / "saved"
    settings.export(saved, run=FakeDefaults({"com.apple.dock": {"autohide": True}}))
    dst = FakeDefaults({})
    settings.apply(saved, tmp_path / "backup", run=dst, dry_run=True)
    assert dst.calls == []
    assert not (tmp_path / "backup").exists()


def test_apply_without_saved_settings_fails(tmp_path):
    with pytest.raises(SystemExit):
        settings.apply(tmp_path, tmp_path / "backup", run=FakeDefaults({}))
