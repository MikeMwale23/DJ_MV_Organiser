# DJ MV Organiser user guide

DJ MV Organiser sorts a big music collection into tidy folders, works out a heat level (green, amber or red) for every song before you ever play it, keeps your DJ software's library pointing at the right files, and shows charts about what you own and what you actually play.

If you haven't installed it yet, start with the [install guide](INSTALL.md).

## The safety promises

These hold everywhere in the app:

- **It never deletes a music file.** Songs are only ever moved. Duplicates are reported, never removed.
- **Nothing moves until you've previewed it and said yes.** Every move shows you the exact old and new location first.
- **Every batch can be undone** from **History and Undo**, including the changes made to your DJ software.
- **Your DJ software's database is backed up before every change**, and the app refuses to touch it while that DJ program is open.
- **Heat levels stay inside the app.** They are never written into your files.
- **No internet.** The app does everything on your PC.

---

## Quick start

1. **Library > Scan folders** reads the tags on every song (genre, artist, album, year, BPM if tagged). Nothing changes on disk.
2. **DJ Apps > Import play history** brings in play counts and last-played dates from your DJ software.
3. **Heat Scan > Scan songs not yet scanned** measures BPM, key, energy, danceability and heat for every song in the background.
4. **Genre Tagger** fixes songs with a missing or wrong genre.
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
- **Right-click** one or more songs to set their genre, heat scan them now, start a set from them, or show them in File Explorer.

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

The scan uses several CPU cores (set under **Scan settings**; automatic uses all but one). Expect around 30 minutes to 2 hours for 30,000 songs. You can keep using the app while it runs.

Heat, BPM and key are estimates from the audio, like the ones in DJ software. They are right for most dance music and can be off on songs with no clear beat, live recordings or big tempo changes. If you'd rather keep the BPM your DJ software already wrote into the tags, tick **Trust the BPM already in a song's tags** in Settings.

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

## History and Undo

- **Organise batches:** every move batch, with its date, layout and song count.
  - **Show details** lists every song's old and new location.
  - **Undo this batch...** moves the songs back and points your DJ software's library and playlists back at the old locations. A fresh backup of the DJ files is taken first, and only file paths are changed, so anything you've done in your DJ software since the move (new cue points, new plays) is kept. Close your DJ software before undoing.
  - **Update DJ software again** reapplies the path changes to your DJ software, for example if it was open during the move or you've just ticked another app.
- **Genre changes:** every Genre Tagger batch. **Undo this genre change...** puts the old genres back.

---

## Settings

- General options, such as trusting the BPM already in a song's tags.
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

**Where is my data?** `%LOCALAPPDATA%\DJMVOrganiser`: the library database, settings, DJ backups and logs. Your music stays where you put it.
