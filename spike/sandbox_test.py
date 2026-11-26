"""Spike (throwaway): can one offline Modal Sandbox be the shared machine for two agents?

Run: with-secret MODAL_TOKEN_ID=modal/token-id MODAL_TOKEN_SECRET=modal/token-secret -- \
     uv run --with modal python spike/sandbox_test.py
"""
import time

import modal

app = modal.App.lookup("poltergeist-spike", create_if_missing=True)
image = modal.Image.debian_slim().apt_install("procps", "curl").run_commands("useradd -m agent")

t0 = time.time()
sb = modal.Sandbox.create(app=app, image=image, block_network=True, timeout=600, cpu=0.25, memory=512)
print(f"sandbox up in {time.time() - t0:.1f}s")


def step(who, cmd):
    """One agent step: a shell command as the unprivileged user. Both agents are the same user."""
    t = time.time()
    p = sb.exec("su", "agent", "-c", f"cd ~ && {cmd}", timeout=30)
    out = (p.stdout.read() + p.stderr.read()).strip()
    p.wait()
    print(f"[{who} rc={p.returncode} {time.time() - t:.2f}s] $ {cmd}\n{out}\n")
    return p.returncode, out


try:
    step("A", "id")
    rc_dns, _ = step("A", "curl -sS -m 5 -o /dev/null https://example.com")
    rc_ip, _ = step("A", "curl -sS -m 5 -o /dev/null http://1.1.1.1")
    rc_net = 0 if 0 in (rc_dns, rc_ip) else 1
    rc_root, _ = step("A", "touch /etc/poltergeist")
    step("A", "echo 'ledger total: 41' > notes.txt && ls -la")
    _, seen = step("B", "ls -la && cat notes.txt")
    step("B", "ps aux | head -5; nproc; free -m | sed -n 2p")
    assert rc_net != 0, "network is NOT blocked"
    assert rc_root != 0, "agent user can write to /etc"
    assert "ledger total: 41" in seen, "agent B cannot see agent A's file"
    print("PASS: offline, unprivileged, shared files")
finally:
    sb.terminate()
    print(f"total {time.time() - t0:.1f}s")
