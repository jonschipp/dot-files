#!/usr/bin/env python3
"""Carry macOS keyboard shortcuts and preferences between Macs.

  settings.py export             save this Mac's settings into macos/settings/
  settings.py apply [--dry-run]  apply the saved settings to this Mac

Only the keys listed in DOMAINS are saved: this repo is public, and whole
preference domains hold personal data (recent files, text replacements).
"""
from __future__ import annotations

import plistlib
import subprocess
import sys
import time
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent / "settings"
BACKUPS = Path.home() / ".macos-settings-backup"

ALL_KEYS = "*"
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
        "com.apple.swipescrolldirection",
        "com.apple.trackpad.forceClick",
        "com.apple.trackpad.scaling",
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


def export(out: Path = SETTINGS, run=defaults) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for domain, keys in DOMAINS.items():
        current = plistlib.loads(run("export", domain, "-"))
        kept = current if keys == ALL_KEYS else {k: current[k] for k in keys if k in current}
        path = out / f"{domain}.plist"
        if kept:
            path.write_bytes(plistlib.dumps(kept))
            print(f"saved: {domain} ({len(kept)} settings)")
        else:
            path.unlink(missing_ok=True)


def apply(src: Path = SETTINGS, backup: Path | None = None, run=defaults, dry_run: bool = False) -> None:
    saved = {p.stem: plistlib.loads(p.read_bytes()) for p in sorted(src.glob("*.plist"))}
    if not saved:
        sys.exit(f"no saved settings in {src}; run `settings.py export` first")
    if dry_run:
        for domain, values in saved.items():
            print(f"would set in {domain}: {', '.join(values)}")
        return

    backup = backup or BACKUPS / time.strftime("%Y%m%d-%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    for domain in saved:
        (backup / f"{domain}.plist").write_bytes(run("export", domain, "-"))
    print(f"previous settings backed up to {backup}")

    for domain, values in saved.items():
        for key, value in values.items():
            if key in MERGED:
                for name, entry in value.items():
                    run("write", domain, key, "-dict-add", name, fragment(entry))
            else:
                run("write", domain, key, fragment(value))
        print(f"applied: {domain}")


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


def main(argv: list[str]) -> None:
    if argv == ["export"]:
        export()
    elif argv == ["apply"]:
        apply()
        reload_ui()
    elif argv == ["apply", "--dry-run"]:
        apply(dry_run=True)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
