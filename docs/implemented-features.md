# Implemented features

How Magpie works today. Ideas live in [future-features.md](future-features.md). Numbers match the ones used there.

## Test status

| Where | Status |
|---|---|
| Linux, native Wayland, local test files | works |
| Real sites such as YouTube, including following playlists | **not tested yet** |
| Windows | automatic tests pass; **not used by hand yet** |
| Tags, covers, lyrics and cue points in Virtual DJ | **not tested yet** |
| Hearing sound from the player and the Editor | **not tested yet** |
| Finding lyrics on LRCLIB | works |
| BPM and cue points compared with real drops, HEIC photos from a real phone | **not tested yet** |

## Overview

One window with a sidebar (27) that switches between Download, History, Editor, Information and Tools (70). Tools holds Convert and PDF. In a narrow window the sidebar shrinks to icons.

The app is written in Python with a Qt (PySide6) window. It uses yt-dlp as a library and ffmpeg for conversions. It can be installed (see Tools and updates) or run from a clone of the [repository](https://github.com/RiceMochiShotgun/Magpie): `start.sh` on Linux, `start.bat` on Windows. Code paths below are inside `src/magpie/`.

| Files | Role |
|---|---|
| `main.py`, `app.py`, `updater.py` | start, window with sidebar and zoom, yt-dlp updates |
| `download_page.py`, `history_page.py`, `editor_page.py`, `information_page.py`, `tools_page.py`, `convert_page.py`, `pdf_page.py` | the screens |
| `player.py`, `trim_bar.py`, `video_view.py`, `edit_panel.py`, `mark_table.py` | playing, trimming, cropping, speed and list controls |
| `downloader.py`, `converter.py`, `editing.py`, `pdf.py`, `pictures.py` | the work behind Download, Convert, Editor, PDF and pictures |
| `tags.py`, `video_tags.py`, `lyrics.py`, `tempo.py` | tags and covers, video details, lyrics, BPM |
| `song_player.py`, `stretch.py` | playing songs in the Editor at any tempo without gaps |
| `marks.py`, `cue_points.py`, `serato.py` | timed lines and parts, finding cue points, saving them the way Serato does |
| `playlists.py`, `history_file.py` | remembered playlists, saved histories |
| `files.py`, `ffmpeg.py` | safe names and renaming, running ffmpeg |
| `jobs.py`, `task.py`, `work.py` | the queue shared by Download and Convert, other background work |
| `cards.py`, `widgets.py`, `style.py` | rows, small building blocks, colours and scaling |
| `packaging/` (outside `src`) | builds the installers |

## Download

**1. Paste a link.** Pasting on this screen adds the link at once. Typed links are added with Enter or the Add button. Several links can be pasted together.

**12. Whole playlist.** A playlist link adds every item in the chosen format. A YouTube video link that belongs to a playlist adds just the video and offers "Add whole playlist".

**48. Follow a playlist.** After a whole playlist is added, Magpie offers to follow it. Followed playlists are checked each time Magpie starts and from the Playlists menu, and only items that weren't downloaded before join the queue, in the format chosen when following. Magpie remembers the site and video ID of each finished download. That memory can be cleared from the same menu, after which the next check adds every item again. Files are never deleted.

**3. Preview.** Each row shows thumbnail, title, length and format.

**2, 20. Formats.** MP4 and MP3 are buttons; M4A and Opus are under Other. The choice applies to links added afterwards. Clicking the format of a waiting row changes only that row.

**4. Video quality.** Best, 1080p, 720p or 480p, hidden for music. If that quality doesn't exist, the closest lower one is used, or the next higher if there is none lower. At equal resolution, H.264 with AAC is preferred because it plays in the most apps.

**11. Queue.** One download at a time, from the top. Drag a row to reorder it, or use Alt with the arrow keys. Rows can be removed or tried again. Finished downloads move to History. Closing the app empties the queue.

**5. Progress and cancel.** The active row shows a bar, percent, speed and time left. Cancel stops the whole queue, returns the current item to waiting and deletes its partial files, so it starts over next time.

**22. Speed limit.** None, or up to 1, 2, 5, 10 or 20 MB/s.

**6. Save folder.** The button shows "Default Folder", which is the system Downloads folder, until the user picks one. The choice is remembered. If the chosen folder disappears, it returns to the default. Unfinished downloads sit in a hidden `.unfinished-` folder inside it.

**8. Readable errors.** Private, removed, region-locked, offline, sign-in needed, bot check and unsupported links get plain messages. Anything else shows yt-dlp's own text. A failed item doesn't stop the rest of the queue. Only removed, offline, unsupported and invalid links have been tested.

## What a saved file contains

**24. Name.** The title. A repeated title gets "(2)" instead of overwriting. Characters that Windows forbids are replaced on both systems.

**13. Cover.** The thumbnail, in all four formats. A broken picture doesn't fail the download.

**Chapters.** Kept when the site provides them, so the Editor can split by them. Files downloaded before this was added have none.

**25. Artist and title tags.** Written in all four formats. They come from the site's music details, otherwise from a title like "Artist - Title", otherwise the uploader counts as the artist.

**16. Subtitles.** Off or on with the Subtitles button. Videos keep them inside the MP4. Songs get a `.lrc` lyrics file with the same name, which Virtual DJ can show. One language is saved: the original if known, then English, then the first available. Only subtitles provided by the uploader are used, never automatic captions. If the site refuses them, the file is saved without.

## History

**14. History.** Downloaded files, newest first. The sidebar counts new ones. Removing a row doesn't delete the file. A file that was moved or deleted stays listed and is marked as missing.

**71. Saved histories.** The list saves itself after every change and comes back when Magpie opens, also after a crash. The History menu can save it to a file, load one, which adds its files to the list, or clear it. Clearing can be undone and never deletes files.

**57. Pack.** Puts the selected files, or all of them, into one ZIP.

**28. Player.** Plays music and video inside the app, with seek, volume and video subtitles. It doesn't show `.lrc` lyrics.

**29. Rename.** Select a file and press Rename to edit its name.

**30. Rename many.** Select several with Ctrl, Shift or "Select all". Text can be added to the start or end, or found and replaced, and the list previews the new names. Undo covers the last rename.

Renaming takes the lyrics file along, never overwrites and never changes the extension. A playing file is closed first.

**32. Update tags when renaming.** When a new name reads "Artist - Title", a switch appears that also updates those two tags. It starts on. Files whose name doesn't read that way keep their tags. Undo restores names and tags. Audio, cover, subtitles and other tags stay the same. This was Claude's pick, because Virtual DJ can read names from the tags.

**7. Show folder.** Each row can open its folder.

**Open in.** Sends the selected files to the Editor, Information or Convert.

## Information

**85, 86. Songs and videos.** Add files with the button, by dropping them, or from History. The fields follow the kind of file, and files of both kinds selected together show only the fields they share. The buttons act on the selected files, or on all of them if none is selected. Double-clicking a file, pressing Enter or the pencil on its right opens its fields on the same screen (92). Results wait as unsaved changes until Save, which changes the files themselves; Discard drops them.

| Kind | Files | Fields |
|---|---|---|
| Songs | MP3, M4A, Opus, OGG, FLAC | artist, title, album, year, genre, BPM, cover, and lyrics |
| Videos | MP4, MKV, WebM | creator, title, year, genre, description, and a cover for MP4 |

**61. Find BPM.** Listens to the first two and a half minutes, without the internet, and gives a tempo between 60 and 200. It was exact on 18 of 22 computer-made loops and gave half or double on the other 4. The result is rounded down to a whole number, except that a measurement within 0.08 of the next one counts as that one (75). Half, Double, tapping along and typing fix a wrong result.

**34. Find lyrics.** Looks up timed lyrics on [LRCLIB](https://lrclib.net) and saves a `.lrc` with the song's name. It sends only the artist and title, needs an artist, and accepts lyrics only if their length is within 3 seconds of the song's. Songs that already have lyrics are skipped.

**37. Tag editor.** Edits the fields above, for one file or the same field of many at once.

## Editor

**62. Video and song editor.** Opens one file at a time. Results are saved next to it as new files. Only two things are written to the original song: a default BPM typed by hand, and the cue points. The Editor has three parts: Edit, Split, and Subtitles or Lyrics. The spacebar plays and pauses (88), except while typing. Leaving the screen pauses the song or video, and it stays paused on return (93). The players in History and Information do the same.

### Edit

- **Trim (84, 91):** drag the two pastel blue handles, which snap to a cue point that is very close, or press "Start here" and "End here" while playing.
- **Speed and tempo (64):** videos from 0.25x to 3x, songs from 50% to 200% without changing the pitch. The slider moves freely and snaps near every 0.25 step. "Back to 100%" (74) resets the tempo of a song and nothing else.
- **Smooth tempo (77):** songs keep playing without a gap while the tempo changes.
- **BPM (78):** typing a BPM changes the tempo to reach it. Scrolling over the field glides there and settles on a whole number. After a decimal such as 135.5 is typed, scrolling keeps that decimal until a whole number is typed (90).
- **Default BPM (76):** the song's own BPM at 100%. Magpie fills it in and rounds down. "Default" lets the user type another, decimals included. That leaves the speed alone and is saved in the song's tags right away. An extra tag, `chosenbpm`, marks typed decimals so they survive reopening, also in M4A, which can only hold whole BPMs.
- **Volume (63):** 0% to 125%. Above 100% a limiter prevents distortion.
- **Crop and rotate, videos only:** free, 16:9, 9:16, 4:3 or 1:1, and quarter turns.
- **Save frame, videos only (45):** saves the shown picture as PNG, with the crop and rotation.
- **Save as:** videos can be saved as MP4, GIF (73), MP3 or M4A, so a trimmed part can become a GIF.

Edited songs keep their tags and cover, and the `.lrc` timing follows. The BPM tag becomes the default times the speed. Edited videos keep their subtitles only at normal speed.

### Split

**89. Cue points.** A song's cue points appear as dashed lines. Dragged cuts snap to one that is very close, and new cuts snap to one within half a second.

**68, 18, 69. Multiple cuts.** Parts are marked while playing, or with T, and can be moved. Chapters in the file appear as ready-made parts, and a pasted tracklist with times names them. Every part is saved as its own file in a new folder. Split songs get artist, title, album and track number, and no BPM tag, because songs on an album rarely share a tempo.

### Subtitles and lyrics

**65. By hand.** Lines can be typed, pasted or opened from a file, and corrected. Pressing T while playing gives the next untimed line its time. Videos are saved as a copy with these subtitles, and songs get a `.lrc`.

**67. Lyrics from a video.** A video's own subtitles are loaded automatically, and "Save as lyrics" turns them into a `.lrc`.

### Cue points

Songs only, shown both in Edit and in Lyrics.

**66, 79, 80. Find cue points.** Marks drops and other big changes, at least 16 beats apart. Magpie compares the sound in 8 pitch ranges before and after each beat, and prefers places where 16-beat phrases start. The beats come from the default BPM and follow small drift. Each cue point is a lyric line numbered 1, 2, 3, which can be renamed. Existing lyrics stay.

**87. Silent end.** When only silence follows until the end, for at least half a second, that cue point is named "Silence".

**81. Fewer or more.** A slider keeps the most important cue points, up to all of them. It starts with the clear ones. Cue points that were moved or renamed, and "Silence", always stay.

**82, 83. Drag and play.** Dragging a cue point snaps it to the beat. Clicking one, or very close to it, plays from exactly there.

**72. Saving.** "Save cue points" writes them into the `.lrc`, and in MP3 files also as Serato cue points, up to 8, the most important first. Cues that other programs put there are kept. Edited copies carry their cue points along. Virtual DJ needs its option `getCuesFromTags` set to "Always" to import them.

## Tools: Convert

**31. File converter.** Add files with the button or by dropping them on the screen, then pick a format. Results are saved next to the originals, which are never changed.

| From | To |
|---|---|
| Videos | MP4, MKV, MOV, WebM, GIF, or any music format |
| Music | MP3, M4A, Opus, OGG, FLAC, WAV |
| Pictures, including HEIC and AVIF | JPG, PNG, WebP, HEIC, AVIF, BMP, TIFF |
| Subtitles | SRT, VTT, LRC |

**49. Photos.** Phone photos come out upright and keep their details, such as the date, except as BMP.

**46. Shrink and resize.** Photos can be limited to 3840, 1920, 1280 or 800 pixels on the longest side, and saved at high quality, as a smaller file or as the smallest file. It works on many photos at once.

Documents such as Word aren't supported; PDFs have their own screen. When a video's streams already fit the new format, they are copied without losing quality.

## Tools: PDF

**47. PDF editor.** Add PDFs and pictures, and their pages appear together. Drag pages to reorder them, rotate them or delete them. Save all or only the selected pages as one PDF, one PDF per page, or PNG pictures. Pictures become A4 pages. Password-protected files are refused with a message.

## Look and size

Dark with pastel red highlights; the rules are in [DEVELOPMENT_RULES.md](DEVELOPMENT_RULES.md).

**26. Smooth scaling.** Follows the system's scaling, grows on taller monitors and adjusts when the window moves between monitors. Ctrl with plus or minus zooms, Ctrl+0 resets, and the zoom is remembered.

## What goes online

- Links added on Download: their site is contacted for the preview, then for the download.
- Followed playlists: their site is contacted at each launch.
- Find lyrics: artist and title go to LRCLIB.
- Each launch: PyPI is checked for a newer yt-dlp.
- Running from a clone, the start script downloads the parts Magpie needs when they are missing or changed. The installers contain them.

Everything else works offline.

## Tools and updates

**23. Installers.** A Windows `.exe`, which needs no administrator, and a Debian `.deb`, both built and attached to each release on the repository's releases page. Version 1.0.0 is published there. Python, ffmpeg and Deno are inside. The Windows one isn't signed, so Windows warns about an unknown publisher.

**9. Tools set up automatically.** ffmpeg and Deno, the JavaScript runtime, install with the app. ffprobe is not included; the tests so far didn't need it.

**10. yt-dlp updates.** At each launch the app looks for the newest yt-dlp nightly on PyPI, downloads it with the matching yt-dlp-ejs, and verifies checksums. The new version is used from the next launch. If it fails to load, it is deleted and the bundled version is used.
