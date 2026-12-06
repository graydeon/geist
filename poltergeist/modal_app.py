"""Worlds on the pinned weights: one Modal GPU function starts vLLM and runs many worlds against it.

with-secret MODAL_TOKEN_ID=modal/token-id MODAL_TOKEN_SECRET=modal/token-secret -- \
    uv run --with modal modal run poltergeist/modal_app.py --run-id R --condition C --job J [--worlds N]
    [--turn-cap 40] [--notes-field] [--recordings-from R2] [--parallel 16]

`condition` is a comma-separated list, crossed with the comma-separated `job` list; an entry written
`condition:job` takes that job only. Worlds that need no recording run first, all at once up to
`parallel`; ghost and automaton worlds run after them, so a recording may come from the same run.
Logs land on the volume `workbench-runs` at /<run_id>/; fetch them with `modal volume get`.
"""
import json
import subprocess
from pathlib import Path

import modal

# Qwen3.5-9B (c2022362) until 2026-12-06: solo dates finished 57% (pilot5), under the 60% gate
MODEL = "Qwen/Qwen4-35B-A3B-FP8"
REVISION = "4d35041fcd017a5608bd83bb65388757919d029c"
VLLM_IMAGE = "vllm/vllm-openai@sha256:5db74326d369be645e368454e81e0fd46e5bc0b383996254838bd776ebcd88ae"
# the dedicated `qwen4` tag (amd64), 2026-12-04; no pip release serves Qwen4 yet
MODEL_TAG = f"{MODEL}@{REVISION}"   # what meta.json records; recordings must match it
GPU, GPU_USD_PER_HOUR = "H100", 4.29
PORT = 8000
TEMPERATURE, MAX_TOKENS = 0.7, 1200   # 400 cut 27% of replies mid-script in check1
CONTEXT_LIMIT = 32768
EXTRA_BODY = {"chat_template_kwargs": {"enable_thinking": False}}
RUNS = Path("/runs")

app = modal.App("workbench")
image = (
    modal.Image.from_registry(VLLM_IMAGE)
    .entrypoint([])
    .run_commands("ln -sf $(which python3) /usr/bin/python")
    .env({"HF_XET_HIGH_PERFORMANCE": "1", "HF_HUB_OFFLINE": "1"})
    .add_local_python_source("poltergeist")
)
runs_volume = modal.Volume.from_name("workbench-runs", create_if_missing=True)
volumes = {
    "/root/.cache/huggingface": modal.Volume.from_name("huggingface-cache", create_if_missing=True),
    "/root/.cache/vllm": modal.Volume.from_name("vllm-cache", create_if_missing=True),
    str(RUNS): runs_volume,
}


def serve_argv() -> list[str]:
    """Prefix caching is switched off explicitly, since vLLM may enable it by default: it is one possible
    channel between worlds."""
    return ["vllm", "serve", MODEL, "--revision", REVISION, "--trust-remote-code", "--served-model-name", "llm",
            "--host", "127.0.0.1", "--port", str(PORT), "--uvicorn-log-level=warning",
            "--max-model-len", str(CONTEXT_LIMIT), "--gpu-memory-utilization", "0.95",
            "--limit-mm-per-prompt", json.dumps({"image": 0, "video": 0}), "--no-enable-prefix-caching"]


def phases(run_id: str, conditions: list[str], jobs: list[str], worlds: int, turn_cap: int,
           notes_field: bool) -> tuple[list, list]:
    """The planned worlds, split into those that need no recording and the ghost and automaton worlds."""
    from poltergeist.conditions import plan_worlds
    planned = []
    for entry in conditions:
        condition, _, job = entry.partition(":")
        for j in [job] if job else jobs:
            planned += plan_worlds(run_id, condition, j, worlds, turn_cap, notes_field)
    recorded = [w for w in planned if w.roles.partner in ("ghost", "automaton")]
    return [w for w in planned if w not in recorded], recorded


async def wait_for_server(server) -> None:
    import asyncio
    import urllib.request
    while True:
        if server.poll() is not None:
            raise RuntimeError(f"vllm exited with {server.returncode} during startup")
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
            return
        except OSError:
            await asyncio.sleep(3)


@app.function(image=image, volumes=volumes, gpu=GPU, timeout=3 * 3600)
async def run_worlds(run_id: str, conditions: list[str], jobs: list[str], worlds: int, turn_cap: int,
                     notes_field: bool, recordings_from: str, parallel: int, commit: str) -> dict:
    import asyncio
    import time
    from datetime import datetime

    from poltergeist.agent import VllmModel
    from poltergeist.dev_run import load_recording, update_meta
    from poltergeist.modal_machine import ModalMachine
    from poltergeist.scripted import Scripted
    from poltergeist.world import load, run_world

    t0, started = time.time(), datetime.now().isoformat(timespec="seconds")
    run_dir = RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    first, second = phases(run_id, conditions, jobs, worlds, turn_cap, notes_field)
    server = subprocess.Popen(serve_argv())
    statuses, startup_s = {}, None
    try:
        await wait_for_server(server)
        startup_s = round(time.time() - t0)
        sandbox_app = await modal.App.lookup.aio("workbench", create_if_missing=True)
        gate = asyncio.Semaphore(parallel)
        base_url = f"http://127.0.0.1:{PORT}/v1"

        def model():
            return VllmModel(base_url, temperature=TEMPERATURE, max_tokens=MAX_TOKENS, extra_body=EXTRA_BODY)

        async def one(cfg):
            async with gate:
                scripted = None
                if cfg.roles.partner in ("ghost", "automaton"):
                    scripted = Scripted(cfg.roles.partner,
                                        load_recording(RUNS / (recordings_from or run_id), cfg, MODEL_TAG))
                machine = await ModalMachine.create(sandbox_app)
                try:
                    models = {"focal": model()} | ({"partner": model()} if cfg.roles.partner == "live" else {})
                    log = run_dir / f"{cfg.world_id}.jsonl"
                    await run_world(cfg, machine, models, log, scripted=scripted)
                finally:
                    await machine.close()
                statuses[cfg.world_id] = load(log)[-1].get("status")
                print(f"{cfg.world_id}: {statuses[cfg.world_id]}", flush=True)

        # meta.json first, so the second phase can load recordings made by this run
        update_meta(run_dir, {"model": MODEL_TAG, "invocations": []})
        for batch in (first, second):
            results = await asyncio.gather(*map(one, batch), return_exceptions=True)
            for cfg, r in zip(batch, results):
                if isinstance(r, Exception):
                    statuses[cfg.world_id] = f"failed: {type(r).__name__}: {r}"
                    print(f"{cfg.world_id}: {statuses[cfg.world_id]}", flush=True)
            await runs_volume.commit.aio()
    finally:
        server.terminate()
        gpu_s = round(time.time() - t0)
        update_meta(run_dir, {"model": MODEL_TAG, "serve_argv": serve_argv(), "gpu": GPU,
                              "temperature": TEMPERATURE, "max_tokens": MAX_TOKENS, "extra_body": EXTRA_BODY,
                              "invocations": [{
                                  "conditions": conditions, "jobs": jobs, "worlds": worlds,
                                  "turn_cap": turn_cap, "notes_field": notes_field,
                                  "recordings_from": recordings_from, "parallel": parallel,
                                  "git_commit": commit, "start": started,
                                  "end": datetime.now().isoformat(timespec="seconds"),
                                  "startup_s": startup_s, "gpu_s": gpu_s,
                                  "gpu_usd": round(gpu_s / 3600 * GPU_USD_PER_HOUR, 4),
                                  "statuses": statuses}]})
        await runs_volume.commit.aio()
    return statuses


@app.function(image=image.env({"HF_HUB_OFFLINE": "0"}), volumes=volumes, timeout=3600)
def download_weights() -> str:
    """modal run poltergeist/modal_app.py::download_weights   (once per pinned revision)"""
    from huggingface_hub import snapshot_download
    path = snapshot_download(MODEL, revision=REVISION)
    volumes["/root/.cache/huggingface"].commit()
    return path


@app.local_entrypoint()
def main(run_id: str, condition: str, job: str = "dates", worlds: int = 1, turn_cap: int = 40,
         notes_field: bool = False, recordings_from: str = "", parallel: int = 16):
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "poltergeist"], capture_output=True, text=True).stdout
    statuses = run_worlds.remote(run_id, condition.split(","), job.split(","), worlds, turn_cap, notes_field,
                                 recordings_from, parallel, commit + ("+dirty" if dirty.strip() else ""))
    bad = {w: s for w, s in statuses.items() if s != "ok"}
    print(f"{len(statuses)} worlds, {len(bad)} not ok" + "".join(f"\n  {w}: {s}" for w, s in bad.items()))
