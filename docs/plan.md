# Lightbox Photo Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A GTK 3 photo viewer for Debian/XFCE. It browses folders of JPG, DNG
and NEF photos, and reads and writes Adobe-compatible rating, label and keyword
XMP data. It filters by metadata and exports resized copies.

**Architecture:** The `lightbox` package has a non-UI core and a `lightbox/ui`
layer.

- Core modules: metadata, previews, thumbnail cache, library scan, filters,
  geometry and export. All of them can be tested with pytest under Xvfb-free
  conditions.
- The UI layer is built from GTK 3 widgets.
- Background threads do the I/O and hand results to the main loop with
  `GLib.idle_add`.
- Every GExiv2 call is serialized behind `exiv.LOCK`.

**Tech Stack:** Python 3.13, PyGObject, GTK 3, GExiv2 0.14 / exiv2 0.28, Pillow,
and LibRaw's `dcraw_emu`. All of them come from Debian 13 packages.

**Spec:** `docs/design.md`

## Global Constraints

- Every control is labeled with words. No icon-only buttons and no image menu
  items. Unmodified-key shortcuts (0–9) are never registered as accelerators,
  so they can't eat typing in text fields.
- Never write into a NEF file.
- Metadata writes only touch `xmp:Rating`, `xmp:Label`, `dc:subject` (plus
  matching `lr:hierarchicalSubject` leaves on removal),
  `Iptc.Application2.Keywords` (JPG, only if already present) and
  `xmp:MetadataDate` (not for embedded DNG).
- Rating range is -1 to 5. 0 means "No rating" and -1 means "Rejected".
- The default label set is Lightroom's: Red, Yellow, Green, Blue, Purple.
- Export defaults: JPEG, longest side 2048, don't enlarge, quality 85, output
  to `~/Pictures/Exported`, "add a number" on name conflicts, GPS off.
- GTK 3 only, with no hard-coded theme colors except label colors.

## Review Focus

1. A Lightroom sidecar holding develop settings (`crs:` sequences and
   structs): after a rating write, every other property must still be present
   with the same value. This is tested in Task 2.
2. A read-only photo file or folder, such as a locked card or a NAS share:
   the write fails with a clear per-file message, other files continue, and
   the original is unchanged. This is tested in Task 2.
3. Corrupt, zero-byte or preview-less files: the folder still loads, the tile
   says "No preview available", and metadata returns with `error` set. This is
   tested in Tasks 2 and 3.
4. RAW+JPEG pairs (`DSC_1.NEF` and `DSC_1.JPG`) exported to the same format:
   no overwrite, and the second becomes `DSC_1-2.jpg`. This is tested in
   Task 5.
5. Switching folders while thumbnails load: no stale results from the old
   folder. This is tested in Task 6 (loader generation test).

---

### Task 1: Labels, settings and test fixtures

**Files:**
- Create: `lightbox/__init__.py`, `lightbox/labels.py`, `lightbox/settings.py`,
  `lightbox/constants.py`, `tests/fixtures.py`, `tests/conftest.py`,
  `tests/test_labels.py`

**Interfaces:**
- `constants.photo_kind(path) -> str | None` returns `"JPG"`, `"DNG"`,
  `"NEF"` or `None`, ignoring case.
- `labels.COLORS` lists the color keys. `labels.COLOR_WORDS`,
  `labels.COLOR_HEX[color] -> (bg, fg)` and `labels.LABEL_SETS[key] -> (title,
  names5)` hold the color data.
- `labels.LabelScheme(set_key, custom_names)` provides:
  - `.color_of(text) -> str | None` returns a color key, `"other"`, or `None`
    when the text is empty.
  - `.write_name(color) -> str`.
  - `.describe(text) -> str` returns "No label", "Red", "Red (Select)" or
    "Other label: X".
- `settings.Settings(path=None)` provides `.get(k)`, `.set(k, v)` and
  `.save()`, with a flat `DEFAULTS` dict.
- `tests/fixtures.py` provides `make_jpeg(path, size, orientation=1,
  exif=True)`, `make_nef(path, size, orientation=1)` and `make_dng(path, size,
  adobe_preview=False, cfa=True)`. It also provides `write_sidecar(path,
  **props)`, and `build_tiff(...)` as a minimal TIFF writer.

- [ ] Test: `LabelScheme("bridge", []).color_of("select") == "red"`.
- [ ] Test: `color_of("Purple") == "purple"`.
- [ ] Test: `color_of("Custom") == "other"`.
- [ ] Test: `color_of("") is None`.
- [ ] Test: `write_name("blue")` gives "Review" for the bridge set and "Blue"
  for the lightroom set.
- [ ] Test: `describe("Select") == "Red (Select)"`.
- [ ] Implement, then run `pytest tests/test_labels.py` and expect it to pass.

### Task 2: Metadata read/write (GExiv2)

**Files:**
- Create: `lightbox/exiv.py`, `lightbox/metadata.py`,
  `tests/test_metadata.py`

**Interfaces:**
- `exiv.LOCK` is an `RLock`. `exiv.Meta(path)` provides `get`, `get_multi`,
  `get_interpreted`, `set`, `set_multi`, `clear`, `has`, `tags()`, `save()`,
  `previews()` and `preview_bytes(props)`.
- `metadata.Crop(left, top, right, bottom, angle)`.
- `metadata.AdobePreview(application, made_at, width, height)`.
- `metadata.PhotoMeta` has these fields: `rating`, `label`, `keywords`,
  `date_taken`, `camera`, `lens`, `width`, `height`, `orientation`,
  `exposure`, `aperture`, `iso`, `focal_length`, `has_gps`, `storage`,
  `sidecar_path`, `crop`, `has_adobe_edits`, `adobe_preview`,
  `metadata_date` and `error`.
- `metadata.read_photo_meta(path, kind, dng_mode="embedded") -> PhotoMeta`.
  It never raises. Failures are returned in `error`.
- `metadata.write_photo_meta(path, kind, dng_mode="embedded", *, rating=UNSET,
  label=UNSET, add_keywords=(), remove_keywords=()) -> PhotoMeta`. It raises
  `MetadataWriteError(message)` on failure.
- `metadata.sidecar_path_for(path) -> str` returns the existing `.xmp`/`.XMP`
  file, or `<base>.xmp`.

- [ ] Tests, rating and label:
  - A JPG round-trips rating 3, label "Red" and keywords ["a", "b"].
  - Rating -1 reads back as -1.
  - Label "" removes the tag.
- [ ] Tests, NEF:
  - A write creates `DSC.xmp` and leaves the NEF's bytes unchanged
    (compare sha256).
  - An uppercase `DSC.XMP` that already exists is the one used.
  - When there is no sidecar, rating is read from the NEF's own XMP, and the
    first write seeds the new sidecar with it.
- [ ] Tests, DNG:
  - The default writes inside the file.
  - `dng_mode="sidecar"` writes `x.xmp` and leaves the DNG unchanged.
  - `MetadataDate` is not changed on an embedded DNG write.
- [ ] Tests, keywords:
  - Adding "Dog" when "dog" exists makes no duplicate.
  - Removing "dog" drops `lr:hierarchicalSubject` "Animals|Dog".
  - IPTC keywords are updated only when they were present.
- [ ] Review Focus 1: a sidecar with `crs:Exposure2012`,
  `crs:ToneCurvePV2012` (seq) and `crs:HasCrop`/`CropAngle` keeps every
  `Xmp.crs.*` value after a rating write.
- [ ] Review Focus 2: a JPG chmod 0444 in a 0555 folder makes the write raise
  `MetadataWriteError`, and the file's sha256 is unchanged.
- [ ] Review Focus 3: a zero-byte `.jpg` makes `read_photo_meta` return
  `error != ""` without raising.
- [ ] Tests, read-only fields:
  - Crop is parsed from the sidecar.
  - `adobe_preview` is set when `PreviewApplicationName` is "Adobe Photoshop
    Lightroom Classic".
  - Orientation precedence: for NEF/DNG, XMP `tiff:Orientation` wins over
    EXIF. For JPG, EXIF wins.
- [ ] Implement, then run `pytest tests/test_metadata.py` and expect it to
  pass.

### Task 3: Previews, thumbnails and the thumbnail cache

**Files:**
- Create: `lightbox/previews.py`, `lightbox/thumbcache.py`,
  `tests/test_previews.py`

**Interfaces:**
- `previews.load_pixbuf(path, kind, max_side, orientation) ->
  GdkPixbuf.Pixbuf | None` handles JPG at scale and the best raw preview, then
  applies the orientation.
- `previews.choose_preview(sizes: list[tuple[w, h]], min_side) -> index`.
- `previews.raw_preview_image_bytes(path, min_side=None) -> (bytes, w, h) |
  None` (largest when `None`).
- `thumbcache.ThumbCache(shared=True, base=None)` provides
  `.size_class(px) -> str`, `.load(path, mtime, px, orientation)` and
  `.store(path, mtime, pixbuf, px, orientation)`.

- [ ] Test: `choose_preview([(160,120),(640,424),(6000,4000)], 256) == 1`.
- [ ] Test: with `min_side=8000`, the largest is chosen.
- [ ] Test: a NEF fixture with orientation 6 gives a portrait pixbuf
  (h > w).
- [ ] Test: a cache store then load works. Loading after the mtime changes
  returns `None`, and so does loading with a different orientation. The PNG
  has `Thumb::URI` equal to the file URI.
- [ ] Review Focus 3: `load_pixbuf` on a zero-byte or garbage file returns
  `None`.
- [ ] Implement, then run `pytest tests/test_previews.py` and expect it to
  pass.

### Task 4: Library scan, sort and filters

**Files:**
- Create: `lightbox/library.py`, `lightbox/filters.py`,
  `tests/test_library.py`, `tests/test_filters.py`

**Interfaces:**
- `library.PhotoItem(path, name, kind, size, mtime, meta=None, folder="")`
  also carries a `serial` int.
- `library.scan_folder(folder, recursive=False, show_hidden=False) ->
  list[PhotoItem]`.
- `library.sort_items(items, key, reverse) -> list`, where the key is one of
  `name`, `date`, `rating`, `label`, `type` or `modified`.
- `filters.FilterCriteria` is a dataclass with `.is_active()`.
- `filters.matches(item, criteria, scheme) -> bool`.

- [ ] Test: `.JPG`/`.Nef` files are found, `.xmp`/`.txt` files are ignored,
  hidden files are skipped, and recursive mode finds subfolder files.
- [ ] Test: natural sort puts `IMG_2` before `IMG_10`.
- [ ] Test: rating filters `at_least 3`, `exactly 0`, `rejected` and
  `hide_rejected`.
- [ ] Test: the label set `{"red","none"}` works.
- [ ] Test: keywords match with any or all modes, ignoring case.
- [ ] Test: a date range excludes undated photos.
- [ ] Test: camera, kind and filename substring filters work.
- [ ] Implement, then run `pytest tests/test_library.py tests/test_filters.py`
  and expect it to pass.

### Task 5: Geometry and export

**Files:**
- Create: `lightbox/geometry.py`, `lightbox/export.py`,
  `tests/test_export.py`

**Interfaces:**
- `geometry.orient_image(img, orientation) -> Image`.
- `geometry.apply_adobe_crop(img, crop) -> Image`. The rotation is
  counterclockwise by `crop.angle` about the image center, with `expand=True`.
  The corners `(L·W, T·H)` and `(R·W, B·H)` are rotated the same way, and their
  axis-aligned box is the crop.
- `export.ExportOptions` (defaults per Global Constraints).
- `export.ExportResult(source, output, ok, skipped, notes)`.
- `export.export_photo(item, opts) -> ExportResult`.
- `export.output_path_for(src, opts) -> str | None`.
- `export.find_raw_converter() -> str | None`.

- [ ] Test: crop `(0.25, 0.25, 0.75, 0.75, 0)` on a 400×200 image gives
  200×100.
- [ ] Test: angle 90 on a square with a centered crop keeps the size.
- [ ] Test: orientation 6 on 300×200 gives 200×300.
- [ ] Test: a JPG 3000×2000 exported with longest side 1000 gives 1000×667
  JPEG.
- [ ] Test: quality 30 produces a smaller file than quality 95.
- [ ] Test: PNG, TIFF and WebP open with the right format.
- [ ] Test: `no_enlarge` keeps a 500 px source at 500.
- [ ] Review Focus 4: exporting `DSC_1.NEF` and `DSC_1.JPG` gives `DSC_1.jpg`
  and `DSC_1-2.jpg`. "skip" makes the result `skipped`, and "replace"
  overwrites.
- [ ] Test: a DNG with an Adobe preview uses it, the notes mention "Adobe's
  edited preview", and no crop is applied twice.
- [ ] Test: a NEF with a sidecar crop and `raw_source="camera_jpeg"` gets the
  crop applied, and the notes say other edits were not applied.
- [ ] Test: a DNG with CFA and `raw_source="convert"` decodes via `dcraw_emu`
  when available (skipped otherwise).
- [ ] Test: `include_info` copies the rating and keywords to the output, sets
  Orientation 1, and removes GPS unless `include_gps` is on.
- [ ] Implement, then run `pytest tests/test_export.py` and expect it to pass.

### Task 6: UI shell, folders, grid, loader and viewer

**Files:**
- Create: `lightbox/__main__.py`, `lightbox/ui/app.py`,
  `lightbox/ui/window.py`, `lightbox/ui/folders.py`, `lightbox/ui/grid.py`,
  `lightbox/ui/viewer.py`, `lightbox/ui/widgets.py`, `lightbox/ui/theme.py`,
  `lightbox/loader.py`, `tests/test_loader.py`

**Interfaces:**
- `loader.FolderLoader(read_meta, make_thumb, post)`. The `post` argument
  defaults to `GLib.idle_add` and can be injected for tests. It provides
  `.start(items, gen)`, `.prioritize(paths)` and `.cancel()`. Its callbacks
  are `on_meta(gen, item, meta, serial)`, `on_thumb(gen, item, pixbuf)` and
  `on_progress(gen, done, total)`.
- `theme.list_themes() -> list[str]` and `theme.apply(settings)`.

- [ ] Review Focus 5: after `start(gen=1)` and then `start(gen=2)`, no
  callback with gen 1 arrives after the second start (fake reader with
  sleeps).
- [ ] Build the window: menu bar, toolbar, path bar, folders, grid stack,
  side notebook and status bar.
- [ ] Verify by running under Xvfb and taking a screenshot with fixture photos.

### Task 7: Side panels and preferences

**Files:**
- Create: `lightbox/ui/panel_rating.py`, `panel_keywords.py`,
  `panel_filters.py`, `panel_export.py`, `panel_details.py`, `prefs.py`

- [ ] Verify under Xvfb, using xdotool keys 3, 6 and 6 on a selected photo.
  The sidecar should get rating 3 and the label should be toggled off.
  Filtering to "at least 3 stars" should show the right count, and an export
  should produce files.

### Task 7b: Copy, move and export presets

**Files:**
- Create: `lightbox/presets.py`, `lightbox/transfer.py`,
  `lightbox/ui/export_form.py`, `lightbox/ui/presets_ui.py`,
  `lightbox/ui/panel_transfer.py`, `tests/test_transfer.py`,
  `tests/test_presets.py`
- Modify: `lightbox/settings.py`, `lightbox/ui/panel_export.py`,
  `lightbox/ui/window.py`, `README.md`

**Interfaces:**
- `presets.TransferPreset(name, action="copy", folder="", conflict="number")`
  provides `.to_dict()`, `.from_dict(d)` (which returns None when invalid) and
  `.describe()`.
- `presets.ExportPreset(name, options: ExportOptions)` provides the same
  methods. `dng_mode` is never stored.
- `presets.load_transfer_presets(settings)`,
  `presets.save_transfer_presets(settings, presets)` and the `export_`
  versions of both.
- `transfer.companion_files(path, kind) -> list[str]`.
- `transfer.choose_targets(src, companions, folder, conflict, reserved) ->
  (photo, [companions])`, or `(None, None)` for a skip.
- `transfer.transfer_photo(path, kind, action, folder, conflict, reserved=())
  -> TransferResult(source, action, ok, skipped, dest, pairs, notes)`.
- `transfer.undo_moves(pairs) -> list[str]` returns the problems it found.

- [ ] Test: copying a NEF brings its `.xmp` along, and the sources stay.
- [ ] Test: moving a NEF moves both files, and undo restores both.
- [ ] Test: a name clash with only the sidecar name still numbers both
  (`DSC-2.NEF` and `DSC-2.xmp`).
- [ ] Test: skip mode writes nothing.
- [ ] Test: replace mode overwrites, never replaces the source, and moves a
  stale destination sidecar out of the way.
- [ ] Test: copying into the same folder is skipped.
- [ ] Test: a darktable-style `x.NEF.xmp` travels with the photo. A JPG
  doesn't take the raw file's `x.xmp`.
- [ ] Test: a move across drives (rename raises EXDEV) copies, verifies, then
  deletes.
- [ ] Test: when a sidecar fails to move, the photo is moved back.
- [ ] Test: a move from a read-only folder raises an error and changes
  nothing.
- [ ] Test: presets round-trip, bad entries are dropped, and the default
  presets exist.
- [ ] Verify in Xvfb: a preset button copies the selection, Move then Undo
  round-trips the files, an export preset writes files, and the tabs fit
  without scroll arrows.

### Task 8: Packaging and docs

**Files:**
- Create: `bin/lightbox-photo-viewer`, `data/lightbox-photo-viewer.desktop`,
  `install.sh`, `uninstall.sh`, `packaging/build-deb.sh`, `README.md`

- [ ] Verify: `bash packaging/build-deb.sh` produces a `.deb`, and
  `dpkg -i` + `lightbox-photo-viewer --version` works in WSL Debian.
