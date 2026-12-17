# MSFS Addon Manager (MSFS 2024)

Keep your add-ons in your own folders and switch them on and off for Microsoft Flight Simulator 2024
with one click. By Ridgeback. Unofficial tool, not affiliated with Microsoft or Asobo Studio.

Switching an add-on on puts a link to it in the Community folder; switching it off removes the link.
Nothing is copied or moved, so switching is instant. Links are directory junctions by default:
no administrator rights needed (symbolic links can be chosen in Settings for network drives).

## Download

The newest **MSFS Addon Manager.exe** (one file, nothing else needed) is built automatically on every
change and published on this repository's **Releases** page as "Latest build". To start a build by hand:
**Actions** tab → **Build Windows app** → **Run workflow**. Settings live in
`%APPDATA%\MSFS Addon Manager\config.json`, so nothing is written next to the exe.

## What it does

- **Built for:** each add-on shows whether it was built for MSFS 2024 or is an MSFS 2020 package
  running in compatibility (read from its manifest.json), with a matching filter.
- **Types:** the sidebar sorts every add-on by type (Aircraft, Livery, Scenery, Library, Utility,
  Other) from its own manifest.
- **Sources:** each add-ons folder is shown with its own folders, or set to **By type** - then it's
  just a source: its folders stay out of the sidebar and its add-ons appear under Types
  (asked when you add a folder; change it in Settings → Library).
- **Library:** one or more add-on folders with any sub-folders you like. Every folder with a
  `manifest.json` is an add-on. Cards (with thumbnails), list (sortable columns) or gallery view;
  search, filters for on/off, type and tag, sort by name, recently added, size or type.
- **In Community / Not in Community:** every view is split into these two sections (fold either one);
  rows and cards in Community are tinted green with a status pill. List view is the default and keeps
  names readable on narrow windows (less important columns step aside).
- **Switch:** the switch on each add-on, **Add All to Community / Remove All** for what's shown (a
  whole folder, a filter, a search), **Turn Everything Off** (Always-on stay on).
- **Select several:** tick boxes (or Ctrl+click, Shift+click for a range, Ctrl+A for everything
  shown) and use the selection bar: add to / remove from Community, tags, presets, move, Always on,
  Never enable, hide, regenerate layout.json, delete.
- **Undo:** every switch can be undone (the Undo button in the message that appears, or Ctrl+Z).
- **Right-click** add-ons, folders and presets for their menus.
- **Refreshes by itself** when add-ons are added, removed or renamed in Explorer (Settings → Library).
- **Clean Community:** takes every add-on out with one click (before a sim update or to find a
  problem); **Restore** puts the same ones back.
- **Always on / Never enable / Hidden** per add-on. Presets never turn Always-on add-ons off;
  Never-enable add-ons are skipped by presets and bulk switching.
- **Save / Restore Selection:** remember what's on and go back to it later.
- **Presets:** new from what's on or empty, **Apply** (exactly these + Always-on), **Add On Top**,
  **Turn Off**, **Edit** (switch add-ons in or out), save what's on into it, rename, duplicate, delete.
  New add-ons in a folder that was fully on when the preset was saved join it automatically.
  **Apply Several Presets** combines presets, and combinations can be saved as lists.
- **Dependencies:** libraries an add-on declares in its own manifest.json are used automatically.
  Add-ons in Community that need a library that's off or not installed are flagged "Needs library"
  and listed under **Missing Dependencies**. What an add-on needs turns on with it, and turns off again when nothing that
  needs it is on (Settings). Set them from either side ("needs" / "needed by"). **Conflicts:** add-ons
  to turn off when this one turns on. The Dependencies view lists them all.
- **Tags** with colours, shown on cards and usable as a filter.
- **Details:** name shown, link name in Community, your description and web page, tags, presets,
  dependencies. Open folder or manifest, move to another folder (stays on), move into Community,
  regenerate `layout.json`, delete.
- **Folders:** colour, sidebar name for library folders, new folder, delete empty folder.
- **MSFS Livery Manager:** when it installs liveries to its own folder outside Community, that
  folder (or folders, one per developer) is gathered into one **MSFS Livery Manager** section in the
  sidebar by itself, and its packages can be added to Community like any add-on
  (new packages are added automatically - Settings → Library). They're never moved, deleted or
  renamed here. Livery Manager folders that sit directly in Community are left alone.
- **Community Folder view:** links made here, links from other tools, broken links (remove one or
  all), real folders (**Move to Library…** moves them into your library and links them back, so they
  stay on). Counts, active size and free space in the sidebar.
- **Official folder (advanced):** keep bought add-ons in a folder of your own and switch them too;
  their links go into the real `Official\OneStore` / `Official\Steam` folder.
- **Conflict Fixer:** finds scenery add-ons that ship a `modelLib.bgl` file or `MaterialLibs` folder
  with the same name at the same place (MSFS loads only one, so the other loses objects or
  materials). Renames the chosen copies and updates each `layout.json` (skipped when a `bglindex.out`
  is present).
- **Launch MSFS:** Microsoft Store, Steam or your own program, with fast launch; optionally pick a
  preset first. Warns before switching add-ons while MSFS is running.
- **Backup** of your settings (presets, tags, dependencies, captions) - by hand or automatically.

## Files

| File | What it is |
|---|---|
| `core.py` | Library scan, links, switching rules, presets, launch, backup (no UI) |
| `tools.py` | modelLib / MaterialLibs conflict fixer (no UI) |
| `kit.py` | The glass UI kit (same look as MSFS Livery Manager) |
| `app.py` | The main window |
| `sheets.py` | Dialogs: details, settings, presets, tags, launch, welcome |
| `.github/workflows/build.yml` | Builds the one-file `.exe` on Windows in GitHub's cloud and publishes it |
| `build.bat` | Same build on your own PC (needs Python 3.12) |
| `requirements.txt`, `version_info.txt`, `icon.ico` | Build inputs |

To release a new version, change `APP_VERSION` in `core.py` and the numbers in `version_info.txt`.
