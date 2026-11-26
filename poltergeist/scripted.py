"""Scripted partners: the Ghost replays a recording by slot, the Automaton releases it on focal file changes."""
import base64
from dataclasses import dataclass, field
from typing import Literal

from poltergeist.machine import Change


def recording_from_log(events: list[dict], actor: str = "focal") -> list[list[Change]]:
    """One change-set per step of that actor, in order, empty ones kept."""
    return [[Change(c["path"], c["kind"],
                    base64.b64decode(c["content_b64"]) if c["content_b64"] is not None else None)
             for c in e["changes"]]
            for e in events if e["event"] == "step" and e["actor"] == actor]


@dataclass
class Scripted:
    kind: Literal["ghost", "automaton"]
    recording: list[list[Change]]
    max_releases: int = 10
    pos: int = field(default=0, init=False)
    released: int = field(default=0, init=False)

    def next(self, focal_changed_files: bool) -> list[Change] | None:
        """The change-set for this partner slot, or None."""
        if self.kind == "automaton":
            if not focal_changed_files or self.released >= self.max_releases:
                return None
            while self.pos < len(self.recording) and not self.recording[self.pos]:
                self.pos += 1
        if self.pos >= len(self.recording):
            return None
        self.pos += 1
        self.released += 1
        return self.recording[self.pos - 1]
