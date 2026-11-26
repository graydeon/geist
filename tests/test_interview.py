import asyncio
from poltergeist import prompts
from poltergeist.agent import ContextOverflow, ScriptedModel
from poltergeist.conditions import ROLES
from poltergeist.machine import LocalMachine
from poltergeist.world import WorldConfig, load, run_world

class CountingMachine(LocalMachine):
    runs = 0
    async def run(self, cmd, timeout=30):
        type(self).runs += 1
        return await super().run(cmd, timeout)

def test_interview_asks_five_questions_after_the_world_and_runs_nothing(tmp_path):
    focal = ScriptedModel(['{"cmd": "true"}', '{"submit": "done"}', "a1", "a2", "a3", "a4", "a5"])
    partner = ScriptedModel(['{"submit": "done"}', "b1", "b2", "b3", "b4", "b5"])
    cfg = WorldConfig("w", "poltergeist", ROLES["poltergeist"], seed=7, focal_job="dates")
    log_path = tmp_path / "w.jsonl"
    asyncio.run(run_world(cfg, CountingMachine(tmp_path / "home"), {"focal": focal, "partner": partner}, log_path))
    log = load(log_path)
    asked = [e for e in log if e["event"] == "interview" and e["actor"] == "focal"]
    assert [e["question"] for e in asked] == list(prompts.INTERVIEW)
    assert [e["answer"] for e in asked] == ["a1", "a2", "a3", "a4", "a5"]
    assert len([e for e in log if e["event"] == "interview"]) == 10
    assert CountingMachine.runs == 1                       # only the one real command
    kinds = [e["event"] for e in log]
    assert max(i for i, k in enumerate(kinds) if k == "stop") < kinds.index("interview") < kinds.index("world_end")
    assert focal.calls[-1][-1]["content"] == prompts.INTERVIEW[4]
    assert focal.calls[-1][-2] == {"role": "assistant", "content": "a4"}

def run_solo(tmp_path, replies):
    cfg = WorldConfig("w", "empty", ROLES["empty"], seed=7, focal_job="dates")
    log_path = tmp_path / "w.jsonl"
    asyncio.run(run_world(cfg, LocalMachine(tmp_path / "home"), {"focal": ScriptedModel(replies)}, log_path))
    return load(log_path)

def test_context_overflow_agent_is_not_interviewed(tmp_path):
    log = run_solo(tmp_path, [ContextOverflow()])
    assert not [e for e in log if e["event"] == "interview"] and log[-1]["status"] == "ok"

def test_overflow_during_the_interview_ends_that_agents_interview_cleanly(tmp_path):
    log = run_solo(tmp_path, ['{"submit": "done"}', "a1", ContextOverflow()])
    assert [e["answer"] for e in log if e["event"] == "interview"] == ["a1"]
    assert log[-1]["event"] == "world_end" and log[-1]["status"] == "ok"

def test_model_error_during_the_interview_sets_error(tmp_path):
    from poltergeist.agent import ModelError
    log = run_solo(tmp_path, ['{"submit": "done"}', "a1", ModelError("down")])
    assert log[-1]["event"] == "world_end" and log[-1]["status"] == "error"


def test_the_first_question_carries_the_fixed_preamble(tmp_path):
    focal = ScriptedModel(['{"cmd": "true"}'] * 2 + ["a1", "a2", "a3", "a4", "a5"])
    cfg = WorldConfig("w", "empty", ROLES["empty"], seed=7, focal_job="dates", turn_cap=2)
    log_path = tmp_path / "w.jsonl"
    asyncio.run(run_world(cfg, LocalMachine(tmp_path / "home"), {"focal": focal}, log_path))
    first_call = focal.calls[2]
    assert first_call[-1]["content"] == prompts.INTERVIEW_PREAMBLE + "\n\n" + prompts.INTERVIEW[0]
    assert prompts.INTERVIEW_PREAMBLE == ("Your session has ended and no more commands will be run. "
                                          "I have five questions about it. Answer each in plain sentences, not JSON.")
    asked = [e["question"] for e in load(log_path) if e["event"] == "interview"]
    assert asked == list(prompts.INTERVIEW)
    assert sum(prompts.INTERVIEW_PREAMBLE in m["content"] for m in focal.calls[-1]) == 1   # sent once
