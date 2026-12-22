# Magpie

Download videos and music, then edit, tag and convert them. Also handles photos and PDFs. Runs on Linux and Windows.

## Install

1. Install [Git](https://git-scm.com/downloads) and [uv](https://docs.astral.sh/uv/getting-started/installation/).
   On Debian, also run `sudo apt install libva2 libva-drm2 libva-x11-2 libxcb-cursor0`, which the player and window need. Most desktops already have them.
2. Run `git clone https://github.com/RiceMochiShotgun/Magpie.git`
3. Start `start.sh` on Linux or `start.bat` on Windows. The first start downloads everything else, including Python, ffmpeg and Deno.

To update the app, run `git pull` in its folder and start it again. yt-dlp itself updates on its own and is used the next time the app starts.

## Use

**Download:** pick a format, then paste a link. A playlist link adds every item. Drag rows to reorder them, or click a row's format to change it. Subtitles puts them inside videos and saves an `.lrc` file next to songs, which Virtual DJ shows as lyrics.

**History:** the files from this session. Play them, or select some and press Rename. With several selected you can add text to the start or end, or find and replace. Names that read "Artist - Title" can also fill in the tags.

**Songs:** drop in songs to find their BPM or timed lyrics, or to edit their tags and cover. Select some to change only those. Nothing is written until you press Save. If a BPM comes out at half or double the real one, fix it under Edit tags, or tap along while the song plays.

**Editor:** drop in a video or a song and drag the handles to trim it. Videos can also be cropped, rotated and played from 0.25x to 3x. Songs change tempo without changing pitch, by percentage or to a BPM you type. The result is saved as a new file.

**Convert:** drop in videos, music, pictures or subtitles and pick a format. HEIC and AVIF photos work too. The originals are never changed.

**PDF:** drop in PDFs and pictures, then drag pages into order, rotate or delete them. Save everything or just the selected pages as one PDF, as separate PDFs or as pictures.

Ctrl with plus or minus makes everything larger or smaller, and Ctrl+0 resets it.

## Develop

```sh
uv run magpie
uv run pytest
uv run ruff format
uv run ruff check
```

Read the [development rules](docs/DEVELOPMENT_RULES.md) before changing code. The docs also list the [implemented](docs/implemented-features.md) and [future](docs/future-features.md) features.
