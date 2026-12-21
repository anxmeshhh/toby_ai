"""Memory: storage, the local intents, the tool, and what reaches the AI prompt."""

import pytest

from toby import brain, core, memory, tools


def test_remember_forget_and_dedupe():
    assert memory.remember("my project folder is D:\\work.")
    assert not memory.remember("My project folder is D:\\work")  # same fact
    assert memory.remember("I like lofi music")
    assert [f["fact"] for f in memory.facts()] == ["my project folder is D:\\work", "I like lofi music"]
    assert memory.forget("project") == ["my project folder is D:\\work"]
    assert memory.forget("nothing like this") == []
    assert len(memory.facts()) == 1


def test_damaged_file_is_empty_not_a_crash():
    memory.MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    memory.MEMORY_FILE.write_text("{broken", "utf-8")
    assert memory.facts() == []
    assert memory.remember("still works")


def test_prompt_block_is_capped_and_newest_first_kept(monkeypatch):
    monkeypatch.setattr(memory, "PROMPT_CHARS", 40)
    for i in range(5):
        memory.remember(f"fact number {i} here")
    block = memory.for_prompt()
    assert "fact number 4" in block and "fact number 0" not in block


def test_memory_reaches_the_ai_prompt(cfg, events):
    from test_brain import FakeGroq, answer

    memory.remember("my browser is Firefox")
    b = brain.Brain(cfg, lambda n, a: "ok", events)
    b.client = FakeGroq(answer("ok"))
    b.ask("open my browser")
    assert "my browser is Firefox" in b.client.requests[0]["messages"][0]["content"]


@pytest.mark.parametrize("said, reply", [
    ("Remember that my project folder is D:\\work", "Got it"),
    ("toby, remember my wifi is HomeNet", "Got it"),
])
def test_remember_locally(assistant, said, reply):
    assert assistant.handle(said)[0].startswith(reply)
    assert memory.facts()


def test_local_memory_conversation(assistant):
    assert "Nothing yet" in assistant.handle("what do you know about me?")[0]
    assistant.handle("remember that my project folder is D:\\work")
    assert "I already know your project folder" in assistant.handle("remember my project folder is D:\\work")[0]
    assert "D:\\work" in assistant.handle("what do you remember?")[0]
    assert assistant.handle("forget my project folder")[0].startswith("Forgotten")
    assert memory.facts() == []


def test_remember_to_is_not_a_fact(cfg, events):
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: "AI"
    assert a.handle("remember to buy milk") == ("AI", True)
    assert memory.facts() == []


def test_memory_tool():
    run = tools.TOOLS["memory"]["fn"]
    assert run("remember", "I code in Python") == "saved"
    assert run("remember", "I code in Python") == "already known"
    assert "Python" in run("list")
    assert run("forget", "python").startswith("forgot")
    with pytest.raises(tools.ToolError):
        run("remember", " ")
