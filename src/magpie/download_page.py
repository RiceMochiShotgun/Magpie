from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event, Lock, Semaphore

from PySide6.QtCore import QPoint, QSettings, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedLayout,
    QWidgetAction,
)

from magpie.after_download import Step, finish_song
from magpie.cards import Action, Card, fit_thumbnail
from magpie.destinations import fill_open_menu
from magpie.download_panels import ItemPicker, PartPanel
from magpie.downloader import (
    Choices,
    Format,
    Media,
    Quality,
    Saving,
    Sorting,
    download,
    fetch_thumbnail,
    find_media,
    is_video_in_playlist,
    is_web_link,
)
from magpie.files import SavedFile, delete_unfinished, lasting_unfinished_folder
from magpie.jobs import Job, JobPage, State
from magpie.player import Player
from magpie.playlists import Playlist, PlaylistMemory
from magpie.queue_file import QueuedDownload, read_queue, write_queue
from magpie.style import icon
from magpie.widgets import column, menu_button, open_path, push_button, row, run_in_background
from magpie.work import Cancelled, Failed, clock

OTHER_MUSIC_FORMATS = (Format.M4A, Format.OPUS)
LOOK_UPS_AT_ONCE = 4
MEGABYTE = 1_000_000
REMEMBER_AFTER_MILLISECONDS = 300
LONGEST_FOLDER_NAME = 18
SPEED_LIMITS = {
    "No speed limit": 0,
    **{f"Up to {speed} MB/s": speed * MEGABYTE for speed in (1, 2, 5, 10, 20)},
}


class DownloadJob(Job):
    def __init__(self, media: Media, choices: Choices, whole_playlist: bool = False) -> None:
        self.media = media
        self.choices = choices
        self.whole_playlist = whole_playlist
        self.is_found = False
        self.is_from_check = False
        # Looking up more details can change the rest of the media.
        self.key = media.key
        self.thumbnail: QPixmap | None = None
        self.details_requested = False
        self.unfinished: Path | None = None
        # A paused download may need a moment to stop before it can continue.
        self.lock = Lock()
        self.file: SavedFile | None = None
        self.detail = self.waiting_detail()

    @classmethod
    def from_queue(cls, saved: QueuedDownload) -> "DownloadJob":
        job = cls(saved.media, saved.choices, saved.whole_playlist)
        job.is_found, job.is_from_check = saved.is_found, saved.is_from_check
        job.unfinished = saved.unfinished
        job.detail = job.waiting_detail()
        return job

    def for_queue(self) -> QueuedDownload:
        return QueuedDownload(
            self.media,
            self.choices,
            self.is_found,
            self.whole_playlist,
            self.is_from_check,
            self.unfinished,
        )

    @property
    def length(self) -> str:
        part = self.choices.part
        return f"{clock(part[0])} to {clock(part[1])}" if part else clock(self.media.seconds)

    def waiting_detail(self) -> str:
        return described("Paused" if self.unfinished else "", self.length)

    def card(self) -> Card:
        chosen = self.choices
        shows_quality = chosen.format is Format.MP4 and chosen.quality is not Quality.BEST
        has_failed, is_done = self.state is State.FAILED, self.state is State.DONE
        is_missing = is_done and not self.file.path.exists()
        actions = {
            State.FAILED: (Action.RETRY, Action.REMOVE),
            State.DONE: (Action.PLAY, Action.SHOW_FOLDER, Action.REMOVE),
        }
        return Card(
            title=self.file.name if is_done else self.media.title or self.media.url,
            detail="Missing: this file was moved or deleted" if is_missing else self.detail,
            badge=f"{chosen.format} {chosen.quality}" if shows_quality else chosen.format,
            badge_is_choice=self.state is State.WAITING,
            actions=(Action.REMOVE,) if is_missing else actions.get(self.state, (Action.REMOVE,)),
            has_failed=has_failed or is_missing,
            fraction=self.fraction if self.state is State.RUNNING else None,
            thumbnail=self.thumbnail,
        )


def described(*parts: str) -> str:
    return "  ·  ".join(filter(None, parts))


class DownloadPage(JobPage):
    media_found = Signal(object, object)
    details_loaded = Signal(object, object, object)
    saved = Signal(object, object)
    open_requested = Signal(str, list)
    verb = "Download"
    stop_word = "Pause"

    playlist_checked = Signal(object, object)

    def __init__(self, settings: QSettings, memory: PlaylistMemory, saved_queue: Path) -> None:
        super().__init__()
        self.saved_queue = saved_queue
        self.memory = memory
        self.checks_running = 0
        self.new_from_playlists = 0
        self.settings = settings
        self.look_up_slots = Semaphore(LOOK_UPS_AT_ONCE)
        self.playlist_video: DownloadJob | None = None
        self.update_waiting = False
        self.typed = ""

        self.create_widgets()
        self.connect_signals()
        self.choose_format(self.remembered("format", Format.MP4))
        self.choose_quality(self.remembered("quality", Quality.BEST))
        self.subtitles.setChecked(settings.value("subtitles", False, bool))
        self.reopen_queue()

    def create_widgets(self) -> None:
        self.link = QLineEdit(objectName="link", placeholderText="Paste a link")
        self.add = push_button("Add")
        self.mp4 = QPushButton(Format.MP4, checkable=True)
        self.mp3 = QPushButton(Format.MP3, checkable=True)
        self.other = menu_button("Other", OTHER_MUSIC_FORMATS, self.choose_format)
        self.other.setCheckable(True)
        self.format_buttons = QButtonGroup(self)
        for button in (self.mp4, self.mp3, self.other):
            self.format_buttons.addButton(button)
        self.quality = menu_button("", Quality, self.choose_quality)
        self.subtitles = QPushButton("Subtitles", checkable=True)
        self.subtitles.setToolTip(
            "Adds subtitles when there are any.\n"
            "Videos keep them inside the file. Songs get an .lrc lyrics file for Virtual DJ."
        )
        self.notice = QLabel()
        self.notice_buttons = [push_button("", "highlighted") for _ in range(2)]
        self.notice_tasks: list[Callable[[], None]] = []
        self.clear = push_button("Clear finished", "quiet")
        self.folder_button = menu_button("")
        self.folder_button.setProperty("look", "quiet")
        self.folder_button.setIcon(icon("folder"))
        self.folder_button.menu().aboutToShow.connect(self.fill_folder_menu)
        self.after_download = menu_button("")
        self.after_download.setProperty("look", "quiet")
        self.after_download.setToolTip("What Magpie does with every new song")
        self.fill_step_menu()
        self.speed_limit = menu_button("", SPEED_LIMITS, self.choose_speed_limit)
        self.speed_limit.setProperty("look", "quiet")
        self.speed_limit.setToolTip("Limits how fast Magpie downloads")
        self.playlists = menu_button("Playlists")
        self.playlists.menu().aboutToShow.connect(self.fill_playlist_menu)

        self.empty = QLabel("Your queue is empty", alignment=Qt.AlignmentFlag.AlignCenter)
        self.list_area = QStackedLayout()
        self.list_area.addWidget(self.empty)
        self.list_area.addWidget(self.view)
        self.picker, self.picking = ItemPicker(), False
        self.list_area.addWidget(self.picker)
        self.part_panel = PartPanel()
        self.cutting: DownloadJob | None = None
        self.player = Player()
        layout = column(
            row(self.link, self.add),
            row(self.mp4, self.mp3, self.other, self.quality, self.subtitles, None, self.playlists),
            row(self.notice, *self.notice_buttons, None, self.clear),
            self.part_panel,
            self.list_area,
            self.player,
            row(self.folder_button, self.speed_limit, self.after_download, None, self.primary),
            parent=self,
            margin=24,
        )
        layout.setStretchFactor(self.list_area, 1)
        layout.setStretchFactor(self.player, 1)
        self.show_notice("")
        # Files and links that are dropped here belong to the window.
        self.link.setAcceptDrops(False)
        self.remember_timer = QTimer(self, interval=REMEMBER_AFTER_MILLISECONDS, singleShot=True)

    def connect_signals(self) -> None:
        self.link.textEdited.connect(self.notice_paste)
        self.link.textChanged.connect(lambda text: self.add.setVisible(bool(text.strip())))
        self.link.returnPressed.connect(self.add_typed_links)
        self.add.clicked.connect(self.add_typed_links)
        self.mp4.clicked.connect(lambda: self.choose_format(Format.MP4))
        self.mp3.clicked.connect(lambda: self.choose_format(Format.MP3))
        self.subtitles.toggled.connect(lambda on: self.settings.setValue("subtitles", on))
        for number, button in enumerate(self.notice_buttons):
            button.clicked.connect(lambda _, n=number: self.notice_tasks[n]())
        self.clear.clicked.connect(self.clear_finished)
        self.picker.picked.connect(self.keep_picked)
        self.part_panel.chosen.connect(self.use_part)
        self.remember_timer.timeout.connect(self.remember_queue)
        for signal in (self.jobs.rowsInserted, self.jobs.rowsMoved, self.jobs.rowsRemoved):
            signal.connect(lambda *_: self.remember_timer.start())
        self.playlist_checked.connect(self.receive_check)
        self.view.action_requested.connect(self.perform)
        self.view.choice_requested.connect(self.show_format_menu)
        self.view.menu_opened.connect(self.fill_row_menu)
        self.view.item_visible.connect(self.load_details)
        self.media_found.connect(self.receive_media)
        self.details_loaded.connect(self.receive_details)

    # Remembering

    def remembered(self, name: str, default: Format | Quality | Sorting) -> object:
        try:
            return type(default)(self.settings.value(name, default))
        except ValueError:
            return default

    def remember_queue(self) -> None:
        self.remember_timer.stop()
        write_queue(self.saved_queue, [job.for_queue() for job in self.jobs.items if not job.file])

    def reopen_queue(self) -> None:
        jobs = [DownloadJob.from_queue(saved) for saved in read_queue(self.saved_queue)]
        self.jobs.extend(jobs)
        for job in jobs:
            if not job.is_found:
                self.look_up(job)
        self.refresh_controls()

    # Adding links

    def notice_paste(self, text: str) -> None:
        was_pasted = len(text) - len(self.typed) > 1
        self.typed = text
        if was_pasted and all(map(is_web_link, text.split())):
            self.add_typed_links()

    def paste(self) -> None:
        self.link.setText(QApplication.clipboard().text().strip())
        self.link.setFocus()
        self.notice_paste(self.link.text())

    def add_typed_links(self) -> None:
        for url in self.link.text().split():
            self.add_link(url)
        self.link.clear()
        self.typed = ""

    def add_link(self, url: str, whole_playlist: bool = False) -> None:
        choices = Choices(self.format, self.chosen_quality, self.subtitles.isChecked())
        job = DownloadJob(Media(url), choices, whole_playlist)
        self.add_jobs([job])
        self.view.scrollTo(self.jobs.index(self.jobs.items.index(job)))
        self.look_up(job)
        offers_playlist = is_web_link(url) and is_video_in_playlist(url) and not whole_playlist
        self.playlist_video = job if offers_playlist else None
        if offers_playlist:
            self.show_notice(
                "This video is part of a playlist.",
                ("Add whole playlist", self.add_whole_playlist),
            )
        else:
            self.show_notice("")

    def add_jobs(self, jobs: list[DownloadJob]) -> None:
        """Adds downloads above the finished ones."""
        self.jobs.insert(sum(job.state is not State.DONE for job in self.jobs.items), jobs)

    def add_whole_playlist(self) -> None:
        video = self.playlist_video
        if video in self.in_state(State.PREPARING, State.WAITING):
            self.jobs.remove(video)
        self.add_link(video.media.url, whole_playlist=True)

    def look_up(self, job: DownloadJob) -> None:
        job.state, job.detail = State.PREPARING, "Looking up the link"
        self.jobs.refresh(job)
        self.refresh_controls()
        run_in_background(self.run_look_up, job)

    def run_look_up(self, job: DownloadJob) -> None:
        with self.look_up_slots:
            try:
                self.media_found.emit(job, find_media(job.media.url, job.whole_playlist))
            except Exception as error:
                self.media_found.emit(job, error)

    def receive_media(self, job: DownloadJob, found: list[Media] | Exception) -> None:
        if job not in self.jobs.items:
            return
        if isinstance(found, Exception):
            self.fail(job, found)
        else:
            position = self.jobs.items.index(job)
            self.jobs.remove(job)
            jobs = [DownloadJob(media, job.choices) for media in found]
            for new in jobs:
                new.is_found = True
            self.jobs.insert(position, jobs)
            if found[0].playlist_title:
                self.offer_playlist(job, jobs)
        self.start_next()

    # Following playlists

    def offer_playlist(self, job: DownloadJob, jobs: list[DownloadJob]) -> None:
        url, title = job.media.url, jobs[0].media.playlist_title

        def follow() -> None:
            self.memory.follow(Playlist(url, title, job.choices))
            self.show_notice(f"Following {title}. New items join the queue when Magpie starts.")
            self.refresh_controls()

        choices = [("Choose items", lambda: self.pick_from(jobs))] if len(jobs) > 1 else []
        if not self.memory.is_followed(url):
            choices.append(("Follow this playlist", follow))
        self.show_notice(f"Added {title}.", *choices)

    def pick_from(self, jobs: list[DownloadJob]) -> None:
        self.picking = True
        self.picker.open_for([job for job in jobs if job in self.jobs.items and not job.file])
        self.refresh_controls()

    def keep_picked(self, unwanted: list[DownloadJob]) -> None:
        self.picking = False
        for job in unwanted:
            # Otherwise checking the playlist would bring it straight back.
            self.memory.remember(job.key)
            if job in self.jobs.items:
                self.remove(job)
        self.refresh_controls()

    def fill_playlist_menu(self) -> None:
        menu = self.playlists.menu()
        menu.clear()
        menu.addAction("Check all now", self.check_playlists)
        menu.addSeparator()
        for playlist in self.memory.followed:
            choices = menu.addMenu(playlist.title.replace("&", "&&"))
            choices.addAction("Check now", lambda p=playlist: self.check_playlist(p))
            choices.addAction("Stop following", lambda p=playlist: self.stop_following(p))
        menu.addSeparator()
        menu.addAction("Forget old downloads", self.forget_downloads)

    def check_playlists(self) -> None:
        for playlist in self.memory.followed:
            self.check_playlist(playlist)

    def check_playlist(self, playlist: Playlist) -> None:
        if not self.checks_running:
            self.new_from_playlists = 0
        self.checks_running += 1
        self.show_notice("Checking your playlists")
        run_in_background(self.run_check, playlist)

    def run_check(self, playlist: Playlist) -> None:
        with self.look_up_slots:
            try:
                found = find_media(playlist.url, whole_playlist=True)
                self.playlist_checked.emit(playlist, found)
            except Exception as error:
                self.playlist_checked.emit(playlist, error)

    def receive_check(self, playlist: Playlist, found: list[Media] | Exception) -> None:
        self.checks_running -= 1
        if isinstance(found, Exception):
            self.show_notice(f"{playlist.title} couldn't be checked: {found}")
            return
        queued = {job.key for job in self.jobs.items if not job.file}
        new = [media for media in self.memory.new_items(found) if media.key not in queued]
        jobs = [DownloadJob(media, playlist.choices) for media in new]
        for job in jobs:
            job.is_from_check = job.is_found = True
        self.add_jobs(jobs)
        self.new_from_playlists += len(jobs)
        if not self.checks_running:
            count = self.new_from_playlists
            items = "1 new item" if count == 1 else f"{count or 'no'} new items"
            self.show_notice(f"Your playlists have {items}.")
        self.start_next()

    def stop_following(self, playlist: Playlist) -> None:
        self.memory.stop_following(playlist)
        self.show_notice(f"Stopped following {playlist.title}.")
        self.refresh_controls()

    def forget_downloads(self) -> None:
        self.memory.forget_downloads()
        self.show_notice("Forgotten. The next check adds every item again. Your files are kept.")

    def load_details(self, job: DownloadJob) -> None:
        if not job.details_requested and job.state is not State.PREPARING:
            job.details_requested = True
            run_in_background(self.run_details, job, self.devicePixelRatio())

    def run_details(self, job: DownloadJob, pixel_ratio: float) -> None:
        with self.look_up_slots:
            media = job.media
            if not media.title:
                try:
                    [media] = find_media(media.url)
                except (Failed, ValueError):
                    return
            picture = fetch_thumbnail(media.thumbnail_url) if media.thumbnail_url else None
            self.details_loaded.emit(job, media, fit_thumbnail(picture, pixel_ratio))

    def receive_details(self, job: DownloadJob, media: Media, thumbnail: QImage) -> None:
        # The download may have started from the old details, so only the display changes.
        job.media = media
        if job.state is State.WAITING:
            job.detail = job.waiting_detail()
        if not thumbnail.isNull():
            job.thumbnail = QPixmap.fromImage(thumbnail)
        self.jobs.refresh(job)

    # Choosing options

    def choose_format(self, chosen: Format) -> None:
        self.format = chosen
        self.settings.setValue("format", str(chosen))
        self.other.setText(chosen if chosen in OTHER_MUSIC_FORMATS else "Other")
        button = {Format.MP4: self.mp4, Format.MP3: self.mp3}.get(chosen, self.other)
        button.setChecked(True)
        self.quality.setVisible(chosen is Format.MP4)

    def choose_quality(self, chosen: Quality) -> None:
        self.chosen_quality = chosen
        self.settings.setValue("quality", str(chosen))
        self.quality.setText("Best quality" if chosen is Quality.BEST else chosen)

    def show_format_menu(self, job: DownloadJob, position: QPoint) -> None:
        def change(**changes: object) -> None:
            self.change_choices(job, **changes)

        menu = QMenu(self)
        for quality in Quality:
            name = Format.MP4 if quality is Quality.BEST else f"{Format.MP4} {quality}"
            menu.addAction(name, lambda q=quality: change(format=Format.MP4, quality=q))
        menu.addSeparator()
        for music_format in (Format.MP3, *OTHER_MUSIC_FORMATS):
            menu.addAction(music_format, lambda f=music_format: change(format=f))
        menu.popup(position)

    def change_choices(self, job: DownloadJob, **changes: object) -> None:
        if job.state is State.WAITING:
            job.choices = replace(job.choices, **changes)
            # What was downloaded before a pause may not fit the new choice.
            self.forget_unfinished(job)
            job.detail = job.waiting_detail()
            self.jobs.refresh(job)
            self.remember_timer.start()

    def fill_row_menu(self, job: DownloadJob, menu: QMenu) -> None:
        if job.state is State.DONE:
            files = [job.file]
            open_in = QMenu("Open in", menu)
            fill_open_menu(
                open_in, [job.file.path], lambda screen: self.open_requested.emit(screen, files)
            )
            if open_in.actions() and job.file.path.exists():
                menu.addMenu(open_in)
        elif job.state is State.WAITING:
            menu.addAction("Only a part", lambda: self.cut(job))

    def cut(self, job: DownloadJob) -> None:
        self.cutting = job
        self.part_panel.open_for(job.card().title, job.choices.part, job.media.seconds)

    def use_part(self, part: tuple[float, float] | None) -> None:
        self.change_choices(self.cutting, part=part)

    @property
    def chosen_folder(self) -> Path | None:
        saved = self.settings.value("folder")
        return Path(saved) if saved and Path(saved).is_dir() else None

    @property
    def folder(self) -> Path:
        downloads = QStandardPaths.StandardLocation.DownloadLocation
        return self.chosen_folder or Path(QStandardPaths.writableLocation(downloads))

    def change_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Save files to", str(self.folder))
        if chosen:
            self.settings.setValue("folder", chosen)
            self.refresh_controls()

    def fill_folder_menu(self) -> None:
        menu = self.folder_button.menu()
        menu.clear()
        menu.addAction("Change folder", self.change_folder)
        menu.addSeparator()
        for sorting in Sorting:
            action = menu.addAction(sorting, lambda s=sorting: self.choose_sorting(s))
            action.setCheckable(True)
            action.setChecked(sorting is self.sorting)

    def choose_sorting(self, sorting: Sorting) -> None:
        self.settings.setValue("sorting", str(sorting))
        self.refresh_controls()

    @property
    def sorting(self) -> Sorting:
        return self.remembered("sorting", Sorting.NONE)

    def fill_step_menu(self) -> None:
        self.step_boxes = {step: QCheckBox(step) for step in Step}
        for step, box in self.step_boxes.items():
            box.setChecked(step in (self.settings.value("after_download") or ""))
            box.toggled.connect(self.remember_steps)
            # A box keeps the menu open, so that several can be chosen at once.
            action = QWidgetAction(self.after_download.menu())
            action.setDefaultWidget(box)
            self.after_download.menu().addAction(action)

    def remember_steps(self) -> None:
        self.settings.setValue("after_download", ", ".join(self.steps))
        self.refresh_controls()

    @property
    def steps(self) -> list[Step]:
        return [step for step, box in self.step_boxes.items() if box.isChecked()]

    def choose_speed_limit(self, name: str) -> None:
        self.settings.setValue("speed_limit", name)
        self.refresh_controls()

    @property
    def speed_limit_name(self) -> str:
        saved = self.settings.value("speed_limit")
        return saved if saved in SPEED_LIMITS else "No speed limit"

    @property
    def chosen_speed_limit(self) -> int | None:
        return SPEED_LIMITS[self.speed_limit_name] or None

    # Running downloads

    def start(self, job: DownloadJob) -> None:
        folder = self.folder
        job.unfinished = job.unfinished or lasting_unfinished_folder(folder)
        job.steps = [] if job.choices.format is Format.MP4 else self.steps
        is_louder = Step.LOUDNESS in job.steps
        job.saving = Saving(
            folder, job.unfinished, self.sorting, self.chosen_speed_limit, is_louder
        )
        self.remember_queue()
        super().start(job)

    def work(self, job: DownloadJob, cancelled: Event) -> list[str]:
        report = self.report_to(cancelled)
        with job.lock:
            if cancelled.is_set():
                raise Cancelled
            saved = download(job.media, job.choices, job.saving, report, cancelled)
            job.file = saved
            part, seconds = job.choices.part, job.media.seconds
            return finish_song(saved, job.steps, seconds, part, report, cancelled)

    def complete(self, job: DownloadJob, added: list[str]) -> None:
        job.state, job.unfinished = State.DONE, None
        job.detail = described("Finished", clock(self.seconds_of(job)), *added)
        self.memory.remember(job.key)
        unfinished = sum(other.state is not State.DONE for other in self.jobs.items)
        self.jobs.move(self.jobs.items.index(job), unfinished)
        self.saved.emit(job.file, job)

    def seconds_of(self, job: DownloadJob) -> float | None:
        part = job.choices.part
        return part[1] - part[0] if part else job.media.seconds

    def stop_active(self) -> None:
        job = self.active
        if job and job.file:
            # The download itself is done, so only the steps after it are left out.
            self.cancelled.set()
            self.view.stop_gliding()
            self.active = None
            self.complete(job, [])
            self.jobs.refresh(job)
            self.refresh_controls()
        else:
            super().stop_active()

    def forget_unfinished(self, job: DownloadJob) -> None:
        folder, job.unfinished = job.unfinished, None

        def delete() -> None:
            with job.lock:
                delete_unfinished(folder)

        if folder:
            self.threads.append(run_in_background(delete))

    def remove(self, job: DownloadJob) -> None:
        super().remove(job)
        self.forget_unfinished(job)

    def clear_finished(self) -> None:
        for job in self.in_state(State.DONE):
            self.jobs.remove(job)
        self.refresh_controls()

    def shut_down(self) -> None:
        self.player.release()
        if self.active:
            self.stop_active()
        self.remember_queue()
        super().shut_down()

    def fail(self, job: DownloadJob, error: Exception) -> None:
        super().fail(job, error)
        came_from_yt_dlp = error.__cause__ is not None
        if self.update_waiting and came_from_yt_dlp:
            self.show_notice("A yt-dlp update is ready. Restart the app, then try again.")

    def perform(self, job: DownloadJob, action: Action) -> None:
        match action:
            case Action.PLAY:
                self.player.play(job.file.path)
            case Action.SHOW_FOLDER:
                open_path(job.file.path.parent)
            case Action.RETRY if job.unfinished and job.unfinished.exists():
                job.state, job.detail = State.WAITING, job.waiting_detail()
                self.jobs.refresh(job)
                self.start_next()
            case Action.RETRY:
                job.unfinished = None
                self.look_up(job)
            case Action.REMOVE:
                if job.is_from_check and job.state is State.WAITING:
                    # Otherwise the next check would bring it straight back.
                    self.memory.remember(job.key)
                self.remove(job)

    def refresh_controls(self) -> None:
        super().refresh_controls()
        shown = self.view if self.jobs.items else self.empty
        self.list_area.setCurrentWidget(self.picker if self.picking else shown)
        for widget in (self.notice, *self.notice_buttons):
            widget.setVisible(bool(widget.text()) and not self.picking)
        self.clear.setVisible(bool(self.in_state(State.DONE)) and not self.picking)
        self.after_download.setText(
            f"After download: {len(self.steps)}" if self.steps else "After download"
        )
        self.add.setVisible(bool(self.link.text().strip()))
        self.playlists.setVisible(bool(self.memory.followed))
        limit = self.speed_limit_name.removeprefix("Up to ")
        self.speed_limit.setText(limit if self.chosen_speed_limit else "Full speed")
        chosen = self.chosen_folder
        name = chosen.name or str(chosen) if chosen else "Default Folder"
        is_long = len(name) > LONGEST_FOLDER_NAME
        name = f"{name[:LONGEST_FOLDER_NAME]}…" if is_long else name
        self.folder_button.setText(name.replace("&", "&&"))
        self.folder_button.setToolTip(f"Files are saved to {self.folder}")

    def show_notice(self, message: str, *choices: tuple[str, Callable[[], None]]) -> None:
        self.notice.setText(message)
        self.notice.setVisible(bool(message))
        self.notice_tasks = [task for _, task in choices]
        for number, button in enumerate(self.notice_buttons):
            button.setText(choices[number][0] if number < len(choices) else "")
            button.setVisible(bool(button.text()))

    def rescale(self) -> None:
        super().rescale()
        self.player.rescale()
