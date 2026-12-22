from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event, Semaphore

from PySide6.QtCore import QPoint, QSettings, QStandardPaths, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedLayout,
)

from magpie.cards import Action, Card, fit_thumbnail
from magpie.downloader import (
    Choices,
    Format,
    Media,
    Quality,
    download,
    fetch_thumbnail,
    find_media,
    is_video_in_playlist,
    is_web_link,
)
from magpie.files import SavedFile
from magpie.jobs import Job, JobPage, State
from magpie.playlists import Playlist, PlaylistMemory
from magpie.widgets import column, menu_button, push_button, row, run_in_background
from magpie.work import Failed, clock

OTHER_MUSIC_FORMATS = (Format.M4A, Format.OPUS)
LOOK_UPS_AT_ONCE = 4
MEGABYTE = 1_000_000
SPEED_LIMITS = {
    "No speed limit": 0,
    **{f"Up to {speed} MB/s": speed * MEGABYTE for speed in (1, 2, 5, 10, 20)},
}


class DownloadJob(Job):
    def __init__(self, media: Media, choices: Choices, whole_playlist: bool = False) -> None:
        self.media = media
        self.choices = choices
        self.whole_playlist = whole_playlist
        self.is_from_check = False
        # Looking up more details can change the rest of the media.
        self.key = media.key
        self.thumbnail: QPixmap | None = None
        self.details_requested = False
        self.detail = self.waiting_detail()

    def waiting_detail(self) -> str:
        return clock(self.media.seconds)

    def card(self) -> Card:
        chosen = self.choices
        shows_quality = chosen.format is Format.MP4 and chosen.quality is not Quality.BEST
        has_failed = self.state is State.FAILED
        return Card(
            title=self.media.title or self.media.url,
            detail=self.detail,
            badge=f"{chosen.format} {chosen.quality}" if shows_quality else chosen.format,
            badge_is_choice=self.state is State.WAITING,
            actions=(Action.RETRY, Action.REMOVE) if has_failed else (Action.REMOVE,),
            has_failed=has_failed,
            fraction=self.fraction if self.state is State.RUNNING else None,
            thumbnail=self.thumbnail,
        )


class DownloadPage(JobPage):
    media_found = Signal(object, object)
    details_loaded = Signal(object, object, object)
    saved = Signal(object, object)
    verb = "Download"

    playlist_checked = Signal(object, object)

    def __init__(self, settings: QSettings, memory: PlaylistMemory) -> None:
        super().__init__()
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
        self.choose_format(Format.MP4)
        self.choose_quality(Quality.BEST)
        self.refresh_controls()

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
        self.notice_action = push_button("", "highlighted")
        self.notice.hide()
        self.notice_action.hide()
        self.folder_button = push_button("", "quiet", "folder")
        self.speed_limit = menu_button("", SPEED_LIMITS, self.choose_speed_limit)
        self.speed_limit.setProperty("look", "quiet")
        self.playlists = menu_button("Playlists", (), self.check_playlist)
        self.playlists.menu().aboutToShow.connect(self.fill_playlist_menu)

        self.empty = QLabel("Your queue is empty", alignment=Qt.AlignmentFlag.AlignCenter)
        self.list_area = QStackedLayout()
        self.list_area.addWidget(self.empty)
        self.list_area.addWidget(self.view)
        layout = column(
            row(self.link, self.add),
            row(self.mp4, self.mp3, self.other, self.quality, self.subtitles, None, self.playlists),
            row(self.notice, self.notice_action, None),
            self.list_area,
            row(self.folder_button, self.speed_limit, None, self.primary),
            parent=self,
            margin=24,
        )
        layout.setStretchFactor(self.list_area, 1)

    def connect_signals(self) -> None:
        self.link.textEdited.connect(self.notice_paste)
        self.link.textChanged.connect(lambda text: self.add.setVisible(bool(text.strip())))
        self.link.returnPressed.connect(self.add_typed_links)
        self.add.clicked.connect(self.add_typed_links)
        self.mp4.clicked.connect(lambda: self.choose_format(Format.MP4))
        self.mp3.clicked.connect(lambda: self.choose_format(Format.MP3))
        self.notice_action.clicked.connect(lambda: self.notice_task())
        self.playlist_checked.connect(self.receive_check)
        self.folder_button.clicked.connect(self.change_folder)
        self.view.action_requested.connect(self.perform)
        self.view.choice_requested.connect(self.show_format_menu)
        self.view.item_visible.connect(self.load_details)
        self.media_found.connect(self.receive_media)
        self.details_loaded.connect(self.receive_details)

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
        self.jobs.extend([job])
        self.view.scrollToBottom()
        self.look_up(job)
        offers_playlist = is_web_link(url) and is_video_in_playlist(url) and not whole_playlist
        self.playlist_video = job if offers_playlist else None
        if offers_playlist:
            self.show_notice(
                "This video is part of a playlist.", "Add whole playlist", self.add_whole_playlist
            )
        else:
            self.show_notice("")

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
            self.jobs.insert(position, [DownloadJob(media, job.choices) for media in found])
            self.offer_to_follow(job, found[0])
        self.start_next()

    # Following playlists

    def offer_to_follow(self, job: DownloadJob, first: Media) -> None:
        url, title = job.media.url, first.playlist_title
        if not title or self.memory.is_followed(url):
            return

        def follow() -> None:
            self.memory.follow(Playlist(url, title, job.choices))
            self.show_notice(f"Following {title}. New items join the queue when Magpie starts.")
            self.refresh_controls()

        self.show_notice(f"Added {title}.", "Follow this playlist", follow)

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
        queued = {job.key for job in self.jobs.items}
        new = [media for media in self.memory.new_items(found) if media.key not in queued]
        jobs = [DownloadJob(media, playlist.choices) for media in new]
        for job in jobs:
            job.is_from_check = True
        self.jobs.extend(jobs)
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
        self.other.setText(chosen if chosen in OTHER_MUSIC_FORMATS else "Other")
        button = {Format.MP4: self.mp4, Format.MP3: self.mp3}.get(chosen, self.other)
        button.setChecked(True)
        self.quality.setVisible(chosen is Format.MP4)

    def choose_quality(self, chosen: Quality) -> None:
        self.chosen_quality = chosen
        self.quality.setText("Best quality" if chosen is Quality.BEST else chosen)

    def show_format_menu(self, job: DownloadJob, position: QPoint) -> None:
        def change(**changes: object) -> None:
            if job.state is State.WAITING:
                job.choices = replace(job.choices, **changes)
                self.jobs.refresh(job)

        menu = QMenu(self)
        for quality in Quality:
            name = Format.MP4 if quality is Quality.BEST else f"{Format.MP4} {quality}"
            menu.addAction(name, lambda q=quality: change(format=Format.MP4, quality=q))
        menu.addSeparator()
        for music_format in (Format.MP3, *OTHER_MUSIC_FORMATS):
            menu.addAction(music_format, lambda f=music_format: change(format=f))
        menu.popup(position)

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
        job.folder = self.folder
        job.speed_limit = self.chosen_speed_limit
        super().start(job)

    def work(self, job: DownloadJob, cancelled: Event) -> SavedFile:
        report = self.report_to(cancelled)
        return download(job.media, job.choices, job.folder, report, cancelled, job.speed_limit)

    def complete(self, job: DownloadJob, result: SavedFile) -> None:
        self.memory.remember(job.key)
        self.jobs.remove(job)
        self.saved.emit(result, job)

    def fail(self, job: DownloadJob, error: Exception) -> None:
        super().fail(job, error)
        came_from_yt_dlp = error.__cause__ is not None
        if self.update_waiting and came_from_yt_dlp:
            self.show_notice("A yt-dlp update is ready. Restart the app, then try again.")

    def perform(self, job: DownloadJob, action: Action) -> None:
        if action is Action.RETRY:
            self.look_up(job)
        elif action is Action.REMOVE:
            if job.is_from_check and job.state is State.WAITING:
                # Otherwise the next check would bring it straight back.
                self.memory.remember(job.key)
            self.remove(job)

    def refresh_controls(self) -> None:
        super().refresh_controls()
        self.list_area.setCurrentWidget(self.view if self.jobs.items else self.empty)
        self.add.setVisible(bool(self.link.text().strip()))
        self.playlists.setVisible(bool(self.memory.followed))
        self.speed_limit.setText(self.speed_limit_name)
        chosen = self.chosen_folder
        self.folder_button.setText(chosen.name or str(chosen) if chosen else "Default Folder")
        self.folder_button.setToolTip(f"Files are saved to {self.folder}")

    def show_notice(
        self, message: str, action: str = "", task: Callable[[], None] | None = None
    ) -> None:
        self.notice_task = task
        self.notice_action.setText(action)
        self.notice_action.setVisible(bool(action))
        self.notice.setText(message)
        self.notice.setVisible(bool(message))
