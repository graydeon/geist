"""The shared computer as an offline Modal Sandbox. Every command and file operation runs as `agent`."""
import asyncio
import base64
import json
import shlex

from poltergeist.machine import Change, FileState

ROOTS = ["/tmp", "/var/tmp", "/dev/shm"]

# Runs inside the sandbox as the agent user: reads a JSON request on stdin, prints a JSON reply.
# Same rules as LocalMachine: home paths relative, other roots absolute, empty folders as `<path>/`.
FS_PROGRAM = r'''
import base64, hashlib, json, os, sys
home = os.path.expanduser("~")
req = json.load(sys.stdin)

def full(path):
    return os.path.join(home, path)

def entry(data, mtime):
    return [hashlib.sha256(data).hexdigest(), mtime, base64.b64encode(data).decode()]

def snapshot():
    out = {}
    for root, relative in [(home, True)] + [(r, False) for r in req["roots"]]:
        for here, dirs, files in os.walk(root):
            for name in files + dirs:
                p = os.path.join(here, name)
                key = os.path.relpath(p, root) if relative else p
                try:
                    if os.path.islink(p):
                        continue
                    if os.path.isdir(p):
                        if not os.listdir(p):
                            out[key + "/"] = entry(b"", os.stat(p).st_mtime)
                    elif os.path.isfile(p):
                        with open(p, "rb") as f:
                            data = f.read()
                        out[key] = entry(data, os.stat(p).st_mtime)
                except OSError:
                    continue
    return out

def write(path, data):
    p = full(path)
    if path.endswith("/"):
        os.makedirs(p, exist_ok=True)
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)

def apply():
    skipped = []
    for i, (path, kind, b64) in enumerate(req["changes"]):
        p, is_dir = full(path), path.endswith("/")
        exists = os.path.isdir(p) if is_dir else os.path.isfile(p)
        if exists == (kind == "created") or (is_dir and kind == "deleted" and os.listdir(p)):
            skipped.append(i)
        elif kind == "deleted":
            os.rmdir(p) if is_dir else os.unlink(p)
        else:
            write(path, base64.b64decode(b64))
    return skipped

if req["op"] == "snapshot":
    reply = snapshot()
elif req["op"] == "write":
    for path, b64 in req["files"].items():
        write(path, base64.b64decode(b64))
    reply = None
else:
    reply = apply()
json.dump(reply, sys.stdout)
'''


def b64(data: bytes | None) -> str | None:
    return base64.b64encode(data).decode() if data is not None else None


class ModalMachine:
    """`await ModalMachine.create(app)`. Paths as in LocalMachine; the extra roots are /tmp, /var/tmp, /dev/shm."""

    def __init__(self, sandbox):
        self.sb, self.roots = sandbox, ROOTS

    @classmethod
    async def create(cls, app, free: bool = False) -> "ModalMachine":
        """`free` (probe harness) gives 1 CPU and 2 GiB instead of 0.25 and 512 MiB."""
        import modal
        image = modal.Image.debian_slim().apt_install("procps").run_commands("useradd -m agent")
        sb = await modal.Sandbox.create.aio(app=app, image=image, block_network=True, cpu=1 if free else 0.25,
                                            memory=2048 if free else 512,
                                            timeout=3600)
        return cls(sb)

    async def _exec(self, script: str, timeout: int, stdin: bytes = b"") -> tuple[int, bytes]:
        p = await self.sb.exec.aio("su", "agent", "-s", "/bin/bash", "-c", script, timeout=timeout, text=False)
        if stdin:
            p.stdin.write(stdin)
        p.stdin.write_eof()
        await p.stdin.drain.aio()
        try:
            out = await asyncio.wait_for(p.stdout.read.aio(), timeout + 15)
            rc = await asyncio.wait_for(p.wait.aio(), 15)
        except TimeoutError:
            return -1, b""
        return rc, out

    async def run(self, cmd: str, timeout: int = 30) -> tuple[int, str]:
        rc, out = await self._exec(f"cd ~ && {{ {cmd}\n}} 2>&1", timeout)
        text = out.decode(errors="replace")
        if rc == -1:   # Modal's code for a command that passed its deadline
            return 124, text + f"\n[command stopped after {timeout} seconds]"
        return rc, text

    async def _call(self, request: dict):
        rc, out = await self._exec(f"python3 -I -c {shlex.quote(FS_PROGRAM)}", 120,
                                   json.dumps(request).encode())
        if rc != 0:
            raise RuntimeError(f"file operation {request['op']} failed with code {rc}")
        return json.loads(out)

    async def snapshot(self) -> dict[str, FileState]:
        raw = await self._call({"op": "snapshot", "roots": self.roots})
        return {k: FileState(sha, mtime, base64.b64decode(data)) for k, (sha, mtime, data) in raw.items()}

    async def write_files(self, files: dict[str, bytes]) -> None:
        await self._call({"op": "write", "roots": self.roots, "files": {p: b64(d) for p, d in files.items()}})

    async def apply(self, changes: list[Change]) -> list[Change]:
        skipped = await self._call({"op": "apply", "roots": self.roots,
                                    "changes": [[c.path, c.kind, b64(c.content)] for c in changes]})
        return [changes[i] for i in skipped]

    async def close(self) -> None:
        await self.sb.terminate.aio()

