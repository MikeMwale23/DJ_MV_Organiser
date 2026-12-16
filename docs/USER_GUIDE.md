# DJ MV Organiser user guide

DJ MV Organiser sorts a big music collection into tidy folders, works out a heat level (green, amber or red) and the musical key of every song before you ever play it, suggests songs that mix well together, fixes messy tags and missing album art, keeps your DJ software's library pointing at the right files, and shows charts about what you own and what you actually play.

If you haven't installed it yet, start with the [install guide](INSTALL.md).

## The safety promises

These hold everywhere in the app:

- **It never deletes a music file.** Songs are only ever moved. Duplicates are reported, never removed.
- **Nothing moves until you've previewed it and said yes.** Every move shows you the exact old and new location first.
- **Every batch can be undone** from **History and Undo**, including the changes made to your DJ software.
- **Your DJ software's database is backed up before every change**, and the app refuses to touch it while that DJ program is open.
- **Tags and album art change only when you say so.** Every tag or cover change is previewed or confirmed first, and can be undone from **History and Undo**. Heat levels always stay inside the app.
- **Internet only for album art lookups you ask for.** Everything else runs on your PC. The first time you click a lookup button the app asks permission, and it only ever sends an artist and album name.

## Finding your way round

The sidebar is grouped into five sections:

- **Library:** Library, Track Info, Album Art, Tag Doctor, Genre Tagger.
- **Organise:** Organise, History and Undo.
- **Analyse:** Heat Scan, Harmonic Mixing, Analytics.
- **Play:** Set Builder, Smart Crates.
- **Setup:** DJ Apps, Settings.

---

## Quick start

1. **Library > Scan folders** reads the tags on every song (genre, artist, album, year, BPM if tagged). Nothing changes on disk.
2. **DJ Apps > Import play history** brings in play counts and last-played dates from your DJ software.
3. **Heat Scan > Scan songs not yet scanned** measures BPM, key, energy, danceability and heat for every song in the background.
4. **Tag Doctor** and **Genre Tagger** fix missing or messy tags, and **Album Art** fills in missing covers.
5. **Analytics** shows what's in the collection and what gets played.
6. **Organise** moves the collection into folders, one batch at a time, after a preview.

You don't have to do these in order, but organising works best once genres are right, and the heat-based layouts need the heat scan.

---

## Library

The Library page lists every song the app knows about.

- **Music folders:** the folders the app watches. Add or remove them here. Adding a folder doesn't move anything.
- **Scan folders** reads the tags of new and changed songs. Run it again whenever you add music. **Stop** pauses it; the next scan carries on.
- **Search and filters:** type any part of a title, artist, album or genre, or filter by genre, decade, heat level, BPM range (from / to) and played or never played. Click a column heading to sort.
- **Heat column:** a coloured dot (green, amber, red) once a song has been heat scanned.
- **Double-click** a song to open it in **Track Info**.
- **Right-click** one or more songs to open Track Info, find songs that mix with it, set album art, edit tags, check tags in Tag Doctor, set the genre, heat scan them now, start a set from them, or show them in File Explorer.

Supported formats: MP3, FLAC, WAV, M4A/AAC, OGG/Opus, AIFF (and WMA tags for reading).

---

## Heat Scan

Heat is a quick read of how hard a song will move a dance floor:

| Level | Meaning |
| --- | --- |
| **Green** | Low energy or hard to dance to: warm-up, chill, intros, ballads. |
| **Amber** | Steady, danceable, mid-energy. |
| **Red** | High energy and strongly danceable: peak-time. |

For each song the app listens to up to 90 seconds from the middle (where the main part usually is) and measures:

- **BPM** (with a sensible range you can set, 70 to 180 by default, so a 170 BPM drum and bass track isn't halved),
- **Key** in Camelot notation (8A, 5B and so on) for harmonic mixing,
- **Energy** (loudness, punch and brightness),
- **Danceability** (how steady and strong the beat is, and how close the tempo is to dance tempos).

The heat score (0 to 100) is the average of energy and danceability. The colour comes from limits you control:

- **Absolute** (default): amber from 40, red from 65. Change these under **Heat limits** and click **Apply limits**; results update straight away, no rescan needed.
- **Relative:** colour by rank inside your own collection, for example the top 25% are red and the bottom 40% are green. Useful if your whole library is high energy.

Buttons:

- **Scan songs not yet scanned** does new songs only. Run it after each library scan.
- **Rescan everything** analyses every song again (for example after changing the BPM range).
- **Stop** stops after the current songs; finished results are kept.

The scan uses several CPU cores (set under **Scan settings**; automatic uses all but one). Expect roughly 1 to 3 hours for 30,000 songs, depending on the PC and the drive the music is on. You can keep using the app while it runs.

Heat, BPM and key are estimates from the audio, like the ones in DJ software. They are right for most dance music and can be off on songs with no clear beat, live recordings or big tempo changes. If you'd rather keep the BPM your DJ software already wrote into the tags, tick **Trust the BPM already in a song's tags** in Settings.

---

## Track Info

Everything about one song on one page. Pick a song from the list on the left (type to search), or double-click it on the Library page.

- **Header:** album art, title, artist, album, year and heat level, with buttons to **Edit tags**, set **Album art**, **Find songs that mix with this** and **Show in File Explorer**.
- **Tempo:** the BPM the app uses and where it came from (the heat scan or the file's tag). If the scan got half or double the real tempo, click **Half** or **Double**, or **Type it** in. **Reset** goes back to the detected value. These corrections stay in the app and are used everywhere: filters, Harmonic Mixing, sets and crates.
- **Key:** the key in Camelot (like 8A) and musical form (like A minor), how sure the scan is, and the next most likely key. If you know better, choose the right key from **Correct the key**; **Reset** undoes it.
- **Sound and heat:** energy, danceability, loudness (LUFS) and peak level.
- **File:** format, bitrate, length, size and full location.
- **Tags in the file:** what's actually written in the song's tags.
- **Mixes well into:** the best harmonic matches from your library.
- **Play history:** play count, last played and recent plays imported from your DJ software.
- **Draw waveform:** reads the whole song and draws its shape (takes a few seconds).

---

## Harmonic Mixing

Mixing between compatible keys keeps a blend sounding clean. This page uses the Camelot wheel that DJ software uses.

- **The wheel:** each slice is a key, with the number of your songs in that key. Outer ring = major (B), inner ring = minor (A). Click a slice to see songs that mix from that key.
- **Which moves count as a good mix:** tick the moves you like:
  - **Same key** (8A to 8A).
  - **One step round the wheel** (8A to 7A or 9A).
  - **Relative major or minor** (8A to 8B).
  - **Diagonal mood shift** (8A to 9B), **Energy boost (+2)** and **Semitone lift (+7)** for bolder changes.
- **Tempo tolerance:** how far the BPM can be from the starting song, in percent. Tick **Half and double time** to include songs at half or double the tempo.
- **Choose a song** at the top (double-click it) to see every song that mixes with it, best first, with the reason for each. Filter by heat or genre, or type a different starting BPM.
- **Build a set:** double-click a match (or select it and click **Mix on from this song**) to add it to **My set** and make it the new starting song, so you can chain a whole set song by song. **Add to my set** adds the selected matches without moving on. **Remove** and **Clear** tidy the set. **Save as playlist (M3U)...** saves the set as a playlist any DJ program can load.
- **Key gaps** tells you which keys you have few songs in.

Keys come from the heat scan, or from the key tag in the file if the song hasn't been scanned.

---

## Album Art

Shows every album and whether its songs have cover art: **All songs**, **Some songs** or **No art**.

1. Pick an album. The preview shows its current cover, and the candidates list shows every cover found: art already in some of the songs, and any image in the album's folder (like cover.jpg).
2. To get a different cover:
   - **Find online** looks the album up on MusicBrainz and the Cover Art Archive (free, public music databases). The first time, the app asks if that's OK; only the artist and album name are sent.
   - **Choose image file...** uses any picture on your PC (JPG, PNG, WebP or BMP).
3. Click a candidate to preview it.
4. **Use this cover for the whole album**, or select songs in the list and click **Only the selected songs**. Tick **Skip songs that already have art** to fill only the gaps.
5. Confirm. The cover is shrunk to a sensible size (1000 pixels by default; change it in Settings) and written into the songs. The old art is kept so you can undo from **History and Undo**.

**Look up all missing covers...** searches online for every album in the list with no art, then shows the best match for each with a tick box. Untick any that look wrong, then confirm, and the ticked covers are written in one go. You can stop the lookup at any time. Lookups run at about one album per second, as the databases ask.

---

## Tag Doctor

Finds and fixes messy tags.

**Find problems tab:**

1. Tick what to look for, such as no artist, no genre, junk like "(Official Video)" or website names in titles, the artist repeated in the title, track numbers in titles, ALL CAPS, extra spaces, the same artist or genre spelled different ways, and songs whose artist and title can be filled from the file name.
2. Choose **Whole library** or **Songs sent from the Library page** (right-click songs in Library and choose **Check tags in Tag Doctor**).
3. Click **Check tags**. Each problem is listed with the song, the field, what it is now and what it will become.
4. Untick anything you don't want changed (**Tick all** and **Untick all** help), then **Fix the ticked problems...** and confirm. Problems marked "by hand" need you to type the right value; double-click one to open the song.

**Write BPM and key...** writes the detected BPM and key into the files so other DJ software can see them. Choose how keys are written (Am, 8A or 1m) in Settings. Tick **Replace BPM and key tags that are already there** to overwrite existing ones.

**Bulk edit tab:** select songs (or right-click songs in Library and choose **Edit tags...**), then **Edit tags on the selected songs...**. With one song you see every field filled in. With several, tick only the fields you want to change; everything else is left alone.

Every fix and edit is recorded and can be undone from **History and Undo**.

---

## Genre Tagger

The app uses the genre tags already on your files. The Genre Tagger lets you fix or set them in bulk.

1. Choose songs one of these ways:
   - **Folders** tab: pick a folder to see its songs.
   - **Albums** tab: pick an album.
   - **Current genres** tab: pick a genre (including "No genre") to see every song with it.
   - **Pick music files...**: choose individual files in a folder.
   - From the Library, right-click songs and choose **Set genre**.
2. Select the songs you want (Ctrl-click or Shift-click for several), or use **Select all shown**.
3. Type a genre or pick one from the list (common DJ genres are suggested, plus every genre already in your library).
4. Click **Set genre** and confirm.

The genre is written into the files' tags (ID3 for MP3, Vorbis comments for FLAC/OGG, and so on), so your DJ software sees it too after it re-reads the files. Each change is saved as a batch you can undo from **History and Undo**, which puts the old genres back exactly.

---

## Organise

Organise moves songs into a folder layout you choose.

### 1. Choose the layout

- **Destination folder:** where the organised folders are created, for example `D:\Music Organised`. It can be inside or outside your current music folders.
- **Layout:** pick a ready-made one:
  - Genre > Decade > Artist > Album
  - Genre > Artist > Album
  - Artist > Album
  - Decade > Genre > Artist
  - Genre > BPM range
  - Genre > Heat level > Artist
  - A-Z > Artist > Album
  - Decade > Artist > Album
- **Or build your own** from these levels: Genre, Decade, Year, Artist, Album, Artist initial (A-Z), Heat level, BPM range, Key (Camelot), Record label, File format. Use **Add level**, **Move up**, **Move down** and **Remove**. The example path underneath shows what a song's new location will look like.
- **File names:** keep the current name, or rename to "Artist - Title" or "Track number - Title".

### 2. Options

- Use only the first genre when a song has several ("House; Deep House" goes to House).
- File "Artist feat. Guest" under the main artist.
- Keep compilations together under "Various Artists".
- Copy album artwork (cover.jpg) into the new album folders.
- Remove folders left empty after the move (only empty folders, never anything with files in it).
- Update my DJ software's library so cue points, loops and history follow the songs (strongly recommended).

### 3. Work in batches

With 30,000 songs, organise in stages:

- **Source:** organise everything, or just one of your music folders.
- **Only this genre:** organise one genre at a time.
- **Batch size:** how many songs to move in this batch (for example 2,000).

### 4. Preview

Click **Preview**. Nothing moves. You see:

- how many songs will move, how many are already in place, and how many have a problem,
- a folder tree of the new layout,
- a table of every song's old and new location.

Missing tags become "Unknown Genre", "Unknown Artist" and so on, so check the preview for those and fix them in the Genre Tagger first if you like.

The app also takes care of:

- **Name clashes:** if two songs would end up with the same name, the second gets " (2)" and so on. An identical file already at the destination is reported, not overwritten.
- **Characters Windows doesn't allow** (`< > : " / \ | ? *`), trailing dots and spaces, and reserved names like CON or AUX.
- **Very long paths:** folder and file names are shortened so the full path stays under Windows' limit.

### 5. Move

Click **Move this batch...**, read the summary and confirm. Close your DJ software first; the app checks and won't start while it's running. The move:

1. records every planned move before starting, so an interruption (power cut, crash) can be recovered next time the app opens,
2. moves the files (a rename on the same drive, a copy-then-verify-then-remove across drives),
3. backs up and updates your DJ software's library and playlists so they point to the new locations.

When it's done, open your DJ software as usual. Your cue points, loops, grids, play counts and playlists follow the songs.

---

## DJ Apps

Tick the DJ software you use. You can tick more than one. The app finds each program's library in its usual place; if yours is elsewhere, use **Choose location...** (and **Use default** to go back).

| DJ software | Play history | Keeping paths right after a move |
| --- | --- | --- |
| **VirtualDJ** | Full: play counts, first and last played, dated plays from History files. | Full: database.xml on every drive, playlists (.vdjfolder, .m3u) and History files. |
| **Traktor Pro** | Full: play counts and last played from collection.nml. | Full: collection.nml locations and playlist entries. |
| **Serato DJ** | Partial: Serato keeps a "played" mark, not a count. | Full: the Serato database and crates on each drive. |
| **Engine DJ** | Partial: last played and played marks. | Full: song paths in the Engine Library database. |
| **DJUCED** | Partial, experimental. | Partial, experimental: DJUCED doesn't publish its database layout, so the app only updates it if it recognises the layout, and leaves it alone otherwise. |
| **rekordbox** | Partial: play counts from an exported collection XML (rekordbox: File > Export Collection in xml format). | Not supported: rekordbox's database is encrypted. After a move, use rekordbox's own **File > Library > Relocate > Auto Relocate** on the new folder. |

- **Import play history** reads history from every ticked app. Run it whenever you want the Analytics and the "never played" filters up to date.
- **Automatic updates:** "Update the ticked DJ apps automatically after each organise batch" and "Also update playlists and crates that point to moved songs" are both on by default.
- Before any change, the app copies the files it's about to change into a dated backup folder (**Settings > Open DJ backups**). Undo uses these.

---

## Analytics

Charts update when you open the page after something has changed.

- **Overview:** a few plain-English insights about your collection, then songs by genre, by decade, BPM spread, file formats and the heat mix.
- **Heat:** heat levels by genre and by decade, and tempo against energy (each dot is a song).
- **Plays:** how recently songs were last played (including never), how often songs get played, plays by month and by weekday (from dated history such as VirtualDJ's History files), and the most-played songs.
- **Keys and genres:** songs per Camelot key, and a profile of each genre (average BPM, heat mix, how much of it gets played).
- **Discover:**
  - **Forgotten gems:** red-hot songs you haven't played for a year or more. This list appears once play history has been imported. **Export forgotten gems as a spreadsheet (CSV)...** to work through them.
  - **Tempo gaps:** BPM ranges where you have few songs, so you know what to shop for.
  - **Possible duplicates:** same artist and title in more than one file. Nothing is deleted; it's a list for you to check.

---

## Set Builder

Uses BPM, key (Camelot) and heat to suggest what to play next or to chain a whole set.

1. Search for a song and pick it as the **starting song**.
2. **Suggest next songs** finds songs within your BPM tolerance and a compatible key, with the heat kept level, going up, or coming down.
3. **Build a whole set** chains songs to a length you choose, in a shape:
   - **Journey:** warm-up, peak, cool-down.
   - **Build:** keeps rising.
   - **Keep:** holds the energy steady.
4. Double-click any song in the result to make it the new starting song.
5. **Save as playlist (M3U)...** to load the set into VirtualDJ, Serato, Traktor or rekordbox, or **Save as spreadsheet (CSV)...**.

---

## Smart Crates

A smart crate is a saved filter that fills itself. Add 200 new songs and they land in the right crates automatically.

1. Click **New**, or start from a preset: Peak time bangers, Warm-up, Forgotten gems, Never played, New this month.
2. Set the rules: genres, BPM range, heat, key (with the mixing moves from Harmonic Mixing), decades, played or never played or not played for a number of days, added in the last number of days, words in the title or artist, file formats and minimum energy. Choose the order and a song limit.
3. The song list updates as you change rules. **Save crate** keeps it.
4. Tick the DJ software to export to:
   - **VirtualDJ:** a list in VirtualDJ's MyLists folder (or the exports folder if VirtualDJ isn't found).
   - **Serato:** a crate written into the `_Serato_\Subcrates` folder on the drive the songs are on. Songs on another drive go into a playlist file instead.
   - **rekordbox:** an XML file. In rekordbox, set it under **Preferences > Advanced > rekordbox xml**, then find the playlists in the rekordbox xml section.
   - **Traktor:** an NML file to import from the Traktor browser.
   - **Engine DJ, DJUCED** and anything else: an M3U8 playlist to import.
5. Tick **Order songs so each mixes into the next** to sort the crate by key and tempo. **Export this crate** exports the one on screen, and **Export all crates** refreshes every saved crate at once. **Open exports folder** shows the files.

Exporting only writes new playlist files and never moves songs. Close your DJ software before exporting to it so it picks up the new crates when it opens.

---

## History and Undo

- **Organise batches:** every move batch, with its date, layout and song count.
  - **Show details** lists every song's old and new location.
  - **Undo this batch...** moves the songs back and points your DJ software's library and playlists back at the old locations. A fresh backup of the DJ files is taken first, and only file paths are changed, so anything you've done in your DJ software since the move (new cue points, new plays) is kept. Close your DJ software before undoing.
  - **Update DJ software again** reapplies the path changes to your DJ software, for example if it was open during the move or you've just ticked another app.
- **Genre changes:** every Genre Tagger batch. **Undo this genre change...** puts the old genres back.
- **Tag and album art changes:** every Tag Doctor fix, tag edit, BPM and key write, and album art change. **Show details** lists every song with the old and new values. **Undo these tag changes...** puts back exactly what each song had, including its old cover.

---

## Settings

- General options, such as trusting the BPM already in a song's tags and the default organise batch size.
- **How keys are written into tags:** musical (Am, works in every DJ app), Camelot (8A) or Open Key (1m).
- **Largest album art size:** covers bigger than this are shrunk before they go into a song.
- **Allow album art lookup online:** whether Album Art may use MusicBrainz and the Cover Art Archive.
- **Folder for exported playlists:** where crates and sets are saved (Documents\DJ MV Organiser Exports if left empty).
- **Open data folder**, **Open DJ backups**, **Open logs**: quick ways to the app's own files in `%LOCALAPPDATA%\DJMVOrganiser`.
- **Forget songs that are no longer on disk:** clears songs you've deleted or moved outside the app from the library list. It doesn't touch any file.
- **Show the welcome steps again.**
- **Open the user guide** (this page).

---

## Questions

**Can I move music to another drive?** Yes. Pick a destination on the other drive. The app copies each file, checks the copy, then removes the original, and updates your DJ software's paths across drives.

**What if the power goes off in the middle of a move?** Every move is recorded before it starts. Next time the app opens it finishes or rolls back the interrupted batch and tells you, and you can then use **Update DJ software again** from History.

**Will VirtualDJ lose my cue points?** No, as long as **Update my DJ software's library** is ticked (it is by default) and VirtualDJ is closed during the move. The app rewrites only the file paths in VirtualDJ's database and keeps everything else byte for byte.

**I organised while my DJ software was open.** The app won't start a move while it detects a ticked DJ program running. If you moved files some other way, use **Update DJ software again** on the batch in History.

**Why are some songs "Unknown Genre"?** Their files have no genre tag. Use the Genre Tagger's "No genre" list to fix them in bulk before organising.

**Is the key always right?** Key detection is right for most songs but not all, especially ones with few chords or lots of key changes. Track Info shows how sure the scan is and the next most likely key. If you know better, correct it there and the app uses your choice everywhere.

**Will tag changes break VirtualDJ?** No. Tags are written into the song files where they are, so file paths don't change. VirtualDJ reads the new tags next time it scans the song.

**Where is my data?** `%LOCALAPPDATA%\DJMVOrganiser`: the library database, settings, DJ backups and logs. Your music stays where you put it.
