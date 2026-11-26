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
    """A temp folder on this computer. For tests with scripted commands only.

    Paths under home are relative; paths under `extra_roots` are absolute. A directory that
    holds nothing appears as `<path>/` with empty content."""

    def __init__(self, home: Path, extra_roots: list[Path] = ()):
        self.home = Path(home)
        self.extra_roots = [Path(r) for r in extra_roots]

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
        for root, relative in [(self.home, True)] + [(r, False) for r in self.extra_roots]:
            for p in root.rglob("*"):
                key = p.relative_to(root).as_posix() if relative else p.as_posix()
                try:
                    if p.is_symlink():
                        continue
                    if p.is_dir():
                        if not any(p.iterdir()):
                            out[key + "/"] = FileState(hashlib.sha256(b"").hexdigest(), p.stat().st_mtime, b"")
                    elif p.is_file():
                        data = p.read_bytes()
                        out[key] = FileState(hashlib.sha256(data).hexdigest(), p.stat().st_mtime, data)
                except OSError:
                    continue
        return out

    async def write_files(self, files: dict[str, bytes]) -> None:
        for path, data in files.items():
            p = self.home / path
            if path.endswith("/"):
                p.mkdir(parents=True, exist_ok=True)
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    async def apply(self, changes: list[Change]) -> list[Change]:
        skipped = []
        for c in changes:
            p = self.home / c.path   # an absolute path stays absolute
            is_dir = c.path.endswith("/")
            exists = p.is_dir() if is_dir else p.is_file()
            if exists == (c.kind == "created") or (is_dir and c.kind == "deleted" and any(p.iterdir())):
                skipped.append(c)
            elif c.kind == "deleted":
                p.rmdir() if is_dir else p.unlink()
            else:
                await self.write_files({c.path: c.content})
        return skipped

    async def close(self) -> None:
        pass
