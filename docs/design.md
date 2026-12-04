# Lightbox Photo Viewer — Design

Date: 2026-11-29. Status: approved in conversation (design + export "Option 1").

## Intent

A desktop photo viewer for Debian Linux with XFCE. You use it to browse folders of
JPG, DNG and NEF photos, see thumbnails, and rate, label and keyword them. The
ratings, labels and keywords have to stay readable by Adobe Bridge and Lightroom
Classic, so photos can move between the two without losing that work. It also
filters by metadata and exports resized copies. Every control is labeled with
words, with no icon-only buttons. It follows the active XFCE (GTK 3) theme.

## Goals

- A folder browser: Home, Pictures, the whole file system and mounted drives.
- Thumbnails of JPG, DNG and NEF. Raw files use their embedded previews.
- Reading and writing of star rating (0–5, plus Bridge's "Rejected", -1), color
  label and keywords, compatible with Bridge and Lightroom.
- Filters on rating, label, keyword, file type, camera, lens, date taken and
  filename.
- Exporting selected photos to JPEG, PNG, TIFF or WebP, with a longest-side limit
  in pixels and a quality setting for JPEG and WebP.
- Use of the XFCE theme by default, with the option to pick any installed GTK 3
  theme and a dark variant.

## Non-goals

- Raw development or editing.
- Reproducing Adobe's rendering of Lightroom or Camera Raw edits. This is not
  possible: Adobe's processing engine is closed and does not run on Linux.
- Using or reading Lightroom catalogs (`.lrcat`, preview caches).

## Anti-goals (a failure even if it works)

- Damaging or losing metadata in Adobe sidecars, such as develop settings in
  `crs:`. Only the fields we own are changed. Everything else is preserved.
- Ever writing into NEF files.
- Exports that look finished but silently drop edits. Every export lists what
  was and wasn't applied.
- Icon-only controls.

## Where metadata lives (Adobe-compatible)

| File type | Read from | Write to |
|-----------|-----------|----------|
| JPG | XMP inside the file | XMP inside the file (and IPTC keywords, if the file already has them) |
| NEF | `name.xmp` sidecar if present, otherwise the NEF's own XMP (read-only) | `name.xmp` sidecar, created if missing. The NEF is never touched. |
| DNG | XMP inside the file | Inside the file (default, Adobe behavior). A preference switches this to a sidecar, with a warning that Adobe programs ignore DNG sidecars. |

Fields:

- `xmp:Rating` holds -1 to 5.
- `xmp:Label` holds the label's text.
- `dc:subject` is a bag of keywords. When a keyword is removed, matching leaf
  entries in `lr:hierarchicalSubject` are removed too.
- `xmp:MetadataDate` is updated on JPG and sidecar writes. It is not updated on
  DNG writes, so the DNG preview's freshness check keeps meaning "edited in
  Adobe after the preview was made".

Label names are free text, and Bridge and Lightroom use different defaults:

- Lightroom: Red, Yellow, Green, Blue, Purple.
- Bridge: Select, Second, Approved, Review, To Do.
- Lightroom's "Review Status" set: To Delete, Color Correction Needed, Good to
  Use, Retouching Needed, To Print.

Reading recognizes every known set plus the user's custom names, matched without
regard to case, and maps each to one of five colors. Any other text shows as
"Other label: …". Writing uses the set chosen in Preferences. The default is
Lightroom's.

User rotation in Lightroom is stored as `tiff:Orientation` in the XMP. It takes
precedence over the file's EXIF orientation.

## Export ("Option 1")

- **Crop and straighten** come from `crs:HasCrop`, `CropLeft`, `CropTop`,
  `CropRight`, `CropBottom` and `CropAngle`. They are applied exactly to every
  source file, except Adobe-rendered previews, which already include them.
  - Frame: the crop values are normalized edges in stored (sensor)
    orientation. The image is rotated by CropAngle about its center, and the
    rotated corners give the axis-aligned crop. This follows darktable's
    Lightroom import (`src/develop/lightroom.c`). Orientation is applied after
    cropping.
- **DNG with an Adobe-made preview** (`PreviewApplicationName` names Adobe,
  Lightroom or Camera Raw): use the largest preview, which includes all edits.
  - Report the preview's actual size.
  - Warn when the preview is smaller than the requested size.
  - Warn when `xmp:MetadataDate` is newer than `PreviewDateTime`.
- **Other raw files** use one of two sources, chosen in the export panel:
  - The camera's built-in JPEG. This is fast, and usually full size for NEF.
  - A fresh conversion of the raw data with LibRaw (`dcraw_emu`, or `rawpy` if
    it is installed), with flipping disabled so our own orientation logic
    applies.
- **Options:** format, longest side or original size, "don't enlarge", quality,
  destination folder, filename suffix, what to do when a file exists (add a
  number, replace, skip), whether to include photo information, and whether to
  include GPS location (off by default).
- **Results log:** a line per file, naming the source used, the crop applied, and
  the edits not applied.

## Tech

- Python 3 with GTK 3 (PyGObject). GTK 4 and libadwaita ignore XFCE themes, so
  they don't fit.
- GExiv2 (exiv2) for metadata, previews and writing. GExiv2 calls are
  serialized behind one lock, because the XMP toolkit is not reliably
  thread-safe.
- Pillow for export.
- LibRaw's `dcraw_emu` from the `libraw-bin` package, for raw conversion.
- Thumbnails are cached under the freedesktop spec
  (`~/.cache/thumbnails/large|x-large`), which Thunar shares.
- Settings are stored in `~/.config/lightbox-photo-viewer/settings.json`.
- All dependencies are Debian packages, installed by `install.sh`, which also
  adds a menu entry.

## UI (all text-labeled)

- **Menu bar:** File, Edit, Photo, View, Help. Shortcuts are shown as text.
- **Toolbar:** Open Folder…, Up One Folder, Refresh, Select All, Select None,
  View Larger. Also "Thumbnail size", "Sort by" (with "Reverse order") and an
  "Include subfolders" checkbox.
- **Folder path entry** with a Go button.
- **Left:** a "Folders" tree.
- **Center:** a thumbnail grid. Each thumbnail shows the filename, stars plus
  "N stars", and a colored label chip with its name. Double-click or Enter opens
  the large view: Back to Thumbnails, Previous Photo, Next Photo, Fit to Window,
  Actual Size.
- **Right tabs:**
  - **Rating & Label:** buttons for No rating, 1–5 stars, Rejected, No label and
    the five colors.
  - **Keywords:** a folder keyword list with "on selected photos" checkboxes,
    and an add entry.
  - **Filters**
  - **Export**
  - **Details:** EXIF summary, where the metadata is stored, Lightroom edits
    present, and the raw preview's source and size.
- **Keys:** Lightroom style. 0–5 set the rating, and 6–9 set Red, Yellow,
  Green and Blue, toggling off if pressed again. Bridge's Ctrl+0–9 and
  Alt+Delete for Rejected work too.
- **Status bar:** "Showing X of Y photos · N selected", plus loading progress.

## Presets: copy, move and export (added 2026-11-29, approved in conversation)

Intent: one-click buttons that send the selected photos somewhere. Examples:
"Copy to Temp folder", "Move to Keepers", "Export for Web".

- **Copy/move preset:** a button name, Copy or Move, a destination folder, and
  what to do when a name is taken: add a number, skip, or replace.
- **Export preset:** a button name plus every Export tab setting, including the
  destination.
- **Where they appear:**
  - **Copy & Move tab:** one button per preset, "Copy to Another Folder…",
    "Move to Another Folder…", "Undo Last Move", a progress bar and a results
    log. Presets are managed (add, edit, remove, move up, move down) in a
    "Change Presets" section.
  - **Export tab:** preset buttons at the top, and the same kind of
    management section. A new preset starts from the form's current settings.
  - **Menus:** Photo > Copy or Move To, and File > Export With Preset.
    Ctrl+Alt+1–9 run the first nine copy/move presets. Ctrl+Z undoes the last
    move.
- **Sidecars travel with their photo.** That means `name.xmp` for NEF/DNG, and
  darktable-style `name.ext.xmp` for any photo. A JPG never takes `name.xmp`,
  because that belongs to the raw file of a RAW+JPEG pair.
- **Renaming:** when a photo is renamed to avoid a clash (`DSC_1-2.NEF`), its
  sidecar is renamed to match (`DSC_1-2.xmp`). A clash with either name counts.
- **Replace:** "Replace" never overwrites the source. When the replaced photo
  had a sidecar that the incoming photo lacks, the old sidecar goes to the
  trash so it can't describe the new photo.
- **Moving:**
  - On the same drive, a move is a rename.
  - Across drives, the photo is copied, the copy is checked (same SHA-256), and
    only then is the original deleted.
  - If any file of a photo fails, that photo's already-moved files are put
    back.
- **Undo:** "Undo Last Move" moves the last batch back if the original names
  are still free.
- **Ordering:** copy, move and undo run on the same single background worker as
  metadata writes, so a pending rating change can't land in the old location.
  Copy/move and export don't run at the same time.
- **Storage:** presets live in settings.json. Defaults are "Copy to Temp
  folder" (`~/Temp`) and "Export for Web" (JPEG, 2048 px, quality 85,
  `~/Pictures/Exported/Web`). `~` is expanded when a preset runs.
- **Tab layout:** the side panel's tabs move to the left edge, so six word
  labels fit without scroll arrows.

## Changes 2026-11-30 (version 1.1.0)

- **DNG information has a third setting, "auto",** which is the new default. It
  uses the `name.xmp` next to the DNG when there is one, and the inside of the
  DNG otherwise. Newer Adobe software writes DNG sidecars, marked
  `photoshop:SidecarForExtension="DNG"`. A saved 1.0 setting of
  "sidecar" carries over; anything else becomes "auto".
- **A JPEG-compressed TIFF preview** (how phones and Adobe store DNG
  previews) is unwrapped to plain JPEG before decoding. libtiff can't decode
  exiv2's wrapper.
- **Exposure details** are also read from IFD0 (TIFF/EP), where phone DNGs
  keep them.
- **Layout:**
  - The side panel's tabs became wrapping page buttons, and panel content
    wraps, so the panel can be about 250 px wide.
  - Both side panels collapse to a thin strip with a triangle (outward =
    collapse, inward = expand).
  - The View menu also hides the toolbar and the address bar.
- **Large view:**
  - The toolbar's View Larger button becomes Back to Thumbnails.
  - A Zoom drop-down replaces Fit/Actual: Fit to Window, 25%–800%, Zoom
    In/Out.
  - The mouse wheel zooms around the pointer, and left-drag pans.
  - Double-click or Z switches between Fit and 100%.
  - A size pyramid of cairo surfaces keeps zoom and pan smooth.

- **The NEF file type is now called RAW** and covers camera raw formats by
  extension (NEF, CR2, CR3, ARW, RAF, ORF, RW2, PEF and others, from Adobe
  Camera Raw's list). They are handled exactly as NEF was: a sidecar, and the
  file is never written. Details shows the real format ("RAW (CR3)"). The File
  type filter lists the raw formats in the folder ("RAW (NEF, CR3)").

## Changes 2026-12-01 (version 1.2.0)

- **Several windows:** the app stays a single GtkApplication process, but every
  launch now opens a new MainWindow (do_activate / do_open). That includes the
  taskbar's "Launch new instance", which re-runs the menu entry's Exec. There
  is also File > New Window (Ctrl+N), and the menu entry has a "new-window"
  action. Close Window is Ctrl+W, and Quit (Ctrl+Q) closes all windows.
  Preset and preference changes are broadcast to every window.
- **Large view layout:** the top line shows the photo number, the name, the
  rating as stars plus words, the label as a colored chip (the same markup as
  the thumbnails, shared through `grid.rating_markup` and
  `grid.label_markup`) and the pixel size, and it wraps when narrow. The
  bottom bar has Previous (left), the Zoom drop-down (center) and Next
  (right). A Close button was added beside Zoom on 2026-12-04.

## Taskbar "Launch New Instance" (fix after 1.2.0)

- **The cause:** xfce4-panel's tasklist plugin (checked in 4.20.4: the
  `/proc/%d/exe` string plus `g_spawn_command_line_async` and
  `xfw_application_instance_get_pid`) runs `/proc/<window PID>/exe` with no
  arguments. For Lightbox that was `/usr/bin/python3.13`, which exits at once.
- **The fix:** `lightbox/runtime.py` puts a private interpreter in the user's
  cache folder, laid out like an installation:
  - `bin/lightbox-photo-viewer`, a copy of python;
  - `lib/pythonX.Y`, a symlink to the stdlib;
  - a site folder holding a `.pth` that adds the system site folders and the
    app's base folder, and imports a hook.
- **Why not a venv:** a venv isn't recognized when the interpreter is started
  as `/proc/N/exe`. A prefix layout is, because Python finds its prefix from
  the resolved executable.
- **The hook:** when the copy is started with no arguments
  (`len(sys.orig_argv) == 1`), the hook execs `copy -P -m lightbox`. `-P`
  keeps the folder the taskbar runs in off `sys.path`.
- **Startup:** `__main__.run` execs onto the copy, rebuilt when the marker no
  longer matches the interpreter or the app's location. It falls back to the
  system Python on any failure.
- **Window class:** `GLib.set_prgname("lightbox-photo-viewer")` keeps WM_CLASS
  stable.
- **Verified:** with the real panel, its right-click "Launch New Instance"
  opens a new window.

## Changes 2026-12-04 (version 1.3.0)

- **Close in the large view:** a Close button sits next to the Zoom drop-down
  in the center of the bottom bar. It does the same as Escape and Back to
  Thumbnails.
- **Open With:**
  - **Model:** `lightbox/openwith.py` stores the list in the `open_with`
    setting. Each entry has a name and either a desktop file id (launched with
    `Gio.DesktopAppInfo`, so its own Exec line and `%f`/`%F` handling apply) or
    a command line.
  - **Commands:** the command is split like a shell would. `%F` takes all
    paths and `%f` starts the program once per path; otherwise the paths are
    appended. It is launched with `GLib.spawn_async` (no shell), and missing
    programs are reported in words.
  - **Detection:** on first start, installed RawTherapee, ART, darktable, GIMP,
    digiKam and Krita are added once (`open_with_detected`).
  - **Preferences:** a fourth page, Open With, reuses `PresetManager` with Add
    Installed Program… (programs registered for JPG or raw types) and Add
    Command….
  - **Menus:** File > Open With lists the programs, then Change Open With
    Programs…, which opens Preferences at that page. More than 10 photos asks
    first.
- **Right-click menu:** on thumbnails and on the large photo (also the Menu key
  and Shift+F10). It has these items:
  - View Larger / Back to Thumbnails
  - Star Rating and Color Label
  - Add Keywords…
  - Copy or Move To (the presets, Another Folder…, Change Presets…)
  - Export (Export tab settings, then the presets)
  - Open With

  The submenus are built by the same helpers as the menu bar's, so they always
  match. A right-click on an unselected photo selects just it; inside a
  selection the selection stays.

## Left to the builder

The exact widget arrangement, the default thumbnail size (Medium, 192 px) and the
export defaults: JPEG, 2048 px, quality 85, `~/Pictures/Exported`.

## Needs checking with real Adobe files

There are no Lightroom-written sample files on hand. These need checking with
real files:

- The CropAngle sign and pivot.
- Whether Adobe DNG previews are stored before or after orientation is applied.
