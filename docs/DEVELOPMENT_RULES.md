# Development rules

How we build this app. If a rule gets in the way of a clearer program, change the rule here first.

## Principles

1. **Stay lightweight.** One window that opens fast. Prefer the standard library, then what yt-dlp already does, then a new dependency.
2. **Paste, pick, download.** The main path never gains a step. Options stay hidden until they apply.
3. **Build only what is asked for.** No options, layers or hooks for features that do not exist yet.

## Code

- **Concise:** the least code that stays easy to read. Never trade clarity for fewer lines.
- **Names carry the meaning:** full words, verbs for functions, nouns for data. If a line needs explaining, rename or extract before commenting.
- **Comments say why, never what.** Use one only for something the code cannot show, such as a yt-dlp quirk.
- **One job per function.** Return early instead of nesting.
- **No duplication:** extract on the second real repeat, not before.
- **Type hints** on every function signature. No docstrings that restate the name.
- **Delete dead code.** No commented-out blocks and no unused options.
- `ruff` formats and lints, with a line length of 100.

## Structure

- `downloader.py` is the only file that touches yt-dlp, and `ffmpeg.py` the only one that runs ffmpeg directly.
- Each tool has its own file that knows nothing about the window: `converter.py`, `editing.py`, `tempo.py`, `cue_points.py`, `serato.py`, `video_tags.py`, `lyrics.py`, `loudness.py`, `shrinking.py`, `joining.py`, `pictures.py` and `pdf.py`.
- `files.py` names, moves and renames files, and `tags.py` reads and writes tags and covers. `marks.py` reads and writes timed lines, such as lyrics, subtitles and tracklists. `after_download.py` finishes new songs with these tools. `history_file.py`, `queue_file.py` and `playlists.py` remember things between sessions. `work.py` holds the progress and errors that both kinds of work share.
- `app.py` is the window with its sidebar. Each screen has its own file: `download_page.py`, `history_page.py`, `editor_page.py`, `information_page.py` and `tools_page.py`, which holds `convert_page.py`, `join_page.py` and `pdf_page.py`. `download_panels.py` belongs to the download screen. `edit_panel.py`, `mark_table.py`, `trim_bar.py` and `video_view.py` belong to the editor.
- Screens share their parts: `cards.py` draws the lists, `jobs.py` runs them one at a time, `task.py` runs any other slow work, `player.py` plays files, `song_player.py` plays songs in the editor through `stretch.py` so their tempo can change without a gap, and `widgets.py` builds buttons and layouts.
- `destinations.py` lists which screens can open a file. "Open in" and the drop targets both use it, so a new tool is added there once.
- `undo.py` remembers the steps in the editor, and `notifications.py` shows the system's notifications.
- `style.py` holds every colour and size.
- The window is built with Qt (PySide6), which runs natively on Windows and Wayland.
- `updater.py` keeps yt-dlp current, and `main.py` puts the newest version in place before anything imports it.
- `packaging/` builds the installers with a whole Python inside. It drops the parts of Qt that Magpie doesn't use, so using a new part means adding it to the list in `build.py`.
- Slow work runs on a worker thread. Only the main thread touches widgets, and workers reach it through Qt signals.
- Paths use `pathlib`. Ask Qt for system folders and for opening files, so nothing assumes Linux or Windows.

## Errors

- Catch errors where we can tell the person something useful. Otherwise let them surface.
- Never report success without a saved file, and never hide a skipped item.
- A download that was paused or broke off keeps its partial files in a hidden folder for as long as its row is in the queue, so it can continue. Nothing else leaves partial files behind, and nothing overwrites an existing file.

## App style

- **Sleek and dark, always.** Near-black background, slightly lighter surfaces, no hard borders.
- **Pastel red is the only highlight.** It marks the main button, the current choice, progress and problems. Everything else is neutral grey, except the trim handles, which are pastel blue to stand out from cue points.
- **One job per screen.** The sidebar switches between them, and each has one main button.
- **No new screens for new features.** A feature goes where its file is at that moment, in a menu that is already there or a button that shows only when it applies.
- **Everything scales.** Write sizes through `px()` and build layouts with `row()` and `column()`, so they follow the monitor and the zoom.
- **Show little at once.** A row is a thumbnail, a title, one line of detail and its format. Row actions appear on hover, and thumbnails load only for visible rows.
- **Hide what does not apply.** Quality shows only for MP4, and renaming only once a file is selected.
- **Choose with buttons or dropdown menus.** Typing is only for names, tags, words, times and an exact BPM.
- **Smooth:** progress glides, dragging reorders rows live, and the window never freezes while something loads.
- **Words:** plain and short, in sentence case.
- **Keyboard works:** paste anywhere to add a link, Delete to remove, Alt with the arrows to move, Ctrl with plus and minus to zoom.

## Dependencies

- yt-dlp updates itself separately from the app. Sites change often and an old version is the usual cause of failures.
- Everything the app needs installs with it. Nobody has to install ffmpeg or a JavaScript runtime separately.

## Testing

- Test our behaviour in `downloader.py`, not yt-dlp's.
- Tests use a small local media server, so they never depend on a real site.
- A bug fix comes with a test that failed before it.

## Definition of done

1. It works in the running app on Linux and Windows, not only in tests.
2. Tests and `ruff` pass.
3. The brainstorm thread knows what the feature does and how it works, so it can update the feature docs.
