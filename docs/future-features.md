# Future features

What Magpie may get next. When a feature ships, it moves to [implemented-features.md](implemented-features.md).

**Status:** `agreed` is wanted, in the order of the sections below, `proposed` still needs a yes, `parked` is not planned for now.

**Platforms:** desktop app for Linux and Windows. The reference machines are Debian 13 on Wayland and a Windows laptop. A feature is done only when it works on both.

## Still to check

Everything agreed so far, apart from "Building now" and "Later", is built and described in [implemented-features.md](implemented-features.md). It still needs these checks:

- [ ] Download a video, a song and a playlist from YouTube and other real sites.
- [ ] Try every feature by hand on Windows; the automatic tests pass there.
- [ ] See the messages for private, region-locked, sign-in and bot-check errors on real links.
- [ ] Follow a real playlist and check it again after it changed.
- [ ] Load a song with tags, cover and lyrics into Virtual DJ, and an MP3 with moments, with `getCuesFromTags` set to "Always".
- [ ] Find moments in a few real songs and compare them with the drops you hear.
- [ ] Install Magpie with the Windows and Debian installers.
- [ ] Listen to a song and watch a video in the player and the editor.
- [ ] Find the BPM of a few real songs whose tempo is known, and see whether Virtual DJ keeps it.
- [ ] Convert HEIC photos from a real phone.

## Building now

man's tweaks from 2026-12-22, 12:19 UTC.

### Tempo in the Editor

| # | Feature | Done when | Status |
|---|---|---|---|
| 77 | Smooth tempo changes | Changing the BPM of a playing song never makes it go silent | agreed |
| 78 | Scroll to change the BPM | Scrolling over the BPM field changes it smoothly, with decimals on the way, and lands on a whole number when scrolling stops | agreed |
| 88 | Spacebar plays and pauses | Works for songs and videos in the Editor, except while typing in a text field | agreed |

### Cue points

| # | Feature | Done when | Status |
|---|---|---|---|
| 79 | New name for moments | They are called cue points everywhere; Claude's pick, because Virtual DJ uses that name and they are saved as such | agreed |
| 80 | More accurate cue points | Listening more closely to the pitch ranges that matter finds more real changes and fewer false ones | agreed |
| 81 | Fewer or more | A slider sets how many cue points are kept; the most important ones stay longest, and the maximum shows all | agreed |
| 87 | Name the silent end | When only silence follows until the end of the song, the cue point there is named "Silence" instead of a number | agreed |
| 82 | Drag a cue point | Holding the mouse button drags it, and it snaps to the beat | agreed |
| 83 | Play from a cue point | Clicking one, or very close to it, starts playing exactly there | agreed |
| 84 | Trim to a cue point | The trim handles snap to a cue point when they are very close | agreed |

### Information

| # | Feature | Done when | Status |
|---|---|---|---|
| 85 | Information screen | Songs moves out of Tools, gets its own place in the sidebar and is called Information | agreed |
| 86 | Information for videos | Videos can be edited there too; the fields follow the kind of file, so songs show BPM and lyrics and videos don't | agreed |

### Suggested details

Claude's suggestions, open to change:

- **Slider:** a cue point that was renamed, moved or added by hand always stays.
- **Click or drag:** a short click plays, and moving the mouse while holding drags.
- **Videos:** title, creator, year, genre, description and cover, for MP4 files. When songs and videos are selected together, only the fields they share are shown.

### Technical findings

Checked on 2026-12-22.

- **Smooth tempo:** the Editor changes the speed of Qt's player, which is the likely cause of the silence. An experiment that stretches the sound itself in blocks of 20 ms, with numpy, kept a test tone at an even volume and pitch while the speed changed all the time. It used under 1% of the time the sound lasts. It hasn't been tried with music or a real sound output.
- **Cue point accuracy:** 100 made-up songs with drum fills, vocals and rising noise were tested, 60 of them only for checking the result. Today's method finds 72% of the changes, and 65% of its cue points are right. Letting the clearest changes vote on where 16-beat phrases start, and preferring places on that pattern, gives 93% and 88%. All changes in these songs fall on such phrases, so real songs will gain less.
- **Bass:** counting the bass and kick range double helps today's method (79% and 73%), but adds nothing once phrases are used.
- **Live recordings:** a fixed tempo slowly drifts away from drums played by people, so cue points late in such songs can miss the beat.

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

**On hold:** man said on 2026-12-22 to only collect these for now. Don't build them. The ones man picked are built.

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
