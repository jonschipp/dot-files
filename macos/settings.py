#!/usr/bin/env python3
"""Carry macOS keyboard shortcuts and preferences between Macs.

  settings.py export              save this Mac's settings into macos/settings/
  settings.py apply [--dry-run]   apply the saved settings to this Mac
  settings.py restore BACKUP_DIR  undo an apply, using its backup directory

Only the keys listed in DOMAINS are saved: this repo is public, and whole
preference domains hold personal data (recent files, text replacements).
"""
from __future__ import annotations

import plistlib
import subprocess
import sys
import time
from fnmatch import fnmatchcase
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / "settings"
BACKUPS = Path.home() / ".macos-settings-backup"

ALL_KEYS = ["*"]
# The per-machine half of the global domain (`defaults -currentHost`).
CURRENT_HOST = "NSGlobalDomain.currentHost"
DOMAINS = {
    "com.apple.symbolichotkeys": ["AppleSymbolicHotKeys"],
    "NSGlobalDomain": [
        "AppleInterfaceStyle",
        "AppleInterfaceStyleSwitchesAutomatically",
        "AppleKeyboardUIMode",
        "AppleMiniaturizeOnDoubleClick",
        "ApplePressAndHoldEnabled",
        "AppleShowAllExtensions",
        "InitialKeyRepeat",
        "KeyRepeat",
        "NSAutomaticCapitalizationEnabled",
        "NSAutomaticDashSubstitutionEnabled",
        "NSAutomaticPeriodSubstitutionEnabled",
        "NSAutomaticQuoteSubstitutionEnabled",
        "NSAutomaticSpellingCorrectionEnabled",
        "NSUserKeyEquivalents",
        "com.apple.keyboard.fnState",
        "com.apple.mouse.scaling",
        "com.apple.mouse.tapBehavior",
        "com.apple.swipescrolldirection",
        "com.apple.trackpad.forceClick",
        "com.apple.trackpad.scaling",
    ],
    CURRENT_HOST: [
        "com.apple.keyboard.modifiermapping.*",
        "com.apple.mouse.tapBehavior",
        "com.apple.trackpad.*",
    ],
    "com.apple.dock": [
        "autohide",
        "expose-group-apps",
        "largesize",
        "launchanim",
        "magnification",
        "mineffect",
        "minimize-to-application",
        "mru-spaces",
        "no-bouncing",
        "orientation",
        "show-recents",
        "tilesize",
        "wvous-bl-corner",
        "wvous-bl-modifier",
        "wvous-br-corner",
        "wvous-br-modifier",
        "wvous-tl-corner",
        "wvous-tl-modifier",
        "wvous-tr-corner",
        "wvous-tr-modifier",
    ],
    "com.apple.finder": [
        "AppleShowAllFiles",
        "FXDefaultSearchScope",
        "FXEnableExtensionChangeWarning",
        "FXPreferredViewStyle",
        "FXRemoveOldTrashItems",
        "NewWindowTarget",
        "ShowExternalHardDrivesOnDesktop",
        "ShowHardDrivesOnDesktop",
        "ShowMountedServersOnDesktop",
        "ShowPathbar",
        "ShowRemovableMediaOnDesktop",
        "ShowStatusBar",
        "_FXSortFoldersFirst",
    ],
    "com.apple.WindowManager": [
        "AppWindowGroupingBehavior",
        "AutoHide",
        "EnableStandardClickToShowDesktop",
        "EnableTiledWindowMargins",
        "EnableTilingByEdgeDrag",
        "GloballyEnabled",
        "HideDesktop",
        "StageManagerHideWidgets",
        "StandardHideWidgets",
    ],
    "com.apple.AppleMultitouchTrackpad": ALL_KEYS,
    "com.apple.driver.AppleBluetoothMultitouch.trackpad": ALL_KEYS,
    "com.apple.menuextra.clock": ALL_KEYS,
}
# Dictionaries merged entry by entry, so entries only the target Mac has survive.
MERGED = {"AppleSymbolicHotKeys", "NSUserKeyEquivalents"}


def defaults(*args: str) -> bytes:
    return subprocess.run(["defaults", *args], check=True, capture_output=True).stdout


def fragment(value: object) -> str:
    """The XML for one value, without the document wrapper, for `defaults write`."""
    xml = plistlib.dumps(value).decode()
    return xml.split('<plist version="1.0">', 1)[1].rsplit("</plist>", 1)[0].strip()


def target(domain: str) -> tuple[list[str], str]:
    if domain == CURRENT_HOST:
        return ["-currentHost"], "NSGlobalDomain"
    return [], domain


def read(run, domain: str) -> dict:
    host, name = target(domain)
    return plistlib.loads(run(*host, "export", name, "-"))


def change(run, domain: str, command: str, key: str, *rest: str) -> None:
    host, name = target(domain)
    run(*host, command, name, key, *rest)


def differing(current: dict, values: dict) -> list[str]:
    """The keys of `values` that `current` does not already hold."""
    keys = []
    for key, value in values.items():
        if key in MERGED:
            held = current.get(key, {})
            same = all(held.get(name) == entry for name, entry in value.items())
        else:
            same = key in current and current[key] == value
        if not same:
            keys.append(key)
    return keys


def export(out: Path = SETTINGS, run=defaults) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for domain, patterns in DOMAINS.items():
        current = read(run, domain)
        kept = {k: v for k, v in current.items() if any(fnmatchcase(k, p) for p in patterns)}
        path = out / f"{domain}.plist"
        if kept:
            path.write_bytes(plistlib.dumps(kept))
            print(f"saved: {domain} ({len(kept)} settings)")
        else:
            path.unlink(missing_ok=True)


def apply(
    src: Path = SETTINGS, backup: Path | None = None, run=defaults, dry_run: bool = False
) -> list[str]:
    """Write the saved settings; return the ones that did not take effect."""
    saved = {p.stem: plistlib.loads(p.read_bytes()) for p in sorted(src.glob("*.plist"))}
    if not saved:
        sys.exit(f"no saved settings in {src}; run `settings.py export` first")
    if dry_run:
        for domain, values in saved.items():
            keys = differing(read(run, domain), values)
            if keys:
                print(f"would set in {domain}: {', '.join(keys)}")
        return []

    backup = backup or BACKUPS / time.strftime("%Y%m%d-%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    for domain in saved:
        (backup / f"{domain}.plist").write_bytes(plistlib.dumps(read(run, domain)))
    manifest = {domain: list(values) for domain, values in saved.items()}
    (backup / "manifest.plist").write_bytes(plistlib.dumps(manifest))
    print(f"previous settings backed up to {backup}")

    failed = []
    for domain, values in saved.items():
        for key, value in values.items():
            if key in MERGED:
                for name, entry in value.items():
                    change(run, domain, "write", key, "-dict-add", name, fragment(entry))
            else:
                change(run, domain, "write", key, fragment(value))
        # `defaults write` can exit 0 without writing (sandbox, privacy controls).
        missed = differing(read(run, domain), values)
        failed += [f"{domain} {key}" for key in missed]
        if not missed:
            print(f"applied: {domain}")
    return failed


def restore(backup: Path, run=defaults) -> list[str]:
    """Put back every key an apply wrote, deleting those that were unset before."""
    manifest_path = backup / "manifest.plist"
    if not manifest_path.exists():
        sys.exit(f"{backup} is not a settings backup (no manifest.plist)")
    failed = []
    for domain, keys in plistlib.loads(manifest_path.read_bytes()).items():
        old = plistlib.loads((backup / f"{domain}.plist").read_bytes())
        current = read(run, domain)
        for key in keys:
            if key in old:
                change(run, domain, "write", key, fragment(old[key]))
            elif key in current:
                change(run, domain, "delete", key)
        now = read(run, domain)
        failed += [f"{domain} {key}" for key in keys if now.get(key) != old.get(key)]
    if not failed:
        print(f"restored from {backup}")
    return failed


def reload_ui() -> None:
    """Make running apps pick the new values up."""
    activate = (
        "/System/Library/PrivateFrameworks/SystemAdministration.framework"
        "/Resources/activateSettings"
    )
    if Path(activate).exists():
        subprocess.run([activate, "-u"], check=False)
    for process in ("Dock", "Finder", "SystemUIServer"):
        subprocess.run(["killall", process], check=False, capture_output=True)
    print("done: log out and back in if a shortcut or trackpad setting has not changed")


def finish(failed: list[str]) -> None:
    """Activate whatever was written, then report anything that was not."""
    reload_ui()
    if failed:
        sys.exit("these settings did not take effect: " + ", ".join(failed))


def main(argv: list[str]) -> None:
    if argv == ["export"]:
        export()
    elif argv == ["apply"]:
        finish(apply())
    elif argv == ["apply", "--dry-run"]:
        apply(dry_run=True)
    elif len(argv) == 2 and argv[0] == "restore":
        finish(restore(Path(argv[1])))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
