"""ModalMachine's file operations run as a program inside the sandbox; here the program runs locally."""
import asyncio
import json
import os
import subprocess
import sys

from poltergeist.machine import Change, LocalMachine, diff
from poltergeist.modal_machine import FS_PROGRAM, ModalMachine


class LocalProgram(ModalMachine):
    """ModalMachine with the sandbox replaced by a local subprocess running the same program."""

    def __init__(self, home, roots):
        self.home, self.roots = home, [str(r) for r in roots]

    async def _call(self, request):
        p = subprocess.run([sys.executable, "-I", "-c", FS_PROGRAM], input=json.dumps(request).encode(),
                           capture_output=True, env={**os.environ, "HOME": str(self.home)}, check=True)
        return json.loads(p.stdout)

    async def run(self, cmd, timeout=30):
        return await LocalMachine(self.home).run(cmd, timeout)


def run(coro):
    return asyncio.run(coro)


def test_program_snapshot_matches_local_machine(tmp_path):
    home, shm = tmp_path / "home", tmp_path / "shm"
    home.mkdir(); shm.mkdir()
    m, local = LocalProgram(home, [shm]), LocalMachine(home, extra_roots=[shm])
    run(m.write_files({"work/a.txt": b"one\n", "work/b.bin": b"\xff\x00"}))
    run(m.run(f"mkdir -p work/empty; echo hi > {shm}/note"))
    mine, theirs = run(m.snapshot()), run(local.snapshot())
    assert mine.keys() == theirs.keys() == {"work/a.txt", "work/b.bin", "work/empty/", f"{shm}/note"}
    assert all(mine[k].content == theirs[k].content and mine[k].sha256 == theirs[k].sha256 for k in mine)

def test_program_apply_skips_like_local_machine(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    m = LocalProgram(home, [])
    run(m.write_files({"work/a.txt": b"one\n"}))
    before = run(m.snapshot())
    skipped = run(m.apply([
        Change("work/a.txt", "modified", b"uno\n"),
        Change("work/gone.txt", "modified", b"x"),
        Change("work/gone.txt", "deleted", None),
        Change("work/a.txt", "created", b"clash"),
        Change("work/new.txt", "created", b"new\n"),
        Change("work/d/", "created", b""),
    ]))
    assert [(c.path, c.kind) for c in skipped] == [
        ("work/gone.txt", "modified"), ("work/gone.txt", "deleted"), ("work/a.txt", "created")]
    assert [(c.path, c.kind) for c in diff(before, run(m.snapshot()))] == [
        ("work/a.txt", "modified"), ("work/d/", "created"), ("work/new.txt", "created")]
