# Future features

What Magpie may get next. When a feature ships, it moves to [implemented-features.md](implemented-features.md).

**Status:** `agreed` is wanted, in the order of the sections below, `proposed` still needs a yes, `parked` is not planned for now.

**Platforms:** desktop app for Linux and Windows. The reference machines are Debian 13 on Wayland and a Windows laptop. A feature is done only when it works on both.

## Still to check

Everything agreed so far, apart from the "Later" list, is built and described in [implemented-features.md](implemented-features.md). It still needs these checks:

- [ ] Download a video, a song and a playlist from YouTube and other real sites.
- [ ] Try every feature by hand on Windows; the automatic tests pass there.
- [ ] See the messages for private, region-locked, sign-in and bot-check errors on real links.
- [ ] Load a song with tags, cover and lyrics into Virtual DJ.
- [ ] Listen to a song and watch a video in the player.

## Next tools

Picked by man on 2026-12-22, who then said to build them. Suggested order: music tools (34, 37, 61), editor (62), photos (49), PDF (47).

| # | Tool | What it does | Status |
|---|---|---|---|
| 47 | PDF editor | Merge, split, rotate, reorder and delete pages; turn pictures into a PDF and pages into pictures | agreed |
| 49 | Photo converter | HEIC and AVIF to JPG, PNG and the other major photo types, on the existing Convert screen | agreed |
| 34 | Find lyrics | Look up timed lyrics by artist and title and save the `.lrc` | agreed |
| 37 | Tag editor | Edit artist, title, album, year, genre, BPM and cover, for one song or many | agreed |
| 61 | BPM finder | Work out the BPM from the file itself, without the internet; the result can be corrected by hand and saved in the tags | agreed |
| 62 | Video and song editor | Trim (17), crop and rotate videos (43), and change speed (38) | agreed |

### Details man asked for

- **Video speed:** a slider from 0.25x to 3x that snaps to every 0.25 step.
- **Song speed:** works as tempo, so the pitch stays the same.
- **Editor:** minor edits only, no timeline.

### Suggested details

Claude's suggestions, open to change:

- **Two places:** the photo converter joins Convert. The rest share one Tools screen. Edits are saved as a new file, like conversions.
- **Tag editor and music tools belong together:** select songs, then find BPM, find lyrics or edit tags for all of them, with a check before saving.
- **BPM buttons:** half and double, plus tapping along, because automatic results are often exactly half or double the real tempo.
- **Tempo by BPM:** type a target such as 128 instead of a percentage. The saved BPM tag then changes along with it.

### Technical findings

Checked on 2026-12-22.

- **BPM:** a small detector using only numpy was tested on ten computer-made drum loops: six were exact and four came out at exactly double. The ready-made librosa was off by up to 2.5 BPM on some loops with its default settings, and adds a few hundred MB. Neither has been tried on real songs.
- **BPM in Virtual DJ:** a user reports that it [replaces the tagged BPM with its own scan](https://virtualdj.com/forums/259010/VirtualDJ_Technical_Support/Replace_BPM_from_Scan_with_BPM_from_Tag___Python_Script_for_manipulating_xml_.html), and says a setting stops it from overwriting the tag.
- **Lyrics:** [LRCLIB](https://pypi.org/p/lrcup) is the likely source; not tested yet.
- **Speed:** the bundled ffmpeg has the `atempo` and `rubberband` filters. One `atempo` step only goes down to 0.5x, so 0.25x needs two.
- **PDF:** pypdf (0.4 MB) for editing and pypdfium2 (about 4 MB) for page pictures. Both have permissive licenses.
- **HEIC:** pillow-heif, about 6 MB on Linux.

## Later

From man's first list. Trimming moved into the editor (62).

| # | Feature | What it does | Status |
|---|---|---|---|
| 18 | Split by chapters | Turn an album or mix into separate files | agreed |
| 19 | Skip sponsors | Remove sponsored segments using SponsorBlock | agreed |
| 21 | Use browser sign-in | Reach videos the user's own account can watch; needs care because it reads browser cookies, and Chrome on Windows may not work | agreed |

## Not on the list

Claude's suggestions that man hasn't picked. Don't build these without a yes.

| # | Feature | Why | Status |
|---|---|---|---|
| 33 | Automatic captions | Lyrics for songs whose uploader gave none; often wrong for singing | proposed |
| 23 | Simple install | One installer for Windows and one package for Debian, instead of a command line; low priority, since the app is only shared with friends at most | proposed |
| 15 | Clipboard detection | Offer to use a copied link when the app window gets focus | proposed |
| 22 | Speed limit | Keep the connection usable during large downloads | proposed |

## Ideas for a general tool app

**On hold:** man said on 2026-12-22 to only collect these for now. Don't build them. The ones man picked have moved to "Next tools".

Brainstormed on 2026-12-22 after man asked for the app to become a general tool for songs, videos and other files. All are `proposed`. They would share one new Tools screen, so the sidebar stays short, and each tool opens only when it is picked.

| # | Tool | What it does | Effort |
|---|---|---|---|
| 35 | Even out loudness | Bring songs to the same volume | small |
| 36 | Trim silence | Cut the quiet start and end of songs | small |
| 39 | Find duplicates | Spot the same song saved twice in a folder | medium |
| 40 | Vocal remover | Split a song into vocals and instrumental; needs a large download, and Virtual DJ already separates stems live | large |
| 41 | Shrink a video | Compress to a chosen size, for example to fit a chat app's limit | small |
| 42 | Join | Put several videos or songs together into one file | medium |
| 44 | Create subtitles | Write subtitles from speech on the computer itself; needs a large download | large |
| 45 | Save a frame | Save a still picture from a video | small |
| 46 | Shrink and resize pictures | For many pictures at once | small |
| 48 | Follow a playlist | Fetch only the new songs from a playlist saved earlier | medium |

## Ideas for more file types

**On hold**, like the list above. The converter already handles common videos, music, pictures and subtitles. The effort and the extra parts needed are estimates that haven't been tested.

| # | File types | What Magpie could do | Extra parts | Effort |
|---|---|---|---|---|
| 50 | More audio: APE, WavPack, DSD, AMR, DTS | Convert to the usual music formats | none, ffmpeg reads them | small |
| 51 | M3U playlists | Save a downloaded playlist in its original order; Virtual DJ can show M3U files as folders | none | small |
| 52 | CUE sheets | Split a one-file album or mix into tagged songs | none | medium |
| 53 | Karaoke: CDG with MP3 | Turn into an MP4 video | none, ffmpeg reads it | small |
| 54 | Animated WebP and APNG | Convert to and from GIF and MP4 | probably none | small |
| 55 | Camera RAW: CR2, NEF, ARW, DNG | Turn into JPG | medium library | medium |
| 56 | Text, Markdown and HTML | Save as PDF | probably none, Qt can do it | small |
| 57 | ZIP, 7z and TAR | Pack finished downloads or unpack files | none for ZIP and TAR | small |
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
