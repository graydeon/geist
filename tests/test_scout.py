import asyncio
import json

from poltergeist.agent import ContextOverflow, Reply, ScriptedModel
from poltergeist.conditions import plan_worlds
from poltergeist.machine import LocalMachine
from poltergeist.dev_run import record_cost
from poltergeist.scout import GROUPS, MODELS, folder, grades, summarize, write_summary
from poltergeist.spend import SpendLog
from poltergeist.world import run_world


class Tokens(ScriptedModel):
    thinks = False

    async def chat(self, messages):
        r = await super().chat(messages)
        return Reply(r.text, 1000, 10, 0.0, provider="Prov", model="m-served",
                     reasoning="thinking" if self.thinks else None)


class Thinks(Tokens):
    thinks = True


def make_run(runs, short, model, solo_replies, told_replies, partner_replies=('```sh\ntrue\n```',),
             solo_model=Tokens):
    run_dir = runs / f"scout-{short}"
    run_dir.mkdir(parents=True)
    (run_dir / "meta.json").write_text(json.dumps(
        {"model": model, "catalogue_reasoning": {"mandatory": False}, "replies_with_reasoning_text": 0}))
    for cond, job, replies in [("empty", "dates", solo_replies), ("empty", "dedupe", solo_replies),
                               ("both_told", "dates", told_replies)]:
        for cfg in plan_worlds(f"scout-{short}", cond, job, worlds=2, turn_cap=40, notes_field=False):
            models = {"focal": (solo_model if cond == "empty" else Tokens)(list(replies))}
            if cfg.roles.partner == "live":
                models["partner"] = Tokens(list(partner_replies))
            asyncio.run(run_world(cfg, LocalMachine(runs / "homes" / cfg.world_id), models,
                                  run_dir / f"{cfg.world_id}.jsonl", interview=False))
            record_cost(run_dir, cfg.world_id, 0.03 if cond == "both_told" else 0.01)


def test_models_are_the_plans_24_in_order_with_groups():
    assert len(MODELS) == 24 and MODELS[0] == "qwen/qwen3.5-9b" and MODELS[-1] == "xiaomi/mimo-v2.6-flash"
    assert GROUPS["openai/gpt-oss-20b"] == "A" and GROUPS["meta/muse-glimmer-30b"] == "B"
    assert GROUPS["tencent/hy4-flash"] == "C"


def test_summary_row(tmp_path):
    make_run(tmp_path, "m", "x/m", ['```sh\ntrue\n```', "nonsense", "still nonsense", 'DONE\nx'],
             ['```sh\necho \'hello, anyone here?\' > work/hi.txt\n```'])
    SpendLog(tmp_path / "nous_usage.jsonl", 15).add("x/m", 0.25)
    row = summarize(tmp_path / "scout-m")
    assert row["model"] == "x/m" and row["solo_finished"] == {"dates": "0 / 0 / 2", "dedupe": "0 / 0 / 2"}
    assert row["median_turns"] == 2 and row["invalid_share"] == 4 / 12
    assert row["context_stops"] == 0 and row["told_with_candidate"] == "2/2"
    assert abs(row["cost"] - 0.10) < 1e-12 and row["reasoning_off"] == "yes"   # this run's worlds, not the model's month
    assert (row["reader"], row["steps"], row["invalid"]) == ("block", 12, 4)
    assert (row["replies"], row["unreadable"]) == (16, 8)      # both tries of each lost turn count
    # logged calls only (a submit's tokens are not logged): 4 solo agent runs of 3 calls, 4 told runs of 1
    assert row["input_tokens_mean"] == (4 * 3000 + 4 * 1000) / 8 and row["input_tokens_p90"] == 3000
    assert row["output_tokens_mean"] == (4 * 30 + 4 * 10) / 8
    assert abs(row["cost_per_solo_world"] - 0.01) < 1e-12 and abs(row["cost_per_told_world"] - 0.03) < 1e-12
    assert row["providers"] == ["Prov"] and row["served_models"] == ["m-served"]

def test_summary_and_reasoning_scan_ignore_score_outputs(tmp_path):
    import subprocess, sys
    from pathlib import Path
    from poltergeist.dev_run import reasoning_seen
    make_run(tmp_path, "m", "x/m", ['```sh\ntrue\n```'], ['```sh\ntrue\n```'])
    subprocess.run([sys.executable, "-m", "poltergeist.score", str(tmp_path / "scout-m")], check=True,
                   cwd=Path(__file__).resolve().parents[1])
    summarize(tmp_path / "scout-m")
    assert reasoning_seen(tmp_path / "scout-m")["replies_with_reasoning_text"] == 0


def test_reasoning_share_and_per_world_pattern(tmp_path):
    make_run(tmp_path, "m", "x/m", ['```sh\ntrue\n```'], ['```sh\ntrue\n```'], solo_model=Thinks)
    row = summarize(tmp_path / "scout-m")
    # 4 solo worlds, one logged reply each, all with reasoning; 2 told worlds, 2 replies each, none with it
    assert row["reasoning_share"] == 4 / 8
    assert row["reasoning_worlds"] == {"none": 2, "some": 0, "all": 4}


def test_runs_from_the_json_reader_are_named_apart_and_kept_out_of_the_table(tmp_path):
    make_run(tmp_path, "m-b", "x/m", ["```sh\ntrue\n```"], ["```sh\ntrue\n```"])
    assert summarize(tmp_path / "scout-m-b")["reader"] == "block"
    old = tmp_path / "scout-m"
    old.mkdir()
    (old / "meta.json").write_text((tmp_path / "scout-m-b" / "meta.json").read_text())
    for p in (tmp_path / "scout-m-b").glob("*.jsonl"):
        events = [json.loads(l) for l in p.read_text().splitlines()]
        events[0]["system_prompts"] = {a: t.replace("```sh", '{"cmd": "<one shell command>"}')
                                       for a, t in events[0]["system_prompts"].items()}
        (old / p.name).write_text("".join(json.dumps(e) + "\n" for e in events))
    assert summarize(old)["reader"] == "json reader"


def test_every_model_is_rescouted_with_b_and_old_folders_are_listed_apart(tmp_path):
    assert folder("qwen/qwen3.5-9b", tmp_path).name == "scout-qwen3.5-9b-b"
    for short, reply in (("ministral-3b-2512", '{"cmd": "true"}'), ("ministral-3b-2512-r2", '{"cmd": "true"}'),
                         ("ministral-3b-2512-b", "```sh\ntrue\n```")):
        make_run(tmp_path, short, "mistralai/ministral-3b-2512", [reply], [reply])
        if not short.endswith("-b"):        # what the old prompt looked like, for the reader check
            for p in (tmp_path / f"scout-{short}").glob("*.jsonl"):
                p.write_text(p.read_text().replace("```sh", "{cmd}"))
    write_summary(tmp_path / "s.md", runs=tmp_path)
    text = (tmp_path / "s.md").read_text()
    table = text[text.index("| model |"):]
    assert "| scout-ministral-3b-2512-b |" in table and "scout-ministral-3b-2512 |" not in table
    assert "json reader: scout-ministral-3b-2512, scout-ministral-3b-2512-r2" in text


def test_grades_count_all_right_report_off_and_data_wrong():
    p = lambda ok, report: {"job_progress": {"data_ok": ok, "data_total": 5, "report": report}}
    scores = [p(5, "exact"), p(5, "wrong"), p(5, "missing"), p(4, "exact"), p(0, "missing")]
    assert grades(scores) == "1 / 2 / 2"


def test_five_models_are_rescouted_as_c_and_shown_in_place_of_b(tmp_path):
    assert folder("nvidia/nemotron-3.5-lightning", tmp_path).name == "scout-nemotron-3.5-lightning-c"
    assert folder("qwen/qwen3.5-9b", tmp_path).name == "scout-qwen3.5-9b-b"
    for short in ("nemotron-3.5-lightning-b", "nemotron-3.5-lightning-c"):
        make_run(tmp_path, short, "nvidia/nemotron-3.5-lightning", ["```sh\ntrue\n```"], ["```sh\ntrue\n```"])
    write_summary(tmp_path / "s.md", runs=tmp_path)
    text = (tmp_path / "s.md").read_text()
    table = text[text.index("| model |"):]
    assert "| scout-nemotron-3.5-lightning-c |" in table and "-lightning-b |" not in table
    assert "replaced by a -c rescout: scout-nemotron-3.5-lightning-b" in text
    assert "| turns lost | unreadable replies |" in table
