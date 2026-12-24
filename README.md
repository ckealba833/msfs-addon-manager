# MSFS Addon Manager (MSFS 2024)

Keep your add-ons in your own folders and switch them on and off for Microsoft Flight Simulator 2024
with one click - and install and manage liveries for PMDG, Fenix and iniBuilds aircraft (MSFS Livery
Manager is now part of this app). By Ridgeback. Unofficial tool, not affiliated with Microsoft, Asobo
Studio, PMDG, Fenix Simulations or iniBuilds.

Switching an add-on on puts a link to it in the Community folder; switching it off removes the link.
Nothing is copied or moved, so switching is instant. Links are directory junctions by default:
no administrator rights needed (symbolic links can be chosen in Settings for network drives).

## Download

The newest **MSFS Addon Manager.exe** (one file, nothing else needed) is built automatically on every
change and published on this repository's **Releases** page as "Latest build". To start a build by hand:
**Actions** tab → **Build Windows app** → **Run workflow**. Settings live in
`%APPDATA%\MSFS Addon Manager\config.json`, so nothing is written next to the exe.

## What it does

### Liveries (formerly MSFS Livery Manager)

Everything lives in one AppData folder, `%APPDATA%\MSFS Addon Manager`. On first start the old
MSFS Livery Manager settings are brought over; whatever was left in its own AppData folder is moved into
`MSFS Addon Manager\Imported from MSFS Livery Manager` (nothing is deleted).

Everything MSFS Livery Manager did is built in - same engine (`livery_core.py`), same folders
(`livery-manager-<developer>-<aircraft>`), so liveries installed with it stay where they are. On first start
its settings (install folders, aircraft folder fixes) are taken over automatically.

- **Install:** drag livery zips, folders or `.ini` files anywhere onto the window (or **Install Liveries**).
  Packs, zips inside zips and ready-made livery packages work; the aircraft and configuration are
  detected from each `livery.cfg` (PMDG 737/777/DC-6, Fenix A319/A320/A321, iniBuilds A300/A340/A350/A380).
- **LIVERY MANAGER** in the sidebar: all liveries, by developer and aircraft, with thumbnails, search and
  the aircraft's filters (PMDG configuration, winglets, 777 engines; Fenix engines and wingtips...).
  Cards or a compact list (registration, variant, source). **Livery Packs** lists livery add-ons from
  your library that weren't installed by the app - they're added to Community like any add-on.
- **Select several liveries** (checkbox, Shift+click for a range, Ctrl+A for all shown) to Hide, Show or
  Delete them together - Hide / Show undo in one step.
- **Hide / Show** a livery without deleting it (undo with the toast or Ctrl+Z), **Delete** (optionally with its options files),
  **Organise** liveries installed some other way into one folder per aircraft.
- **Install folders** (Settings → Liveries): Community, one folder of your own, or one per developer. Folders outside
  Community are linked in automatically. **Unlink From Community** (in an aircraft's, developer's or
  All Liveries view) takes them out so MSFS doesn't load them - nothing is deleted, and **Link to
  Community** brings them back. Installing new liveries for an unlinked aircraft links it again.
- **Settings → Liveries:** install folders, show all aircraft, Organise, Fix Long Paths.
  **Settings → Aircraft Folders:** fix an aircraft's folder name if its liveries don't appear in the sim.

### Add-ons

- **Sidebar:** ADD-ONS (All add-ons and your folders or types, each showing in the sim / total, e.g. 9/15),
  **Needs attention** (missing libraries and same-name add-ons, only when there are any), LIVERIES and
  PRESETS (+ to make one). Community folder, Dependencies and Settings sit at the bottom. Click a folder to
  narrow both bays to it. Drag add-ons onto a folder to move them there, or onto a preset to add them.
  The **Show** filter finds Always on / Never enable add-ons.
- **Two bays (default view):** your library on the left, what's in the sim (Community) on the right.
  Drag add-ons from one bay to the other to put them in the sim or take them out. Click to select several
  (Ctrl/Shift for more) and drag them together, or use the selection bar. Double-click an add-on
  for its details. Grid, list and gallery views are still in the layout switch at the top.
- **Built for:** each add-on shows whether it was built for MSFS 2024 or is an MSFS 2020 package
  running in compatibility (read from its manifest.json), with a matching filter.
- **ADDONS: Folders or Types:** the sidebar lists your add-ons either by your own folders or by type
  (Aircraft, Scenery, Library, Utility, Other, read from each manifest) - switch with **Folders | Types**
  in the sidebar. The Type filter above the list works in both. Every sidebar section folds shut with a
  click on its heading; folders and livery developers start folded and remember what you open.
- **Details panel:** click an add-on to see it on the right - thumbnail, In Community switch, type,
  version, size, folder, what it needs and what needs it, presets and tags. **All Details…** opens
  everything. (On narrow windows the full details window opens instead.)
- **Keyboard:** ↑ / ↓ move through the list (the details panel follows), Space adds or removes,
  Enter opens details, Ctrl+F jumps to search, Esc closes the panel, Ctrl+Z undoes.
- **Instant feedback:** a switched add-on flips straight away and glows for a moment. Sidebar counts
  show the total, with the number in Community in green beside it.
- **Library:** one or more add-on folders with any sub-folders you like. Every folder with a
  `manifest.json` is an add-on. Cards (with thumbnails), list (sortable columns) or gallery view;
  search, filters for type, Built for and tag (the ⋯ next to them adds or removes everything shown), sort by name, recently added, size or type.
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
  **Remove** (takes its add-ons out of Community), **Edit** (switch add-ons in or out), save what's on into it, rename, duplicate, delete.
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
- **Community Folder view:** links made here, links from other tools, broken links (remove one or
  all), real folders (**Move to Library…** moves them into your library and links them back, so they
  stay on). Counts, active size and free space in the sidebar.

- **Fast with big libraries:** manifests are read once and re-read only when they change, liveries are
  rescanned only when their folders change (Refresh / F5 always rescans everything), and thumbnails
  are kept ready-made in `%APPDATA%\MSFS Addon Manager\thumbs`.
- **First-launch setup:** seven short steps - MSFS version and Community folder, add-ons folders and how
  the sidebar shows them, moving add-ons already in Community into your library, livery install folders,
  launching (fast launch is off by default), warnings, updates and backups, then a summary. **Settings →
  General → Run Setup Again…** repeats it.
- **Updates:** the app checks GitHub for a newer build when it starts (Settings → Updates, or ⋯ → Check for
  Updates…), shows what's new, downloads it in the background and installs it when the app restarts.
  Each build is stamped with its commit, so this works while the version number stays the same.
- **Install add-ons:** drop add-on zips or folders anywhere outside the Livery Manager section (or use
  ⋯ → Install Add-ons…). Every folder with a manifest.json inside is found, you pick which folder of your
  library they go into, and optionally they're added to Community straight away. Add-ons you already have
  get Replace / Skip. Reads .zip (including the Deflate64 zips Windows makes for big files), .7z and .rar - the last two
  through Windows' own archive tool; password-protected and old "solid" RAR files must be unpacked first. Livery drops only work in the Livery Manager section.
- **Launch MSFS:** Microsoft Store, Steam or your own program, with fast launch; optionally pick a
  preset first. Warns before switching add-ons while MSFS is running.
- **Backup** of your settings (presets, tags, dependencies, captions) - by hand or automatically.

## Files

| File | What it is |
|---|---|
| `core.py` | Library scan, links, switching rules, presets, launch, backup (no UI) |
| `livery_core.py` | The livery engine (from MSFS Livery Manager, no UI) |
| `liveries.py` | The Liveries section, cards, hide/delete/organise, drag & drop |
| `kit.py` | The UI kit: the Flight deck look (matte panels, hairlines, amber actions, status lamps) |
| `app.py` | The main window |
| `sheets.py` | Dialogs: details, settings, presets, tags, launch, welcome |
| `.github/workflows/build.yml` | Builds the one-file `.exe` on Windows in GitHub's cloud and publishes it |
| `build.bat` | Same build on your own PC (needs Python 3.12) |
| `requirements.txt`, `version_info.txt`, `icon.ico` | Build inputs |

To release a new version, change `APP_VERSION` in `core.py` and the numbers in `version_info.txt`.
