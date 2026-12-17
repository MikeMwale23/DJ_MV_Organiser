# Changelog

## 1.0.1

- Every window, message box and tick box now uses the dark theme, so the welcome window and dialogs are readable when Windows is in light mode.
- Added an illustrated, printable install and user guide: docs/guide/DJ-MV-Organiser-Guide.pdf.

## 1.0.0

First release.

- Library scan of MP3, FLAC, WAV, M4A/AAC, OGG/Opus, AIFF and WMA with tag reading.
- Background heat scan: BPM, Camelot key, energy, danceability and green, amber or red heat, with absolute or relative limits.
- Organiser with layout presets and custom levels, batch previews, Windows-safe names, long path handling, name clash handling, artwork copying, crash recovery and undo.
- Genre tagger for folders, albums, current genres and picked files, with undo.
- DJ software support: VirtualDJ and Traktor (history and paths), Serato and Engine DJ (partial history, paths), DJUCED (experimental), rekordbox (history from exported XML). Backups before every change.
- Analytics, forgotten gems, tempo gaps, duplicate finder and a set builder with M3U and CSV export.
- Track Info page: every detail of one song, BPM and key corrections, loudness, play history, best mixes, waveform.
- Harmonic Mixing page: improved key detection (tuning correction, bass and harmonic chroma), clickable Camelot wheel, compatible-song ranking by key and tempo, set chaining and M3U8 export.
- Album Art page: embedded and folder covers, MusicBrainz and Cover Art Archive lookup (only with permission), your own image, bulk lookup with review, confirmed batch writes.
- Tag Doctor: problem finder with bulk fixes, BPM and key writing (musical, Camelot or Open Key), and a bulk tag editor.
- Smart Crates: rule-based crates with presets, exported to VirtualDJ, Serato, rekordbox, Traktor and M3U8.
- Every tag and album art change is journaled and can be undone from History, and is recovered if the app stops mid-write.
- Windows installer built by GitHub Actions, with a self-test of the built app.
