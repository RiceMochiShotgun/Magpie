# Magpie

Paste links or whole playlists into a queue and save them as MP4, MP3, M4A or Opus. Runs on Linux and Windows.

## Install

1. Install [Git](https://git-scm.com/downloads) and [uv](https://docs.astral.sh/uv/getting-started/installation/).
   On Debian, also run `sudo apt install libva2 libva-drm2 libva-x11-2 libxcb-cursor0`, which the player and window need. Most desktops already have them.
2. Run `git clone https://github.com/RiceMochiShotgun/Magpie.git`
3. Start `start.sh` on Linux or `start.bat` on Windows. The first start downloads everything else, including Python, ffmpeg and Deno.

To update the app, run `git pull` in its folder and start it again. yt-dlp itself updates on its own and is used the next time the app starts.

## Use

**Download:** pick a format, then paste a link. A playlist link adds every item. Drag rows to reorder them, or click a row's format to change it. Subtitles puts them inside videos and saves an `.lrc` file next to songs, which Virtual DJ shows as lyrics.

**History:** the files from this session. Play them, or select some and press Rename. With several selected you can add text to the start or end, or find and replace. Names that read "Artist - Title" can also fill in the tags.

**Convert:** drop in videos, music, pictures or subtitles and pick a format. The originals are never changed.

Ctrl with plus or minus makes everything larger or smaller, and Ctrl+0 resets it.

## Develop

```sh
uv run magpie
uv run pytest
uv run ruff format
uv run ruff check
```

Read the [development rules](docs/DEVELOPMENT_RULES.md) before changing code. The docs also list the [implemented](docs/implemented-features.md) and [future](docs/future-features.md) features.
