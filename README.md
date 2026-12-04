# Lightbox Photo Viewer

A photo viewer for Debian Linux. It browses folders of **JPG, DNG and RAW** photos and
shows them as thumbnails. You can rate them with stars, give them color labels and
keywords, filter by that information, and export resized copies.

Ratings, labels and keywords are saved as **XMP data, exactly where Adobe Bridge and
Lightroom Classic look for them**, so you can switch between Lightbox and Adobe software
without losing work.

Every button, menu and tab is labeled with words. There are no icon-only controls. The
app follows your **XFCE theme**, and any other installed GTK 3 theme can be picked in
Preferences.

## Install

You need Debian 12 ("bookworm") or newer. The app should also work on Ubuntu 22.04+ and
other Debian-based systems.

Copy this folder to the Debian computer, open a terminal in it, and run:

```sh
sh install.sh
```

This installs the Debian packages the app needs (it asks for your password through
`sudo`). It then installs the app for your user, adds **Graphics > Lightbox Photo
Viewer** to the Applications menu and creates the `~/.local/bin/lightbox-photo-viewer`
command.

Other options:

| Command | What it does |
|---|---|
| `sh install.sh --system` | Installs for every user, under `/usr/local` |
| `sh install.sh --no-deps` | Skips installing Debian packages |
| `sh packaging/build-deb.sh` | Builds `dist/lightbox-photo-viewer_1.3.0_all.deb`, which you install with `sudo apt install ./dist/lightbox-photo-viewer_1.3.0_all.deb` |
| `python3 -m lightbox` | Runs it straight from this folder, without installing |
| `sh uninstall.sh` | Removes it. Add `--purge` to also remove its settings. Your photos and `.xmp` files are never touched. |

The Debian packages used are `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`,
`gir1.2-gexiv2-0.10`, `python3-pil` and `libraw-bin`. The last one is optional: it is only
needed to convert raw data when exporting.

To open a folder (or the folder holding a photo) directly:

```sh
lightbox-photo-viewer ~/Pictures/2024-06-Trip
```

## Using it

* **Folders** (left): Home folder, Pictures, mounted drives and the whole computer. You
  can also type a path in the **Folder:** box. Turn on **Include photos in
  subfolders** to see a whole shoot at once.
* **Thumbnails** (middle): each photo shows its filename, its rating as stars *and*
  words ("3 stars", "Rejected", "No rating"), and its label as a colored chip with the
  label's name.
* **More than one window**: **File > New Window** (Ctrl+N) opens another window, so you
  can browse a different folder side by side. Starting Lightbox again from the menu, or
  with the taskbar's "Launch New Instance" (right-click its taskbar button), also opens
  another window. Presets and Preferences are shared by all windows.
* **Large view**: double-click a photo, or press Enter or **View Larger**, to see it
  large.
  * The **View Larger** button becomes **Back to Thumbnails**.
  * The top line shows the photo's name, its rating as stars, its colored label and
    its size, the same way as under the thumbnails.
  * **Previous** (bottom left) and **Next** (bottom right) step through the photos,
    with the **Zoom** control and a **Close** button between them. **Close** (or
    Escape) goes back to the thumbnails.
  * The **Zoom** drop-down offers Fit to Window and 25% to 800%.
  * The mouse wheel zooms in and out around the pointer.
  * Dragging with the left button moves around a zoomed photo.
  * Double-click (or Z) switches between Fit to Window and 100%.
  * Each photo opens fitted to the window. Previous and Next keep the zoom, which helps
    when comparing a burst.
* **Right-click menu**: right-click a thumbnail, or the photo in the large view, for a
  menu with these items:
  * View Larger (or Back to Thumbnails)
  * Star Rating
  * Color Label
  * Add Keywords
  * Copy or Move To, which lists your copy and move presets
  * Export, which lists your export presets
  * Open With

  Right-clicking a photo that isn't selected selects just that photo. Right-clicking
  inside a selection keeps the whole selection, so the menu acts on all of it. The
  Menu key or Shift+F10 opens the same menu from the keyboard.
* **Open With**: **File > Open With** (and the right-click menu) opens the selected
  photos in another program, such as RawTherapee, darktable or GIMP. See
  [Open With programs](#open-with-programs) below.
* **Hiding parts of the window**:
  * The thin bar beside each side panel has a small triangle. When it points toward
    the window edge, it hides the panel; when it points inward, it brings the panel
    back. Dragging a hidden panel's divider also brings it back.
  * The **View** menu has the same switches, plus **Show Toolbar** (the first row of
    buttons) and **Show Address Bar** (the Folder box).
* **Side panel** (right): its page buttons wrap onto more rows when you drag the panel
  narrower. The pages are:
  * **Rating & Label**: buttons for No rating, 1–5 stars, Rejected, and each color
    label.
  * **Keywords**: add keywords to the selected photos, or tick and untick the
    keywords already used in the folder.
  * **Filters**: rating (any, at least, exactly, at most, rejected only), label, file
    type, keywords (any or all), camera, lens, date taken and filename.
  * **Copy & Move**: one-click preset buttons such as "Copy to Temp folder", plus
    copying or moving to a folder you pick, and Undo Last Move (see below).
  * **Export**: one-click export presets, or your own format, size, quality and
    destination (see below).
  * **Details**: camera information, where the photo's information is saved, and
    whether it has Lightroom edits.

### Keyboard shortcuts

The shortcuts are the same as Lightroom's. They are also listed under **Help > Keyboard
Shortcuts**.

| Keys | Action |
|---|---|
| 0 to 5 | Set the star rating (0 = no rating) |
| 6, 7, 8, 9 | Set the Red, Yellow, Green or Blue label. Press the key again to remove it. |
| Ctrl+0 to Ctrl+9 | The same, using Adobe Bridge's keys |
| Alt+Delete | Mark as Rejected |
| Enter / Escape | Open or close the large view |
| Left / Right | Previous or next photo in the large view |
| + / - or mouse wheel | Zoom in or out in the large view |
| Z or double-click | Switch between Fit to Window and 100% |
| Ctrl+A, Ctrl+Shift+A, Ctrl+I | Select all, select none, invert the selection |
| Ctrl+Alt+1 to Ctrl+Alt+9 | Run the first nine copy or move presets |
| Ctrl+Z | Undo the last move |
| Ctrl+K / Ctrl+E | Go to Keywords / Export |
| F5, Alt+Up, Ctrl+O, F11 | Refresh, up one folder, open a folder, full screen |
| Ctrl+N, Ctrl+W, Ctrl+Q | New window, close this window, quit (close all windows) |
| Menu key or Shift+F10 | Open the right-click menu for the selected photos |

Number keys never interfere with typing in text boxes.

## Compatibility with Adobe Bridge and Lightroom Classic

| File type | Where ratings, labels and keywords are saved |
|---|---|
| JPG | Inside the file, as XMP. IPTC keywords and Windows' EXIF rating are kept in step if the file already has them. |
| RAW | In a separate `NAME.xmp` file next to the photo, just like Adobe programs. **The raw file itself is never changed.** Existing sidecars are updated, and everything else in them (such as Lightroom develop settings) is kept. |

**RAW** covers camera raw formats other than DNG, recognized by file extension:

* Nikon NEF and NRW
* Canon CR2, CR3 and CRW
* Sony ARW, SR2 and SRF
* Fujifilm RAF
* Olympus and OM System ORF
* Panasonic and Leica RW2, RWL and RAW
* Pentax PEF
* Samsung SRW
* Hasselblad 3FR and FFF
* Phase One IIQ
* Kodak DCR and KDC
* Sigma X3F
* a few others

**Details** shows each photo's actual format, such as "RAW (CR3)". The **File type**
filter lists the raw formats in the open folder, such as "RAW (NEF, CR3)".
Thumbnails use the preview the camera stores in the file. A format whose preview
can't be read shows "No preview available", but it can still be rated, labeled,
copied and moved.
| DNG | **Automatic** (the default): in the `NAME.xmp` file next to the DNG when there is one (newer Adobe software writes these), otherwise inside the DNG. Preferences can choose "always inside the DNG" or "always a separate .xmp file" instead. |

* **Stars** are `xmp:Rating` (0–5). Bridge's **Rejected** is rating −1.
* **Keywords** are `dc:subject`. Removing a keyword also removes matching entries from
  Lightroom's keyword hierarchy (`lr:hierarchicalSubject`).
* **Color labels** are saved as their *name*, and Adobe programs use different
  names:
  * Lightroom: Red, Yellow, Green, Blue, Purple.
  * Bridge: Select, Second, Approved, Review, To Do.

  Lightroom shows a label as white unless the name matches its current label set
  (**Metadata > Color Label Set**). Lightbox recognizes all of these names when
  reading. In **Edit > Preferences > Labels**, choose which names it writes:
  Lightroom's (the default), Bridge's, Lightroom's "Review Status" set, or your own.
* **Lightroom doesn't watch for changes.** After changing photos in Lightbox, select
  them in Lightroom and choose **Metadata > Read Metadata from Files**. Bridge picks up
  changes by itself.
* A rotation made in Lightroom for a raw photo (`tiff:Orientation` in its XMP) is
  respected by thumbnails, the large view and exports.

## Copy and move presets

The **Copy & Move** tab has one button per preset. Each button copies or moves the
selected photos to its folder in one click. The first nine presets also have keyboard
shortcuts (Ctrl+Alt+1 to 9), and every preset is listed under **Photo > Copy or Move
To**. "Copy to Temp folder" (`~/Temp`) is there to start with.

* **Add, change or remove presets** under **Change copy and move presets**. Each
  preset has:
  * a button name
  * Copy or Move
  * a folder (created when first used)
  * what to do when a file with the same name is already there: add a number, skip,
    or replace
* **Copy to Another Folder… / Move to Another Folder…** ask for a folder each time.
* **The `.xmp` file always goes with its photo**, so ratings, labels, keywords and
  Lightroom edits are never left behind.
  * If a photo has to be renamed because its name is taken (`DSC_1-2.NEF`), its
    `.xmp` file is renamed to match (`DSC_1-2.xmp`).
  * The JPG of a RAW+JPEG pair doesn't take the raw file's `.xmp`.
* **Moves are careful:**
  * On the same drive, a move is a rename.
  * Between drives, each file is copied, the copy is checked against the original,
    and only then is the original deleted.
  * If any part fails, the photo is put back the way it was.
* **Undo Last Move** (Ctrl+Z) moves the last batch back.
* **Lightroom loses track of moved photos.** It shows photos moved outside it as
  missing. Click the photo's missing-file badge and choose **Locate**, or use
  **Library > Find Missing Photos**. Copying doesn't affect Lightroom.

## Export presets

The top of the **Export** tab has one button per export preset. A preset button
exports the selected photos right away with that preset's format, size, quality and
folder. The presets are also listed under **File > Export With Preset**. "Export for
Web" (JPEG, 2048 pixels, quality 85, into `~/Pictures/Exported/Web`) is there to start
with.

* **Add Preset…** starts from whatever is set in the Export form below.
* **Edit…** changes any of a preset's settings.

## Open With programs

**File > Open With** and the right-click menu's **Open With** list other programs. Pick
one to open the selected photos in it. Manage the list in **Edit > Preferences > Open
With**, or with **Change Open With Programs…** at the bottom of the menu.

* **Add Installed Program…** lists the installed programs that say they open JPG or raw
  photos.
* **Add Command…** adds any program by its command, for example `rawtherapee`. Use
  **Choose Program…** to pick it from the disk.
* The selected photos are added at the end of the command. To put them somewhere
  else, write `%F` where all of them go. Write `%f` to start the program once for each
  photo.
* **Edit…**, **Remove**, **Move Up** and **Move Down** change the list. Removing a
  program only takes it off the menu; the program stays installed.

The first time Lightbox starts, it adds the photo editors it finds: RawTherapee, ART,
darktable, GIMP, digiKam and Krita. After that the list only changes when you change
it. Opening more than 10 photos at once asks first.

Lightbox doesn't notice files that the other program saves into the folder. Press
**Refresh** (F5) to see them.

## Export and Lightroom / Camera Raw edits

Choose the photos, then the **Export** tab:

* **Format**: JPEG, PNG, TIFF or WebP.
* **Quality**: for JPEG and WebP (1–100).
* **Size**: original, or a longest side in pixels, with **Don't enlarge smaller
  photos**.
* **Where to save**: a folder, an optional text to add to file names, and what to do
  when a name is taken (add a number, replace, or skip).
* **Photo information**: date, camera, rating, label, keywords and copyright are
  copied. GPS location is only included if you tick it.

Lightroom and Camera Raw edits are saved as settings, not as changed pixels, and
Adobe's processing engine isn't available on Linux. So:

* **Crop and straighten** from Lightroom/Camera Raw are applied exactly to every
  export.
* **DNG files** contain a preview image. When Adobe software has rendered it, it
  includes **all** your edits, and Lightbox exports from it.
  * In Lightroom Classic, refresh it with **Metadata > Update DNG Previews &
    Metadata**.
  * The preview is only as large as Lightroom made it. To export at full size, set
    **Preferences > File Handling > Import DNG Creation > JPEG Preview** to **Full
    Size** before updating.
  * The export results warn you when the preview is smaller than the size you asked
    for, or older than the latest change.
* **Other edits** (exposure, color and so on) on RAW and JPG files can't be carried
  over, and every export result says so for each photo.
* **Raw files without an Adobe preview** are exported from either the camera's
  built-in JPEG (fast, usually full size) or a fresh conversion of the raw data
  with LibRaw (`libraw-bin`).

Tip: to export RAW files with all their Lightroom edits, convert them to DNG in Lightroom
(**Library > Convert Photos to DNG**, with full-size previews).

## Themes

Lightbox is a GTK 3 app, so it follows the theme chosen in **XFCE Settings >
Appearance**, and it changes as soon as you pick another one there. In **Edit >
Preferences > Appearance** you can:

* use a different installed theme (from `/usr/share/themes`, `~/.themes` or
  `~/.local/share/themes`)
* ask for the theme's dark version

## Thumbnails

Thumbnails are cached in `~/.cache/thumbnails`, the shared cache Thunar uses, following
the freedesktop.org thumbnail specification. Preferences can move them to a private
cache instead.

## Testing

The test suite runs on Debian with the packages above plus `python3-pytest`:

```sh
python3 -m pytest
```

It covers:

* reading and writing ratings, labels and keywords in JPG files, RAW sidecars and DNG files
* keeping Lightroom develop settings intact
* read-only and damaged files
* filters and sorting
* crop and straighten geometry
* every export format, name conflicts, Adobe DNG previews and raw conversion
* copying and moving with sidecars, numbered renames, moves between drives, rollback
  and undo
* presets
* the background loader

The tests make their own sample photos.

## Lightbox's own copy of Python

XFCE's taskbar starts "Launch New Instance" by running the program file of the window's
process, without its command line. For most Python apps that's the bare Python
interpreter, which starts and quits, so nothing happens.

To make this work, Lightbox runs on its own copy of the system's Python:

* **Where it lives:** in `~/.cache/lightbox-photo-viewer`, about 7 MB, made on first
  start. It shows up as `lightbox-photo-viewer` in process lists.
* **What it does differently:** when that copy is started with no arguments, as the
  taskbar does, it starts Lightbox. Lightbox then opens a new window. Other Python
  programs aren't affected.
* **Upkeep:** the copy is made again automatically after Python is updated or Lightbox
  is moved. Deleting it is harmless; `sh uninstall.sh --purge` removes it.
* **Fallback:** if the copy can't be made or run, Lightbox runs normally on the system
  Python. Only the taskbar's "Launch New Instance" stops working.
* **Turning it off:** set `LIGHTBOX_NO_RUNTIME=1` to run without the copy.

## Known limits

* **Crop and straighten** follow darktable's reading of Adobe's settings. Check
  them against Lightroom with a few of your own straightened photos.
* **JPG files whose XMP is larger than 64 KB** (very large keyword lists, or
  Lightroom history saved into JPGs) may not be writable. The app reports this; it
  doesn't damage the file.
* **Raw conversion** uses LibRaw. Some very new camera formats, such as Nikon's
  "High Efficiency" NEF, may not convert. In that case, use "The camera's built-in
  JPEG".
