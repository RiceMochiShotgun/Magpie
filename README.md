# Magpie

Download videos and music, then edit, tag and convert them. Also handles photos and PDFs. Runs on Linux and Windows.

## Install

- **Windows:** download and open [Magpie-Windows.exe](https://github.com/RiceMochiShotgun/Magpie/releases/latest/download/Magpie-Windows.exe). Windows warns that it doesn't know the publisher, because the installer isn't signed. Click More info, then Run anyway.
- **Debian and Ubuntu:** download [Magpie-Debian.deb](https://github.com/RiceMochiShotgun/Magpie/releases/latest/download/Magpie-Debian.deb) and run `sudo apt install ./Magpie-Debian.deb` in the folder where you saved it.

To update, install the newer version the same way. Your settings and history stay. yt-dlp itself updates on its own and is used the next time the app starts.

## Use

**Download:** pick a format, then paste a link or drop one anywhere on the window. A playlist link adds every item. *Choose items* keeps only the ones you want, and following a playlist lets you fetch only what is new later. The Playlists menu shows the ones you follow and can clear what they remember. Drag rows to reorder them, or click a row's format to change it. Right-click a row to download only a part of it. Subtitles puts them inside videos and saves an `.lrc` file next to songs, which Virtual DJ shows as lyrics.

Pause keeps what was downloaded, and Download continues it, even after closing Magpie. Finished files stay in the list, where you can play them or right-click to open them in another tool. At the bottom you choose:

- the folder, and whether files are sorted into folders by artist or playlist
- how fast Magpie may download
- what happens to every new song: the same loudness, and finding its BPM, lyrics and cue points

A notification tells you when the queue is done while you use another window.

**History:** your finished files, with a search on names, artists and titles. It is saved as you go and comes back when you open the app. Play files, rename them or pack them into one ZIP. You can also save the list, load one or clear it, which never deletes files.

Drop a file on Download or History to see every tool that can open it.

**Editor:** drop in a video or a song. The spacebar plays and pauses, Ctrl+Z goes back one step and Ctrl+Shift+Z forward again. Zoom into the waveform with Ctrl and the mouse wheel, and move along it with the wheel alone.

- *Edit* trims it and changes its volume and speed. Videos can be cropped and rotated, and any picture can be saved as a photo. Songs change tempo without changing pitch, by percentage or to a BPM you type or scroll to. Default is the song's own BPM at 100%, and you can set it yourself.
- *Split* cuts it into several files. Chapters appear as ready-made cuts, and you can paste a tracklist.
- *Subtitles* or *Lyrics* lets you write lines and time them with the T key while it plays.

*Find cue points* marks the drops and other big changes in a song, on the beat. The slider next to it shows fewer or more, the most important ones first. Click one to play from there, or drag it to another beat. Trim handles and split points snap to them. They are saved as lines in the lyrics file, and in MP3s also as cue points for DJ apps. To use those in Virtual DJ, set `getCuesFromTags` to Always in its options.

**Information:** edits the title, year, cover and other details of songs and videos (MP4, MKV and WebM). For songs it also finds the BPM and timed lyrics. Nothing is written until you press Save. Double-click a file to edit it. If a BPM comes out at half or double the real one, fix it under Edit, or tap along while the song plays.

**Tools:**

- *Convert* changes the format of videos, music, pictures and subtitles, makes GIFs and shrinks photos. It can also shrink a video to a size you choose, and bring songs to the same loudness. The originals are never changed.
- *Join* puts songs or videos behind each other in one file, with a chapter for each, so Split can take them apart again.
- *PDF* combines PDFs and pictures. Drag pages into order, rotate or delete them, then save one PDF, separate PDFs or pictures.

Ctrl with plus or minus makes everything larger or smaller, and Ctrl+0 resets it.

## Run from the source

1. Install [Git](https://git-scm.com/downloads) and [uv](https://docs.astral.sh/uv/getting-started/installation/).
   On Debian, also run `sudo apt install libva2 libva-drm2 libva-x11-2 libxcb-cursor0`, which the player and window need. Most desktops already have them.
2. Run `git clone https://github.com/RiceMochiShotgun/Magpie.git`
3. Start `start.sh` on Linux or `start.bat` on Windows. The first start downloads everything else.

To update, run `git pull` in its folder and start it again.

## Develop

```sh
uv run magpie
uv run pytest
uv run ruff format
uv run ruff check
```

To publish installers, raise the version in `pyproject.toml` and publish a release on GitHub with a new tag such as `v1.0.0`. GitHub then builds the installers, tries them and adds them to it. `uv run packaging/build.py` builds the one for your own system.

Read the [development rules](docs/DEVELOPMENT_RULES.md) before changing code. The docs also list the [implemented](docs/implemented-features.md) and [future](docs/future-features.md) features.
