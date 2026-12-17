# Installing DJ MV Organiser on Windows

This guide is for someone who has never installed software from GitHub before. It takes about five minutes.

**You need:** a Windows 10 or Windows 11 PC (64-bit) and an internet connection for the download. The app works offline, apart from album art lookups you choose to make.

---

## Step 1: Download the installer

1. Open this page in your web browser: **https://github.com/MikeMwale23/DJ_MV_Organiser/releases/latest**
2. Scroll down to the section called **Assets**.
3. Click the file whose name starts with **DJ-MV-Organiser-Setup** and ends with **.exe** (for example `DJ-MV-Organiser-Setup-1.0.1.exe`).
4. Your browser saves it to your **Downloads** folder.

> If your browser says the file "isn't commonly downloaded", click the three dots next to the warning (or the arrow) and choose **Keep**. This happens with any new program that hasn't been downloaded by many people yet.

## Step 2: Run the installer

1. Open your **Downloads** folder and double-click **DJ-MV-Organiser-Setup-...exe**.
2. Windows may show a blue box that says **"Windows protected your PC"**. This is Windows SmartScreen. It appears because the app isn't signed with a paid certificate, not because anything is wrong.
   - Click **More info**.
   - Click the **Run anyway** button that appears.
3. The installer may ask **"Install for me only"** or **"Install for all users"**. Choose **Install for me only** unless you know you want it for every account on the PC. ("For all users" asks for an administrator password.)
4. Click **Next** through the screens. Tick **Create a desktop shortcut** if you'd like an icon on the desktop.
5. Click **Install**, then **Finish**. Leave **Launch DJ MV Organiser** ticked to open it straight away.

## Step 3: First run

The first time the app opens, a short welcome appears:

1. **Add your music folders.** Click **Add music folder...** and pick the folder (or folders) where your music lives, for example `D:\Music`. You can add more later on the Library page.
2. **Tick the DJ software you use.** VirtualDJ is ticked by default. Tick every one you use; the app finds their libraries by itself.
3. Click **Save and scan my music**. The app reads the tags of every song. For 30,000 songs this takes a few minutes. Nothing is moved or changed during this step.

When it finishes, go to **Heat Scan** and click **Scan songs not yet scanned** to work out BPM, key and heat level (green, amber or red) for every song. This runs in the background and you can keep using the app. Expect roughly 1 to 3 hours for 30,000 songs, depending on the PC and the drive the music is on, and you can stop and carry on later at any time.

Then read the **[User guide](USER_GUIDE.md)** (also under **Settings > Open the user guide** inside the app) before you organise anything.

---

## Updating to a new version

Download the newest installer from the same Releases page and run it. It replaces the old version. Your library, heat scan results, settings and undo history are kept.

## Uninstalling

Open **Settings > Apps > Installed apps** in Windows, find **DJ MV Organiser**, click the three dots and choose **Uninstall**.

Uninstalling never touches your music. The app's own data (its library database, settings, DJ database backups and logs) stays in `%LOCALAPPDATA%\DJMVOrganiser` so that a reinstall picks up where you left off. Delete that folder by hand if you want it gone completely.

## If something goes wrong

| Problem | What to do |
| --- | --- |
| "Windows protected your PC" and no **Run anyway** button | Click **More info** first. If there's still no button, your PC's administrator has blocked unsigned apps; ask them. |
| The installer says another copy is running | Close DJ MV Organiser (check the system tray) and run the installer again. |
| The app opens and closes straight away | Open `%LOCALAPPDATA%\DJMVOrganiser\logs` (paste it into the File Explorer address bar) and send the newest log file to whoever set the app up for you. |
| Antivirus quarantines the app | Some antivirus tools are suspicious of new unsigned programs. Restore it from quarantine and mark it as allowed. |
