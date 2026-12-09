# Validation — 8 December 2026

## Existing-tag autocomplete fix — 9 December 2026

The tag editor now retains a single completer and string model instead of replacing the completer during tag refresh. Enter finishes its completion event before committing and navigating, and duplicate navigation requests are coalesced. The regression types `food, friends`, advances, types `food` again with autocomplete visible, and then accepts `friends` through the popup. It checks tag reuse, saved assignments and exactly one advance. The full suite passed 11 tests. Test teardown disposes application windows while leaving autocomplete popup destruction to its Qt owner.

## New-workspace follow-up — 8 December 2026

Full regression suite after this change: **10 passed**.

Added prominent New project / New scan / New catalog controls and Ctrl+N. Unnamed JSON workspaces are checkpointed under `.state/projects/` before resetting; named projects retain their existing file. The reset waits for successful persistence. Classifier commits pending tags to the old SQLite catalog, then clears the active filters and preview for the new catalog. Source media stays unchanged.

Regression tests cover preserving old content, clearing the current workspace, blank recovery state, importing fresh media without mixing old items, and classifier tag/filter isolation. Rapid Batch additionally verifies that a failed checkpoint leaves the current project intact. Collage's import callbacks are isolated by project generation, and its controls fit a 1366×640 window with the new action visible.

## Functional and compatibility checks

9 tests passed. Coverage includes transactional multi-tag persistence, duplicate imports, rollback, parent/descendant Any/All queries, untagged/type/review filters, reparenting and cycle prevention, Enter committing before navigation, graph click-to-filter/review, native video playback/scrubbing, and background copy export. Copy tests verify unchanged source/output bytes, Unicode and duplicate names, existing destination preservation, missing-file reports, JSON/CSV manifests and cancellation. A 1,000-media structural graph test checks edges, cached layout and search.

Generated demo: six photos and one video assigned to Friends → Aditi / Sidd and College. Review, hierarchy controls and the native graph were visually inspected. Small graph nodes show thumbnails when zoomed in; fit-all at large scale uses placeholders until zoomed in.

## Independent installation check

The entire app source, scripts, tests and locally supplied FFprobe were copied to a temporary directory with **no sibling application folders**. `.state`, generated media, caches and Git metadata were omitted. The suite ran there with this repository's own `.venv` interpreter, no `PYTHONPATH`, and user site packages disabled. Assertions verified the package resolved from the temporary source and `sys.prefix` was the app's own environment. The parent workspace environment was not used.

Final isolated run: **9 passed in 7.30s**. Native Qt tests run individually in fresh processes rather than suppressing native-backend failures. `test.bat` uses the same local interpreter.

## Desktop inspection

The application launched on Windows with PySide6 6.12.1 / Python 3.11.9. Desktop captures were generated at normal 1450×850 and short 1366×640 logical window sizes (display scaling may enlarge PNG dimensions). The short-window checks passed and controls remained accessible. Captures are locally reproducible using `scripts/validate_local.py` and are intentionally excluded from Git.

## Measured synthetic workload

These are single-run wall-clock measurements on this development machine, using generated files. They are **not** a performance guarantee for personal HEIC/4K media or 1,000 simultaneous videos. Timing excludes fixture generation. Graph/matching measurements use metadata; import measurements read tiny generated JPEGs. Full-resolution preview memory was not benchmarked with 1,000 large real files.

```json
{
  "application": "rapid-media-classifier",
  "items": 1000,
  "synthetic": true,
  "import_seconds": 0.45334619999994175,
  "descendant_query_seconds": 0.007871799999975337,
  "graph_seconds": 0.5614506999995683,
  "short_window_actual_size": [
    1366,
    640
  ],
  "filmstrip_bottom": 607,
  "preview_cache_limit_bytes": 201326592
}
```

## Limits and reproducibility

- Run `test.bat` for functional tests. Run `scripts/generate_samples.py` then `scripts/validate_local.py` through the local `.venv` for sample projects, UI captures and timing JSON.
- Native codec/device behavior varies by Windows installation. Validation used generated H.264/AAC media, not a complete corpus of camera codecs. Physical sound-device listening, every HEIC flavor, HDR/color-managed workflows, and GPU encoding were not exhaustively tested.
- UI screenshots and functional assertions are separate from the 1,000-item model/import measurements. No sustained real-media editing latency benchmark is claimed.
- Offline runtime is implemented; clean installation requires dependencies and FFmpeg/FFprobe available locally or an initial download. No packaged executable installer is provided.
- No user media, catalogs, saved projects, recovery files, binaries, virtual environments or generated exports are included in the public repository.
