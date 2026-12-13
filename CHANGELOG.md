# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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