# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.25.2] - 2026-12-16
### Fixed
- Use the Qt6-compatible rollback flag when writing imported features.

## [0.25.1] - 2026-12-16
### Fixed
- The ZIP and multi-file selector is wider and keeps the first data row visible even when folder paths are long. Hover over a folder to see its full path.

## [0.25.0] - 2026-12-16
### Added
- When no existing layer matches the selected geometry type, a yellow hint below the layer selector suggests checking the type or creating a new layer.

## [0.24.1] - 2026-12-16
### Changed
- The Full Extent button has a 10-pixel inset from the top and right edges of the preview map.
- The minimum-points message uses the same yellow banner as the coordinate system warning.

## [0.24.0] - 2026-12-16
### Added
- The preview map has a Full Extent button to bring all preview objects back into view.
- Manual entry shows the minimum number of rows needed for line and polygon geometry until enough rows are added.

### Fixed
- New layers no longer cause an error when the main map zooms to the imported objects.
- Polygon and multipolygon rows are editable before a ring can be built, and empty or invalid coordinates no longer count as `(0, 0)` in preview calculations.
- Import reports failed object writes and GeoPackage saves instead of treating them as successful.
- Non-finite coordinates are rejected, and Insert cannot switch a spatial file preview into manual entry.
- The saved vertex numbering mode is restored in the selected interface language.

## [0.23.4] - 2026-12-15
### Fixed
- Delimiter change now re-parses all loaded text files after multi-file / ZIP loading (`_multi_sources` keeps raw texts and Excel blocks; `_reload_multi_sources_by_delimiter()`). Previously the table did not change because `_source_text` was empty for multi-file loads. Excel sources are kept as is.
- Auto delimiter detection: with equal consistency the delimiter giving more numeric cells wins — a decimal comma inside numbers (`443519,97`) is no longer taken for a column separator when a tab/semicolon delimiter is present.

### Changed
- Help (RU/EN): delimiter auto-detection and re-parsing on delimiter change documented (including multi-file and ZIP loading).

## [0.23.3] - 2026-12-15
### Fixed
- Preview table: Ctrl+Insert now inserts a row below (the plain Insert check ran first, so Ctrl+Insert behaved as Insert).
- Manual entry: the «№» column is renumbered 1..N after adding, deleting or moving rows; «Vertex name» keeps user-entered values (an empty name gets the row number as default).
- Preview table: after moving rows the selection and focus stay on the moved rows, so Ctrl+↑/↓ can be pressed repeatedly without re-selecting.
- Preview table: removed the misleading `Del` shortcut label from the «Delete» context-menu item (row deletion works via the context menu only).

## [0.23.2] - 2026-12-15
### Fixed
- Qt6 compatibility: preview-table hotkeys used PyQt5-only unscoped enum constants (`Qt.Key_Insert`, `Qt.ControlModifier`, etc.). They now go through the compatibility block: `_QT_KEY_INSERT`, `_QT_KEY_C`, `_QT_KEY_UP`, `_QT_KEY_DOWN`, `_QT_CONTROL_MODIFIER` (scoped `Qt.Key.*` / `Qt.KeyboardModifier.*`) — works on QGIS 3.28 (PyQt5 5.15+) and QGIS 4.x (PyQt6).

## [0.23.1] - 2026-12-14
### Fixed
- Multi-file merge: coordinate columns are detected per file (X/Y headers first; counter/id columns like «Номер» are never treated as coordinates).
- Multi-file merge: source columns keep the original order and values from the files (no reordering of non-coordinate columns, no moving coordinates to the end).
- Multi-file merge: coordinate kind (degrees vs projected) is now compared between files — mixed files are rejected.
- File-selection dialog: on a structure-mismatch warning, OK returns to the same dialog with the same check marks (cancel or deselect a file); table, map and file path stay unchanged until a valid selection is confirmed.
- Single-file load: numeric-column detection skips counter/id columns, so auto-mapping picks real coordinates.
- Multiple ZIP archives: selecting several `.zip` files (or a mix of archives and ordinary files) opens one unified tree dialog (archive path → folders → files) with the first data row; selected files from all archives are merged and structure-checked.

## [0.23.0] - 2026-12-14
### Added
- Loading progress bar at the bottom of the window (single file, multiple files, ZIP archives — «File N of M: name»).
- Unified selection dialog for ZIP archives and multiple selected files: shows the file path and the first data row (headers/empty rows skipped; Excel read via GDAL/OGR).
- Multiple files are parsed separately (own headers, delimiter, coordinate columns) and merged into one table; file boundaries are kept. Incompatible file structures (different column count, coordinate positions, format or headers) are rejected with a warning that lists each file's structure; the preview table is left unchanged.
- File-selection dialog info text corrected for local files (no «archive» wording).
- «⚙ → Format» dialog: table settings group — max rows per feature (80) and max features in preview (100), saved in QgsSettings (preview_max_vertices / preview_max_objects).
- Preview table: limits by feature rows and object count; hidden rows collapse into «... rows hidden: N ...». Hidden rows stay in the data and are fully used for map preview and import.

### Changed
- Help (RU/EN): documented context-menu row operations, manual entry, table limits, loading progress, ZIP/multi-file selector and table settings.
- `dialog.py`: added `_progress_show()`, `_progress_hide()`, `_first_data_line()`, `_read_excel_sample()`, `_local_file_sample()`, `_zip_file_sample()`, `_show_file_list_dialog()`, `_normalize_file_table()`, `_load_multi_sources()`, `_load_files_unified()`, `_max_vertices_per_object()`, `_max_objects_preview()`; ZIP selector rebuilt on `QTreeWidget`.

## [0.22.1] - 2026-12-14
### Fixed
- Map preview: a single point (or points with zero-width/zero-height extent) is now centered on the preview map instead of being hidden.
- Preview table: manual entry now validates the source CRS against the entered coordinates, using the same unit check as clipboard/file loading.
- Preview table: coordinate parsing is unified for manual entry, file and clipboard loading — the cell content decides how a value is parsed (decimal number or DMS), not the display-format setting.
- Preview table: the display format (decimal / ГГММСС) now affects only the result columns (→), not the source cells.
- Preview table: DMS cell values are normalized after input — `55 36 23.589` becomes `55°36'23.589"`.
- DMS parsing: values with symbols or comma decimal separator are accepted and normalized.
- DMS parsing: the minus sign is preserved for `-0°` values (e.g. `-0 30 15.25`).
- DMS parsing is independent of the selected CRS: manual DMS input is parsed even when the source CRS is projected.

### Changed
- `dialog.py`: added `normalize_hms_input()`, `_parse_decimal_or_hms()`, `_parse_coord_value()` and `_detect_units_manual()`.

## [0.22.0] - 2026-12-14
### Added
- Preview table: manual data entry now creates source columns automatically (№, vertex name, coordinates per CRS and order settings).
- Preview table: vertex name is editable and used as vertex label; default equals the counter number.
- Preview table: «№» column is read-only (auto-incremented).

### Changed
- Removed non-contiguous-row warnings: delete/move menu items and hotkeys are already disabled for non-contiguous selections.

### Fixed
- Manual entry: the first added row is now editable (coordinates and vertex name).

## [0.21.1] - 2026-12-14
### Fixed
- Translations: ZIP archive dialog, preview table context menu, coordinate parsing errors and format/headers placeholders are now translated in all 16 languages.
- Translations: hard-coded Russian strings replaced with `tr()` in `dialog.py` (format/headers labels, empty result warning, DMS parse errors).

### Changed
- `translations_data.py`: added 32 missing strings for all 15 non-Russian languages.
- Regenerated `i18n/plugin_*.ts` via `build_i18n.py` — no unfinished messages left.

## [0.21.0] - 2026-12-13
### Added
- ZIP archive support: load files from `.zip` archives with file selector dialog.
- Multiple file selection: "Неск. файлов" button for loading several files at once.
- Preview table: editable source columns with `ItemIsEditable` flag.
- Preview table: hotkeys with shortcut text (Insert, Ctrl+Insert, Ctrl+Up/Down, Ctrl+C, Del).
- Preview table: contiguity check for delete and move operations.
- Preview table: no separators between point objects.
- Preview table: correct column count for newly added rows.

## [0.20.0] - 2026-12-13
### Added
- Preview table: full context menu with separator groups (copy, add above/below, move up/down, delete).
- Preview table: add first row when empty (right-click or Insert key).
- Preview table: row selection for move/delete operations (single or multiple contiguous rows).
- Preview table: hotkeys — Insert (add above), Ctrl+Insert (add below), Ctrl+↑/↓ (move up/down).
- Preview table: warning when trying to move non-contiguous rows.

## [0.19.0] - 2026-12-13
### Fixed
- Header detection now correctly handles a single line of data (paste or file load) — the line is no longer falsely treated as a header.

## [0.18.0] - 2026-12-06
### Added
- New geometry type: **MultiLine** (several non-closed lines grouped into one feature).
- "New layer" / "Existing layer" radio buttons in the Result block.
- Import features into an existing project layer (compatible geometry filtered, missing fields auto-added).
- Red error bar for invalid layer selection (no compatible layers, CRS mismatch).
- "No compatible layer available" placeholder in the layer dropdown.
- Auto-zoom to new objects when a new layer is created.
- Localization expanded to 16 languages (added pt_BR, ja, ko, pl, tr, nl, ro, hu).

## [0.17.0] - 2026-11-07
### Added
- Help button in the dialog (bottom-left) opens local `HELP.html` / `HELP_ru.html` based on QGIS locale.
- Bilingual detailed documentation (English / Russian) with `build_help.py` to generate HTML.
### Fixed
- Changelog formatting in `metadata.txt` (`<br>` instead of literal `\n`).

## [0.16.4] - 2026-11-07
### Fixed
- Copy in preview table: whole selection via context menu and Ctrl+C (row, rectangle, Ctrl+click)

## [0.16.3] - 2026-11-01
### Fixed
- Critical: removed `QCoreApplication.installTranslator()` which broke the QGIS 4 (Qt6) UI (labels disappeared). Translations now live in a module variable `_active_translator` and are applied only through `tr(context, text)`, isolated to this plugin.
- Removed `DOCTYPE` declarations from `.ts` files to ensure compatibility with QGIS 3.28 where `defusedxml` is unavailable.

## [0.16.2] - 2026-11-01
### Security
- Added protection against XML bombs (XXE attacks) when parsing translation files.

## [0.16.1] - 2026-11-01
### Added
- Translations are now loaded directly from `.ts` files without the need for `lrelease`.

### Fixed
- Settings now persist correctly across language switches.
- Fixed a `KeyError` that occurred on non-Russian locales.

## [0.16.0] - 2026-11-01
### Added
- Added localization for 8 languages (ru, en, de, fr, es, it, zh, kk).
- Translated the UI, metadata, and standard dialog buttons.

## [0.15.18] - 2026-10-30
### Fixed
- Fixed a critical bug where the plugin failed to load on QGIS 3.28 (PyQt5) due to an `ImportError: QAction`.