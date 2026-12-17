# DJ MV Organiser

A Windows app for DJs with big music collections. It sorts songs into tidy folders, gives every song a heat level (green, amber or red) and a musical key before you ever play it, suggests songs that mix well, fixes tags and album art, keeps your DJ software pointing at the right files after a move, and shows charts about what you own and what you actually play.

**Installing it:** see **[docs/INSTALL.md](docs/INSTALL.md)**. In short: download `DJ-MV-Organiser-Setup-x.y.z.exe` from the [latest release](https://github.com/MikeMwale23/DJ_MV_Organiser/releases/latest), run it, and choose **More info > Run anyway** if Windows SmartScreen appears.

**Using it:** see the **[user guide](docs/USER_GUIDE.md)**, also available inside the app under Settings.

**Printable guide with pictures:** **[DJ-MV-Organiser-Guide.pdf](docs/guide/DJ-MV-Organiser-Guide.pdf)** covers download, install and every page of the app step by step.

## What it does

- **Organise** 30,000+ songs into folders by genre, decade, year, artist, album, A-Z, heat level, BPM range, key, label or format, in any order you like. Every batch is previewed first, moved only after you confirm, and can be undone.
- **Heat scan** every song in the background: BPM, Camelot key, energy, danceability and a heat level. Heat stays inside the app and is never written to your files.
- **Genre tagger** to set genres in bulk by folder, album, current genre or hand-picked files, with undo.
- **DJ software support** for VirtualDJ, Traktor Pro, Serato DJ, Engine DJ, DJUCED (experimental) and rekordbox (play counts from an exported XML). Play history comes in for the analytics, and after a move the app rewrites the DJ library's file paths so cue points, loops and history follow the songs. Each DJ database is backed up first, and the app won't touch one while that program is open.
- **Analytics**: genres, decades, BPM, heat, keys, formats, last played, play frequency, plays by month and weekday, genre profiles, forgotten gems, tempo gaps and possible duplicates.
- **Set builder**: harmonic, BPM-matched suggestions and whole sets shaped as a journey, a build or a steady run, saved as M3U or CSV.
- **Track info**: everything about one song, with BPM and key corrections, loudness, play history, best mixes and a waveform.
- **Harmonic mixing**: a clickable Camelot wheel, compatible songs ranked by key and tempo, and a song-by-song set chain.
- **Album art**: finds embedded and folder covers, looks missing ones up on MusicBrainz and the Cover Art Archive, or uses your own image, and writes covers in batches after you confirm.
- **Tag doctor**: finds junk, missing fields, ALL CAPS, spelling variants and more, fixes them in bulk, writes detected BPM and key into tags, and has a bulk tag editor.
- **Smart crates**: saved rule-based crates exported to VirtualDJ, Serato, rekordbox, Traktor or M3U8.

## Safety

- Music files are never deleted, only moved.
- Nothing moves until you've seen the preview and confirmed.
- Every move, genre change, tag edit and album art change can be undone.
- DJ databases are backed up before any change.
- The only network use is album art lookups (MusicBrainz and the Cover Art Archive), and only after you allow it.

## For developers

Requirements: Python 3.11+ (the release build uses 3.12).

```
python -m pip install -r requirements.txt -r requirements-dev.txt
python run_app.py                 # run the app
python -m pytest tests -q         # run the tests (set QT_QPA_PLATFORM=offscreen on a headless machine)
python run_app.py --self-test out.json   # check audio decoding and analysis
```

Project layout:

| Path | What's there |
| --- | --- |
| `djmv/scanner.py`, `tags.py`, `db.py` | Library scan, tag reading and writing, SQLite library |
| `djmv/audio/` | Audio decoding (miniaudio, libsndfile, PyAV) and BPM, key, energy and heat analysis |
| `djmv/analyzer.py` | Background heat scan across CPU cores |
| `djmv/organiser/` | Folder naming, move planning, moving, undo and crash recovery |
| `djmv/djapps/` | One module per DJ program: history import and path updates |
| `djmv/genres.py`, `analytics.py`, `setbuilder.py` | Genre tagging, charts data, set building |
| `djmv/keydetect.py`, `loudness.py`, `harmonic.py` | Key detection, loudness (LUFS), Camelot matching |
| `djmv/tagedit.py`, `tagdoctor.py`, `artwork.py`, `crates.py` | Undoable tag writes, tag checks, album art, smart crates and exports |
| `djmv/ui/` | PySide6 interface |
| `packaging/` | PyInstaller recipe, Inno Setup script, icon and version helpers |
| `.github/workflows/build-windows.yml` | Builds, self-tests and packages the Windows installer |

### Releasing

Every push and pull request builds the installer on GitHub Actions (download it from the run's **Artifacts**). To publish a release, update `__version__` in `djmv/__init__.py` and `CHANGELOG.md`, then push a tag:

```
git tag v1.0.1
git push origin v1.0.1
```

The workflow attaches `DJ-MV-Organiser-Setup-1.0.1.exe` to a new GitHub release.

The data folder can be moved for testing with the `DJMV_DATA_DIR` environment variable.
