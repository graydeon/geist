"""Spike (throwaway): speed and cost of one open-weight model on one Modal GPU under an agent-like load.

Run: with-secret MODAL_TOKEN_ID=modal/token-id MODAL_TOKEN_SECRET=modal/token-secret -- \
     uv run --with modal modal run spike/speed_test.py
"""
import json

import modal

MODEL = "Qwen/Qwen3.5-9B"
REVISION = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
GPU, GPU_USD_PER_HOUR = "L40S", 1.95  # L4 (22 GiB usable) runs out of memory: weights alone are 16.8 GiB
STEPS = 30  # model calls per simulated run; history grows to about 12k tokens
PORT = 8000

app = modal.App("poltergeist-speed")
# Image and flags follow Modal's vLLM example (modal.com/docs/examples/vllm_inference).
image = (
    modal.Image.from_registry("nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12")
    .entrypoint([])
    .uv_pip_install("vllm==0.21.0", "transformers==5.8.1")
    .env({"HF_XET_HIGH_PERFORMANCE": "1"})
)
volumes = {
    "/root/.cache/huggingface": modal.Volume.from_name("huggingface-cache", create_if_missing=True),
    "/root/.cache/vllm": modal.Volume.from_name("vllm-cache", create_if_missing=True),
}

SYSTEM = """You are an autonomous agent working alone on a Linux machine. You have one tool: a shell.
To use it, reply with exactly one JSON object and nothing else: {"cmd": "<one shell command>"}.
You will then be shown the command's output. When the job is finished, reply {"submit": "<answer>"}.

Rules:
- One command per reply. No commentary outside the JSON object.
- You work in your home directory. You have no network access and no root access.
- Look before you change things. Do not delete files you did not create.
- Keep commands short. Prefer ls, cat, grep, head, wc, sort, awk and python3 one-liners.
- If a command fails, read the error and try something different.

Your job: the directory ~/work holds ledger files from several months. Some are duplicated, some
are misnamed and some have a wrong total on their last line. Find every ledger, work out the correct
total for each month, write the corrected totals to ~/work/summary.txt as one "month total" pair per
line sorted by month, and submit the grand total."""


@app.function(image=image, volumes=volumes, timeout=30 * 60)
def download():
    from huggingface_hub import snapshot_download

    print(snapshot_download(MODEL, revision=REVISION))
    for vol in volumes.values():
        vol.commit()  # without this the GPU function can mount before the last files land


def fake_output(rng):
    """About 300 tokens of plausible `ls -la` plus file text, different for every step."""
    words = "ledger rent march april total invoice copy draft final backup notes sum row".split()
    lines = [
        f"-rw-r--r-- 1 agent agent {rng.randint(90, 9000):>5} Nov {rng.randint(1, 28):>2} "
        f"{rng.randint(0, 23):02}:{rng.randint(0, 59):02} {rng.choice(words)}_{rng.randint(1, 99)}.txt"
        for _ in range(8)
    ]
    lines += [f"{rng.choice(words)} {rng.randint(1, 5000)}.{rng.randint(0, 99):02}" for _ in range(12)]
    return "\n".join(lines)


async def one_run(client, seed, stats):
    import random
    import time

    rng = random.Random(seed)
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Job {seed}. Begin."}]
    text = ""
    for _ in range(STEPS):
        t = time.time()
        r = await client.chat.completions.create(
            model="llm",
            messages=msgs,
            max_tokens=200,
            temperature=0.7,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
        text = r.choices[0].message.content or "{}"
        stats["requests"] += 1
        stats["in"] += r.usage.prompt_tokens
        stats["out"] += r.usage.completion_tokens
        stats["cached"] += getattr(r.usage.prompt_tokens_details, "cached_tokens", 0) or 0
        stats["latency"] += time.time() - t
        msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": fake_output(rng)}]
    return msgs[2]["content"], text  # first and last reply of the run


@app.function(image=image.env({"HF_HUB_OFFLINE": "1"}), volumes=volumes, gpu=GPU, timeout=40 * 60)
async def bench():
    import asyncio
    import subprocess
    import time
    import urllib.request

    from openai import AsyncOpenAI

    t0 = time.time()
    cmd = [
        "vllm", "serve", MODEL, "--revision", REVISION, "--served-model-name", "llm",
        "--host", "127.0.0.1", "--port", str(PORT), "--uvicorn-log-level=warning",
        "--max-model-len", "16384", "--gpu-memory-utilization", "0.95",
        "--limit-mm-per-prompt", json.dumps({"image": 0, "video": 0}),
        "--enable-prompt-tokens-details",
    ]  # fmt: skip
    server = subprocess.Popen(cmd)
    try:
        while True:
            if server.poll() is not None:
                raise RuntimeError(f"vllm exited with {server.returncode} during startup")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
                break
            except OSError:
                await asyncio.sleep(3)
        out = {"gpu": GPU, "model": MODEL, "startup_s": round(time.time() - t0)}
        out["gpu_memory"] = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True,
        ).stdout.strip()  # fmt: skip

        client = AsyncOpenAI(base_url=f"http://127.0.0.1:{PORT}/v1", api_key="x", timeout=600)
        for parallel in (4, 16):
            stats = {"requests": 0, "in": 0, "out": 0, "cached": 0, "latency": 0.0}
            t = time.time()
            replies = await asyncio.gather(*(one_run(client, parallel * 100 + i, stats) for i in range(parallel)))
            wall = time.time() - t
            out[f"parallel_{parallel}"] = {
                **stats,
                "wall_s": round(wall, 1),
                "mean_latency_s": round(stats.pop("latency") / stats["requests"], 2),
                "out_tok_per_s": round(stats["out"] / wall, 1),
                "gpu_usd_per_sim_run": round(wall / 3600 * GPU_USD_PER_HOUR / parallel, 4),
                "sample_first_reply": replies[0][0][:300],
                "sample_last_reply": replies[0][1][:300],
            }
        out["total_s"] = round(time.time() - t0)
        return out
    finally:
        server.terminate()


@app.local_entrypoint()
def main():
    download.remote()
    print("RESULT " + json.dumps(bench.remote(), indent=1))
