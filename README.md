# Rapid Media Classifier

## Start a separate catalog

Use **New catalog** (or **Ctrl+N**) and choose a new SQLite filename to start with an empty library and cleared filters. Pending tags are committed to the old catalog first; that catalog and its originals stay intact. **Add folder** and **Add files** append only to the currently open catalog. Use Open catalog to return to an earlier one.

A standalone offline Windows catalog for reviewing photos/videos, assigning multiple hierarchical tags, filtering collections, and browsing their connections. **Sources keep their original names and locations.** There is no automatic rename or move-to-tag-folder feature.

## Review and tag

Import a folder or selected files. Type comma-separated tags, use autocomplete or tick existing tags. An optional Parent applies when creating a new tag; names never imply relationships. Create Friends, then choose it as parent when adding Aditi or Sidd. The hierarchy editor changes a tag's name or parent and prevents cycles.

Enter in the tag field commits pending text, marks reviewed and advances. Left/Right navigate outside typing controls; Space plays/pauses videos. Assignments save transactionally when edited and on navigation. Tags created inline become available immediately. Video seeking uses native Qt playback; unsupported or missing sources report preview errors while retaining catalog entries.

The default SQLite catalog is `.state/catalog.sqlite`. Open/New catalog lets you choose another location; `launch.bat path\catalog.sqlite` opens one directly. Stable media/tag IDs, explicit parent IDs and many-to-many assignments preserve organization. SQLite transactions and WAL protect committed edits. Back up catalogs while the app is closed, or use a SQLite-aware backup process that includes active WAL state.

## Filter and graph

Select one or more tags in the filter list and choose **Any** or **All**. A parent matches its descendants: Friends includes Aditi and Sidd, while Aditi is narrower. Combine filename search, photo/video, reviewed/unreviewed and untagged filters. Clear filters restores all media.

**Tag graph** shows parent–child and media–tag edges. Wheel zooms, dragging the background pans. Click a tag to filter the review selection and show its neighborhood; click a media node to open its review. Search graph tags/filenames and use All media for the complete catalog. Layout runs in a background worker, caches positions in SQLite, and uses spatial buckets instead of all-pairs repulsion. Thumbnails load only for visible nodes at a useful zoom; the graph image cache is capped at 128. Review previews have a separate 192 MiB cache. Very zoomed-out graphs show node placeholders until zoomed in.

## Export current selection

This means **all files matching the current review filters**, not only the active preview. Choose a destination and review the exact source list before clicking **Copy these files**. Originals are copied byte-for-byte; existing destination names receive numbered suffixes without overwriting. JSON and CSV manifests record exported names, original paths, tags and per-file errors. Missing/unreadable sources are reported and other files continue. Cancellation keeps completed copies and writes a manifest for attempted files; a partial current file is removed. Catalog organization and originals are unchanged.

## Windows setup

1. Install 64-bit Python 3.11 or newer, with Python or the `py` launcher on PATH.
2. Run `setup.bat`. It creates this app's own `.venv` and installs `requirements.txt`.
3. Provide **both FFmpeg and FFprobe** on PATH or in `tools/`. `FFMPEG` and `FFPROBE` environment variables override detection. `imageio-ffmpeg` provides an FFmpeg fallback, but not FFprobe. See [tools/README.md](tools/README.md) for installation and third-party notices.
4. Run `launch.bat`. An optional project/catalog path can be passed to the launcher.

The application runs offline after installation. Initial package installation needs internet or predownloaded Windows-compatible wheels: `.venv\Scripts\python.exe -m pip install --no-index --find-links WHEEL_FOLDER -r requirements.txt`. No sibling app or parent virtual environment is required. Each repository has its own internal helpers; ordinary media files and documented project imports connect the tools.

## Tests and generated examples

Run `test.bat` or `.venv\Scripts\python.exe -m pytest -q`. Generate synthetic media using `.venv\Scripts\python.exe scripts/generate_samples.py`. Run `.venv\Scripts\python.exe scripts/validate_local.py` for desktop captures and measured 1,000-item workloads. Generated files go in ignored `sample-media/` and `sample-output/` directories. See [VALIDATION.md](VALIDATION.md) for actual results and limits.

Native multimedia UI tests run in fresh processes to avoid a Windows Qt backend lifetime crash between tests. Assertions are executed, not skipped. Dependencies, FFmpeg binaries, user media, saved projects/catalogs, recovery files and exports are deliberately not tracked.

## License

Application code is [MIT licensed](LICENSE). Third-party packages and external executables retain their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
