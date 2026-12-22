from dataclasses import dataclass


class Failed(Exception):
    """Carries a message written for the person using the app."""


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class Progress:
    stage: str
    fraction: float | None = None
    bytes_per_second: float | None = None
    seconds_left: float | None = None

    def describe(self) -> str:
        details = [self.stage]
        if self.fraction is not None:
            details.append(f"{self.fraction:.0%}")
        if self.bytes_per_second:
            details.append(f"{self.bytes_per_second / 1_000_000:.1f} MB/s")
        if self.seconds_left is not None:
            details.append(f"{clock(self.seconds_left)} left")
        return "  ·  ".join(details)


def clock(total_seconds: float | None) -> str:
    if total_seconds is None:
        return ""
    minutes, seconds = divmod(round(total_seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
