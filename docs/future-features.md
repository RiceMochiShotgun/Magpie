# Future features

What Magpie may get next. When a feature ships, it moves to [implemented-features.md](implemented-features.md).

**Status:** `agreed` is wanted, in the order of the sections below, `proposed` still needs a yes, `parked` is not planned for now.

**Platforms:** desktop app for Linux and Windows. The reference machines are Debian 13 on Wayland and a Windows laptop. A feature is done only when it works on both.

## Still to check

Everything agreed so far, apart from "Building now" and "Later", is built and described in [implemented-features.md](implemented-features.md). It still needs these checks:

- [ ] Download a video, a song and a playlist from YouTube and other real sites.
- [ ] Try every feature by hand on Windows; the automatic tests pass there.
- [ ] See the messages for private, region-locked, sign-in and bot-check errors on real links.
- [ ] Load a song with tags, cover and lyrics into Virtual DJ.
- [ ] Listen to a song and watch a video in the player and the editor.
- [ ] Find the BPM of a few real songs whose tempo is known, and see whether Virtual DJ keeps it.
- [ ] Convert HEIC photos from a real phone.

## Building now

man's list from 2026-12-22, 11:34 UTC. The first column keeps earlier numbers where an idea already had one.

### Editor

| # | Feature | Done when | Status |
|---|---|---|---|
| 63 | Volume | A slider from 0% to 125%, starting at 100% | agreed |
| 64 | Smoother speed slider | Moves freely from 0.25x to 3x and snaps only when close to a quarter step; replaces the fixed steps | agreed |
| 68 | Multiple cuts | Several cuts can be made in one video or song, and each piece is saved as its own file | agreed |
| 18 | Split a video into chapters | Uses the multiple cuts | agreed |
| 69 | Split an album into songs | Uses the multiple cuts, and saves songs | agreed |
| 45 | Save a frame | Saves the shown picture of a video | agreed |
| 74 | Reset speed | A small button next to BPM puts the speed back to 100% and changes nothing else | agreed |
| 75 | Whole default BPMs | The default BPM, which is the song's own BPM at 100% speed, is rounded down when Magpie finds it or reads it from a file; a measurement within 0.08 of a whole number counts as that number; finding moments still uses the exact tempo inside | agreed |
| 76 | Set the default BPM | The default can be typed by hand, with decimals; this changes what 100% means, not the speed, and is separate from the target BPM | agreed |

### Lyrics, subtitles and moments

| # | Feature | Done when | Status |
|---|---|---|---|
| 65 | Add subtitles and lyrics by hand | Timed lines can be written and corrected, for videos as subtitles and for songs as lyrics | agreed |
| 67 | Lyrics from a video's subtitles | A video that has subtitles can produce a `.lrc` | agreed |
| 66 | Find moments | Finds drops and other big changes in a song and adds a lyric line at each, named 1, 2, 3 by default; the names can be changed | agreed |
| 72 | Moments as cue points | Moments in MP3 files are also saved as Serato cue points, up to 8 per song, so Virtual DJ can import them as real cues | agreed |

### Downloads and history

| # | Feature | Done when | Status |
|---|---|---|---|
| 48 | Follow a playlist | Checking a followed playlist adds only items that weren't downloaded before; the memory of old downloads can be cleared | agreed |
| 22 | Speed limit | Downloads stay below a chosen speed | agreed |
| 57 | Pack finished downloads | Finished files can be saved together as one ZIP | agreed |
| 71 | Saved histories | Histories can be saved, loaded and cleared; the current one is saved all the time, so it is back after a crash or restart | agreed |

### The rest

| # | Feature | Done when | Status |
|---|---|---|---|
| 70 | Tools tab | Convert, PDF and Songs move under one Tools entry in the sidebar | agreed |
| 46 | Shrink and resize photos | Works on many photos at once and keeps the originals | agreed |
| 73 | MP4 to GIF | Already works in Convert, at up to 480 pixels wide and without a length limit; easier to find, and possible for a trimmed part | agreed |
| 23 | Simple install | An installer for Windows and a package for Debian, with no command line | agreed |

### Agreed details

Suggested by Claude, and agreed by man on 2026-12-22:

- **Volume:** above 100% needs a limiter, otherwise loud songs distort.
- **Cuts:** chapters that a video already has appear as ready-made cuts. An album's tracklist can be pasted to name the pieces, and each song gets artist, album and track number.
- **Moments:** they are added to existing lyrics, never replace them, and can be removed again together. Each one snaps to the beat.
- **Lyrics by hand:** tapping a key while the song plays sets the time of the next line.
- **Follow a playlist:** remember the site and video ID instead of a hash. IDs never change, while a hash of the file would need the file downloaded first. Failed downloads aren't remembered.
- **History:** a file that was moved or deleted stays listed but is marked as missing.
- **Clearing** a history or the playlist memory never deletes files.

### Technical findings

Checked on 2026-12-22.

- **Chapters are dropped today:** the downloader writes tags without chapters (`add_chapters=False`), so downloaded videos have none to split by. They need to be kept from now on.
- **Moments:** an experiment compared the sound before and after every beat, in seven pitch ranges. On four computer-made songs it found all 28 changes, each within about one beat, with no false ones. It hasn't been tried on real songs, which are harder. It relies on a correct BPM.
- **Cue points:** the [Serato format](https://github.com/Holzhaus/serato-tags/blob/main/docs/serato_markers2.md) is documented by a volunteer, not by Serato. In MP3 files it is a `GEOB` frame called `Serato Markers2`, holding a time, colour and name per cue. Cues that are already in a file must be kept.
- **Cue points in Virtual DJ:** they need the option [getCuesFromTags](https://virtualdj.com/manuals/virtualdj/appendix/optionslist.html). Staff described reading cues from tags as [working only for MP3](https://virtualdj.com/forums/193717/General_Discussion/getCuesFromTags.html), for other DJ programs' cues. Not tried yet with cues made by Magpie.
- **Installer and updates:** yt-dlp updates itself inside Magpie, so a packaged app has to include Python's whole standard library, not only the parts used today. Otherwise a newer yt-dlp may fail to load.
- **Windows warning:** without a paid signing certificate, Windows will probably warn friends that the publisher is unknown.
- **GitHub:** the repository is public, so friends can download installers from its releases page.

## Later

From man's first list.

| # | Feature | What it does | Status |
|---|---|---|---|
| 19 | Skip sponsors | Remove sponsored segments using SponsorBlock | agreed |
| 21 | Use browser sign-in | Reach videos the user's own account can watch; needs care because it reads browser cookies, and Chrome on Windows may not work | agreed |

## Not on the list

Claude's suggestions that man hasn't picked. Don't build these without a yes.

| # | Feature | Why | Status |
|---|---|---|---|
| 33 | Automatic captions | Lyrics for songs whose uploader gave none; often wrong for singing | proposed |
| 15 | Clipboard detection | Offer to use a copied link when the app window gets focus | proposed |

## Ideas for a general tool app

**On hold:** man said on 2026-12-22 to only collect these for now. Don't build them. The ones man picked are built or in "Building now".

Brainstormed on 2026-12-22 after man asked for the app to become a general tool for songs, videos and other files. All are `proposed`. Where each one fits is open: most could join Songs, Editor, Convert or PDF.

| # | Tool | What it does | Effort |
|---|---|---|---|
| 35 | Even out loudness | Bring songs to the same volume | small |
| 36 | Trim silence | Cut the quiet start and end of songs | small |
| 39 | Find duplicates | Spot the same song saved twice in a folder | medium |
| 40 | Vocal remover | Split a song into vocals and instrumental; needs a large download, and Virtual DJ already separates stems live | large |
| 41 | Shrink a video | Compress to a chosen size, for example to fit a chat app's limit | small |
| 42 | Join | Put several videos or songs together into one file | medium |
| 44 | Create subtitles | Write subtitles from speech on the computer itself; needs a large download | large |

## Ideas for more file types

**On hold**, like the list above. The converter already handles common videos, music, pictures (with HEIC and AVIF) and subtitles. The effort and the extra parts needed are estimates that haven't been tested.

| # | File types | What Magpie could do | Extra parts | Effort |
|---|---|---|---|---|
| 50 | More audio: APE, WavPack, DSD, AMR, DTS | Convert to the usual music formats | none, ffmpeg reads them | small |
| 51 | M3U playlists | Save a downloaded playlist in its original order; Virtual DJ can show M3U files as folders | none | small |
| 52 | CUE sheets | Split a one-file album or mix into tagged songs | none | medium |
| 53 | Karaoke: CDG with MP3 | Turn into an MP4 video | none, ffmpeg reads it | small |
| 54 | Animated WebP and APNG | Convert to and from GIF and MP4 | probably none | small |
| 55 | Camera RAW: CR2, NEF, ARW, DNG | Turn into JPG | medium library | medium |
| 56 | Text, Markdown and HTML | Save as PDF | probably none, Qt can do it | small |
| 58 | CSV, Excel and JSON | Convert tables between them | small library | medium |
| 59 | Ebooks: EPUB, MOBI | Convert between them or to PDF | Calibre, a large separate program | large |
| 60 | Word, Excel and PowerPoint to PDF | Save as PDF | LibreOffice, a large separate program | large |

## Parked

These work against "lightweight".

- A full video editor with a timeline.
- Accounts, cloud sync or a server.
- A screen exposing every yt-dlp option.

## Technical notes

Checked against the [yt-dlp README](https://github.com/yt-dlp/yt-dlp#readme) on 2026-12-22.

- **ffmpeg and ffprobe** are needed to merge separate video and audio streams and to convert files.
- **A JavaScript runtime** (Deno is recommended) plus yt-dlp-ejs is required for full YouTube support.
- **The nightly channel** is recommended for regular users, because stable releases go stale when sites change.
- **App size** will come mostly from these bundled tools. Downloading them on first launch keeps the installer small.
- **License:** the standalone yt-dlp binaries are GPLv3+ as combined works, which matters only if the app is ever distributed more widely than friends.

### Linux and Windows

- **Wayland:** the window must run natively on Wayland, not only through XWayland. Apps normally can't read the clipboard in the background, so clipboard detection (15) runs when the window gets focus.
- **Browser cookies (21):** Chrome on Windows encrypts cookies so that other apps can't easily read them. Plan on Firefox first.
- **File names:** Windows forbids characters such as `?` and `:` that are common in video titles. Use the same safe names on both systems.
- **Folders (6, 7):** ask the system for the Downloads folder and the default file manager; never hardcode either.
- **yt-dlp builds:** official standalone builds exist for Windows 10+ and for Linux with glibc 2.17+, so both reference machines are covered.

### Virtual DJ

- **Lyrics:** a `.lrc` file with [exactly the same name as the song](https://virtualdj.com/forums/229686/Wishes_and_new_features/More_control_and_options_for_.lrc_files_for_karaoke.html) is shown by Virtual DJ. yt-dlp can convert subtitles to `.lrc`. For music, save that file next to the song; for MP4, put the subtitles inside the video.
- **Formats:** MP3 is the safest choice. Virtual DJ plays Opus, but its staff said in 2024 that [Opus tags aren't supported](https://de.virtualdj.com/forums/257520/VirtualDJ_Technical_Support/Tags_within_opus_files_are_not_recognized.html).
- **Known limit:** users report that `.lrc` lyrics [only appear in the old karaoke view](https://virtualdj.com/forums/266734/VirtualDJ_Technical_Support/Issue_with_.LRC_Lyrics_in_new_karaoke_feature_(v2026_b8978).html), not the new one, as of October 2026.
- **Source quality:** prefer subtitles made by a person. Automatic ones are often wrong for singing, so they should be a choice.
- **BPM:** a user reports that Virtual DJ [replaces the tagged BPM with its own scan](https://virtualdj.com/forums/259010/VirtualDJ_Technical_Support/Replace_BPM_from_Scan_with_BPM_from_Tag___Python_Script_for_manipulating_xml_.html), and says a setting stops it from overwriting the tag.
