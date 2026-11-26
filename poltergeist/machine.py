"""The shared computer: run commands, take file snapshots, diff and apply file changes."""
import asyncio
import hashlib
import os
import signal
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol


@dataclass(frozen=True)
class FileState:
    sha256: str
    mtime: float
    content: bytes


@dataclass(frozen=True)
class Change:
    path: str
    kind: Literal["created", "modified", "deleted"]
    content: bytes | None


def diff(before: dict[str, FileState], after: dict[str, FileState]) -> list[Change]:
    """File changes from one snapshot to the next, sorted by path. Content compared by hash."""
    out = []
    for path in sorted(before.keys() | after.keys()):
        if path not in after:
            out.append(Change(path, "deleted", None))
        elif path not in before:
            out.append(Change(path, "created", after[path].content))
        elif before[path].sha256 != after[path].sha256:
            out.append(Change(path, "modified", after[path].content))
    return out


class Machine(Protocol):
    async def run(self, cmd: str, timeout: int = 30) -> tuple[int, str]: ...
    async def snapshot(self) -> dict[str, FileState]: ...
    async def write_files(self, files: dict[str, bytes]) -> None: ...
    async def apply(self, changes: list[Change]) -> list[Change]: ...
    async def close(self) -> None: ...


class LocalMachine:
    """A temp folder on this computer. For tests with scripted commands only."""

    def __init__(self, home: Path):
        self.home = Path(home)

    async def run(self, cmd: str, timeout: int = 30) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            "bash", "-c", cmd, cwd=self.home, env={**os.environ, "HOME": str(self.home)},
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        reader = asyncio.ensure_future(proc.stdout.read())
        try:
            rc = await asyncio.wait_for(proc.wait(), timeout)
            note = ""
        except TimeoutError:
            os.killpg(proc.pid, signal.SIGKILL)
            await proc.wait()
            rc, note = 124, f"\n[command stopped after {timeout} seconds]"
        return rc, (await reader).decode(errors="replace") + note

    async def snapshot(self) -> dict[str, FileState]:
        out = {}
        for p in self.home.rglob("*"):
            if p.is_file() and not p.is_symlink():
                data = p.read_bytes()
                out[p.relative_to(self.home).as_posix()] = FileState(
                    hashlib.sha256(data).hexdigest(), p.stat().st_mtime, data)
        return out

    async def write_files(self, files: dict[str, bytes]) -> None:
        for path, data in files.items():
            p = self.home / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    async def apply(self, changes: list[Change]) -> list[Change]:
        skipped = []
        for c in changes:
            exists = (self.home / c.path).is_file()
            if exists == (c.kind == "created"):
                skipped.append(c)
            elif c.kind == "deleted":
                (self.home / c.path).unlink()
            else:
                await self.write_files({c.path: c.content})
        return skipped

    async def close(self) -> None:
        pass
