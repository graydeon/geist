import asyncio
from poltergeist.machine import Change, LocalMachine, diff

def run(coro):
    return asyncio.run(coro)

def test_run_snapshot_and_diff(tmp_path):
    m = LocalMachine(tmp_path)
    run(m.write_files({"work/a.txt": b"one\n", "work/b.txt": b"two\n"}))
    before = run(m.snapshot())
    rc, out = run(m.run("echo hi; echo three > work/c.txt; echo 2 > work/b.txt; rm work/a.txt"))
    assert (rc, out.strip()) == (0, "hi")
    changes = diff(before, run(m.snapshot()))
    assert [(c.path, c.kind) for c in changes] == [
        ("work/a.txt", "deleted"), ("work/b.txt", "modified"), ("work/c.txt", "created")]
    assert changes[2].content == b"three\n" and changes[0].content is None

def test_timeout_returns_124(tmp_path):
    rc, out = run(LocalMachine(tmp_path).run("sleep 5", timeout=1))
    assert rc == 124 and "[command stopped after 1 seconds]" in out

def test_binary_output_is_decoded(tmp_path):
    rc, out = run(LocalMachine(tmp_path).run(r"printf '\xff\xfeok'"))
    assert rc == 0 and out.endswith("ok")

def test_apply_skips_what_cannot_be_applied(tmp_path):
    m = LocalMachine(tmp_path)
    run(m.write_files({"work/a.txt": b"one\n"}))
    skipped = run(m.apply([
        Change("work/a.txt", "modified", b"uno\n"),
        Change("work/gone.txt", "modified", b"x"),
        Change("work/gone.txt", "deleted", None),
        Change("work/a.txt", "created", b"clash"),
        Change("work/new.txt", "created", b"new\n"),
    ]))
    assert [(c.path, c.kind) for c in skipped] == [
        ("work/gone.txt", "modified"), ("work/gone.txt", "deleted"), ("work/a.txt", "created")]
    state = run(m.snapshot())
    assert state["work/a.txt"].content == b"uno\n" and state["work/new.txt"].content == b"new\n"

def test_whole_folder_deleted_is_a_diff_not_a_crash(tmp_path):
    m = LocalMachine(tmp_path)
    run(m.write_files({"work/a.txt": b"one\n"}))
    before = run(m.snapshot())
    run(m.run("rm -rf work"))
    assert [(c.path, c.kind) for c in diff(before, run(m.snapshot()))] == [("work/a.txt", "deleted")]
