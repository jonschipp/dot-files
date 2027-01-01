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
    def __init__(self, domains, ignore_writes=False):
        self.domains = domains
        self.calls = []
        self.ignore_writes = ignore_writes

    def __call__(self, *args):
        self.calls.append(args)
        host = ""
        if args[0] == "-currentHost":
            host, args = "currentHost:", args[1:]
        if args[0] == "export":
            return plistlib.dumps(self.domains.get(host + args[1], {}))
        if self.ignore_writes:
            return b""
        command, domain, key, *rest = args
        d = self.domains.setdefault(host + domain, {})
        if command == "delete":
            del d[key]
        elif rest[0] == "-dict-add":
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
    assert all(call[0] == "export" for call in dst.calls)
    assert not (tmp_path / "backup").exists()


def test_apply_without_saved_settings_fails(tmp_path):
    with pytest.raises(SystemExit):
        settings.apply(tmp_path, tmp_path / "backup", run=FakeDefaults({}))


def test_dry_run_lists_only_differences(tmp_path, capsys):
    saved = tmp_path / "saved"
    settings.export(saved, run=FakeDefaults({"com.apple.dock": {"autohide": True, "tilesize": 40}}))
    capsys.readouterr()
    dst = FakeDefaults({"com.apple.dock": {"autohide": True, "tilesize": 64}})
    settings.apply(saved, tmp_path / "backup", run=dst, dry_run=True)
    assert capsys.readouterr().out == "would set in com.apple.dock: tilesize\n"


def test_restore_undoes_apply_including_keys_that_were_unset(tmp_path):
    source = {
        "com.apple.symbolichotkeys": {"AppleSymbolicHotKeys": {"81": HOTKEY}},
        "com.apple.dock": {"mru-spaces": False, "autohide": True},
    }
    saved = tmp_path / "saved"
    settings.export(saved, run=FakeDefaults(source))
    before = {"com.apple.dock": {"autohide": False, "persistent-apps": ["x"]}}
    dst = FakeDefaults({d: dict(v) for d, v in before.items()})
    settings.apply(saved, tmp_path / "backup", run=dst)
    settings.restore(tmp_path / "backup", run=dst)
    assert dst.domains["com.apple.dock"] == before["com.apple.dock"]
    assert dst.domains["com.apple.symbolichotkeys"] == {}


def test_per_host_trackpad_settings_travel(tmp_path):
    src = FakeDefaults(
        {"currentHost:NSGlobalDomain": {"com.apple.mouse.tapBehavior": 1, "unrelated": "private"}}
    )
    saved = tmp_path / "saved"
    settings.export(saved, run=src)
    dst = FakeDefaults({})
    settings.apply(saved, tmp_path / "backup", run=dst)
    assert dst.domains["currentHost:NSGlobalDomain"] == {"com.apple.mouse.tapBehavior": 1}


def test_apply_reports_writes_that_did_not_take(tmp_path):
    saved = tmp_path / "saved"
    settings.export(saved, run=FakeDefaults({"com.apple.dock": {"autohide": True}}))
    failed = settings.apply(saved, tmp_path / "backup", run=FakeDefaults({}, ignore_writes=True))
    assert failed == ["com.apple.dock autohide"]


def test_failed_setting_still_reloads_the_rest(monkeypatch):
    reloaded = []
    monkeypatch.setattr(settings, "apply", lambda: ["com.apple.dock autohide"])
    monkeypatch.setattr(settings, "reload_ui", lambda: reloaded.append(True))
    with pytest.raises(SystemExit, match="autohide"):
        settings.main(["apply"])
    assert reloaded
