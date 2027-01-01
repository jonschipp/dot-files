misc
====

Miscellaneous files and configs that I find useful

## Mac keyboard shortcuts and settings

Saved in `macos/settings/`: keyboard shortcuts (including Shift+Cmd+P / N to
switch spaces), trackpad, Dock, hot corners, Finder, Stage Manager and clock.

On the Mac whose settings you want:

    macos/settings.py export   # then commit macos/settings/

On the other Mac, after cloning:

    DRYRUN=1 ./use macos       # list what differs and would change
    ./use macos                # apply it

`./use` on its own never touches system settings. Log out and back in if
something has not taken effect. Each apply first saves the old settings to
`~/.macos-settings-backup/<timestamp>/`; undo it with
`macos/settings.py restore ~/.macos-settings-backup/<timestamp>`.
