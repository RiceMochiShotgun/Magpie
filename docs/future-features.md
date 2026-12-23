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
- [ ] Load a song with tags, cover and lyrics into Virtual DJ, and an MP3 with cue points, with `getCuesFromTags` set to "Always".
- [ ] Find cue points in a few real songs and compare them with the drops you hear.
- [ ] Change the BPM of a playing song, by typing and by scrolling, and listen for gaps or strange sounds.
- [ ] Install Magpie with the Windows and Debian installers.
- [ ] Listen to a song and watch a video in the player and the editor.
- [ ] Find the BPM of a few real songs whose tempo is known, and see whether Virtual DJ keeps it.
- [ ] Convert HEIC photos from a real phone.

## Building now

Man agreed to all of these on 2026-12-23. The places and details are Claude's suggestions, which man can still change.

### Keeping the app organized

1. **No new screens in the sidebar.** Each screen answers one question: Download gets files, History finds them, Editor changes one of them, Information describes them, and Tools makes new files out of many.
2. **A feature sits where its file is at that moment**, never in a separate list of features.
3. **At most one new visible button per screen.** The rest goes into a menu that is already there, or appears only when it applies.
4. **Set once, then out of the way.** Lasting choices sit in the bottom row of Download and show their current value.
5. **The same words and icons everywhere.** Next steps on a download, "Open in" in History and the drop choices use one shared list, so a new tool appears in all three.

### Download

| # | Feature | Where it goes | How it works |
|---|---|---|---|
| 95 | Remember everything | nothing to see | The queue, its order and the choices for format, quality and subtitles come back after closing or a crash. Waiting items don't start by themselves. |
| 96 | Next steps | the finished row | A finished download stays in the queue, below the waiting ones, with Play and Show folder on hover and "Open in" on right-click. "Clear finished", beside the notice above the queue, removes them. They are in History too, as now. |
| 97 | Automatic steps | "After download" in the bottom row | A menu with checkmarks: Find BPM, Find lyrics, Find cue points, Same loudness. All start off. Songs only. The row says which step is running. A step that finds nothing never fails the download. |
| 102 | Continue | "Cancel" becomes "Pause" | Pausing keeps what was downloaded, and Start continues it. A download that breaks off, for example because the connection drops, keeps its part too, and "Try again" continues it. Removing the row deletes the partial files. |
| 104 | Part of a video | the row's right-click menu, "Only a part" | Two times, start and end. The row then shows them. Cuts may be off by a moment, so the Editor stays the tool for exact ones. |
| 105 | Pick playlist items | "Choose items" beside the playlist notice | A list with checkmarks, all on, and one switch for all or none. Without it, everything is added as now. |
| 106 | Folders | the folder button becomes a menu | Change folder, then: One folder, By artist, By playlist. |

### History, Editor and Tools

| # | Feature | Where it goes | How it works |
|---|---|---|---|
| 101 | Search | the top of History, replacing the hint about Ctrl and Shift | Filters while typing, on file name, artist and title. A menu beside it shows all, songs, videos or missing files. |
| 99 | Undo step by step | Undo and Redo icons in the Editor, beside "Undo all" | Ctrl+Z and Ctrl+Shift+Z. One drag or one slide counts as one step. It covers trimming, speed, volume, crop, parts, lines and cue points, not saved files. |
| 103 | Zoom the waveform | on the waveform itself | Ctrl with the wheel zooms at the pointer, the wheel alone moves sideways. Small plus and minus buttons appear on hover. Dragged handles keep snapping at the same distance on screen. |
| 41 | Shrink a video | Convert, a size menu that appears for videos, like the one for photos | Original size, 10, 25, 50 or 100 MB, or typed. If the result would look bad, the resolution goes down too. A size that can't be reached is said before starting. |
| 35 | Same loudness | "After download", and a switch in Convert that appears for music | One volume change for the whole song, so quiet parts stay quiet. Peaks are kept below distortion. |
| 42 | Join | a third tab in Tools: Convert, Join, PDF | Works like PDF: add files, drag them into order, save as one. Songs with songs, videos with videos. Different sizes are fitted with black bars. |

### Everywhere

| # | Feature | How it works |
|---|---|---|
| 98 | Drop anything | A link dropped on any screen joins the queue. A file dropped on a screen that can use it opens there, as now. On Download and History, the window shows large targets: Editor, Information, Convert, Join, PDF, only those that fit the file. |
| 100 | Notification | One when the queue finishes, with how many worked and failed, only while Magpie isn't the active window. Clicking it opens Magpie. |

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

**94. Finding chapters automatically: decided against.** Man chose on 2026-12-22 to use only the chapters a video already has, which the Editor does today. In a test on made-up recordings, comparing the sound found 79% of song starts with silences between songs and 58% without. Videos of people talking would need a large language model.

## Ideas for a general tool app

**On hold:** man said on 2026-12-22 to only collect these for now. Don't build them. The ones man picked are built.

Brainstormed on 2026-12-22 after man asked for the app to become a general tool for songs, videos and other files. All are `proposed`. Where each one fits is open: most could join Songs, Editor, Convert or PDF.

| # | Tool | What it does | Effort |
|---|---|---|---|
| 36 | Trim silence | Cut the quiet start and end of songs | small |
| 39 | Find duplicates | Spot the same song saved twice in a folder | medium |
| 40 | Vocal remover | Split a song into vocals and instrumental; needs a large download, and Virtual DJ already separates stems live | large |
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
