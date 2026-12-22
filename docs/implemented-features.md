# Implemented features

How Magpie works today. Ideas live in [future-features.md](future-features.md). Numbers match the ones used there.

## Test status

| Where | Status |
|---|---|
| Linux, native Wayland, local test files | works |
| Real sites such as YouTube, including playlists | **not tested yet** |
| Windows | automatic tests pass; **not used by hand yet** |
| Tags, covers and lyrics in Virtual DJ | **not tested yet** |
| Hearing sound from the player | **not tested yet** |

## Overview

One window with a sidebar (27) that switches between Download, History and Convert, also with Ctrl+1 to 3. In a narrow window the sidebar shrinks to icons.

The app is written in Python with a Qt (PySide6) window. It uses yt-dlp as a library and ffmpeg for conversions. It runs from a clone of the [repository](https://github.com/RiceMochiShotgun/Magpie): `start.sh` on Linux, `start.bat` on Windows. Code paths below are inside `src/magpie/`.

| Files | Role |
|---|---|
| `main.py`, `app.py`, `updater.py` | start, window with sidebar and zoom, yt-dlp updates |
| `download_page.py`, `history_page.py`, `convert_page.py`, `player.py` | the screens |
| `downloader.py`, `converter.py`, `files.py`, `tags.py` | downloading, converting, safe names and renaming, tags |
| `jobs.py`, `work.py` | the queue shared by Download and Convert |
| `cards.py`, `widgets.py`, `style.py` | rows, small building blocks, colours and scaling |

## Download

**1. Paste a link.** Pasting on this screen adds the link at once. Typed links are added with Enter or the Add button. Several links can be pasted together.

**12. Whole playlist.** A playlist link adds every item in the chosen format. A YouTube video link that belongs to a playlist adds just the video and offers "Add whole playlist".

**3. Preview.** Each row shows thumbnail, title, length and format.

**2, 20. Formats.** MP4 and MP3 are buttons; M4A and Opus are under Other. The choice applies to links added afterwards. Clicking the format of a waiting row changes only that row.

**4. Video quality.** Best, 1080p, 720p or 480p, hidden for music. If that quality doesn't exist, the closest lower one is used, or the next higher if there is none lower. At equal resolution, H.264 with AAC is preferred because it plays in the most apps.

**11. Queue.** One download at a time, from the top. Drag a row to reorder it, or use Alt with the arrow keys. Rows can be removed or tried again. Finished downloads move to History. Closing the app empties the queue.

**5. Progress and cancel.** The active row shows a bar, percent, speed and time left. Cancel stops the whole queue, returns the current item to waiting and deletes its partial files, so it starts over next time.

**6. Save folder.** The button shows "Default Folder", which is the system Downloads folder, until the user picks one. The choice is remembered. If the chosen folder disappears, it returns to the default. Unfinished downloads sit in a hidden `.unfinished-` folder inside it.

**8. Readable errors.** Private, removed, region-locked, offline, sign-in needed, bot check and unsupported links get plain messages. Anything else shows yt-dlp's own text. A failed item doesn't stop the rest of the queue. Only removed, offline, unsupported and invalid links have been tested.

## What a saved file contains

**24. Name.** The title. A repeated title gets "(2)" instead of overwriting. Characters that Windows forbids are replaced on both systems.

**13. Cover.** The thumbnail, in all four formats. A broken picture doesn't fail the download.

**25. Artist and title tags.** Written in all four formats. They come from the site's music details, otherwise from a title like "Artist - Title", otherwise the uploader counts as the artist.

**16. Subtitles.** Off or on with the Subtitles button. Videos keep them inside the MP4. Songs get a `.lrc` lyrics file with the same name, which Virtual DJ can show. One language is saved: the original if known, then English, then the first available. Only subtitles provided by the uploader are used, never automatic captions. If the site refuses them, the file is saved without.

## History

**14. History.** Everything downloaded since the app was opened, newest first. The sidebar counts new files. Removing a row doesn't delete the file.

**28. Player.** Plays music and video inside the app, with seek, volume and video subtitles. It doesn't show `.lrc` lyrics.

**29. Rename.** Select a file and press Rename to edit its name.

**30. Rename many.** Select several with Ctrl, Shift or "Select all". Text can be added to the start or end, or found and replaced, and the list previews the new names. Undo covers the last rename.

Renaming takes the lyrics file along, never overwrites and never changes the extension. A playing file is closed first.

**32. Update tags when renaming.** When a new name reads "Artist - Title", a switch appears that also updates those two tags. It starts on. Files whose name doesn't read that way keep their tags. Undo restores names and tags. Audio, cover, subtitles and other tags stay the same. This was Claude's pick, because Virtual DJ can read names from the tags.

**7. Show folder.** Each row can open its folder.

## Convert

**31. File converter.** Add files with the button or by dropping them on the screen, then pick a format. Results are saved next to the originals, which are never changed.

| From | To |
|---|---|
| Videos | MP4, MKV, MOV, WebM, GIF, or any music format |
| Music | MP3, M4A, Opus, OGG, FLAC, WAV |
| Pictures | JPG, PNG, WebP, BMP, TIFF |
| Subtitles | SRT, VTT, LRC |

Documents such as Word and PDF aren't supported. When a video's streams already fit the new format, they are copied without losing quality.

## Look and size

Dark with pastel red highlights; the rules are in [DEVELOPMENT_RULES.md](DEVELOPMENT_RULES.md).

**26. Smooth scaling.** Follows the system's scaling, grows on taller monitors and adjusts when the window moves between monitors. Ctrl with plus or minus zooms, Ctrl+0 resets, and the zoom is remembered.

## Tools and updates

**9. Tools set up automatically.** ffmpeg and Deno, the JavaScript runtime, install with the app. ffprobe is not included; the tests so far didn't need it.

**10. yt-dlp updates.** At each launch the app looks for the newest yt-dlp nightly on PyPI, downloads it with the matching yt-dlp-ejs, and verifies checksums. The new version is used from the next launch. If it fails to load, it is deleted and the bundled version is used.
