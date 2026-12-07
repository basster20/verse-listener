# VSL is now LVX — release note

Version 1.0.2. The application formerly named VSL is now **LVX**. Behaviour,
Scripture data, themes and outputs are unchanged; only the name and icon are new.

## What operators will notice

- **New NDI source name.** Production switchers, vMix, OBS and other NDI
  receivers will see the source as `DESKTOP-NAME (LVX)` instead of
  `DESKTOP-NAME (VSL)`. Re-select the source in each receiver after updating.
  This applies only to installs that used the old default name `VSL`; a source
  name you typed yourself is kept exactly as it was.
- **New icon and name.** The window title, taskbar, Start menu entry and
  startup screen show LVX with the new icon in the original theme's colours.
  The navbar shows the icon only.
- **Direct output** is now labelled "LVX Direct Output".
- **Theme name.** The default theme is shown as "LVX Original — Enhanced". A
  saved theme choice is kept.

## Settings

On first start, LVX copies the settings folder
`%LOCALAPPDATA%\VSL\VSL` to `%LOCALAPPDATA%\LVX\LVX` once. The old folder is
left in place and is not used again. Downloaded speech models, Bible
translations and logs stay where they were (`%LOCALAPPDATA%\VSL`).

## Installer

- The program is now `LVX.exe`. New installs go to
  `%LOCALAPPDATA%\Programs\LVX`.
- The installer keeps the same AppId, so it upgrades a VSL install in place
  (in its existing folder) and removes the old `VSL.exe`, Start menu folder
  and desktop shortcut.
- The installer was not rebuilt as part of this change.
