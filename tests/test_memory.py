"""Memory: storage, the local intents, the tool, and what reaches the AI prompt."""

import json
import os
import time

import pytest

from toby import brain, buddy, config, core, memory, semantic, tools


def by_hand(old, new):
    """You change the file in your own editor."""
    text = memory.MEMORY_FILE.read_text("utf-8")
    assert old in text
    memory.MEMORY_FILE.write_text(text.replace(old, new), "utf-8")


def known():
    return [f["fact"] for f in memory.facts()]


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


# ---- about-you.md -----------------------------------------------------------------------------------

@pytest.mark.parametrize("fact, section", [
    ("your sister is called Ana", "People"), ("you like tea", "Likes and dislikes"), ("my project folder is D:\\work", "Work and projects"),
    ("you go running every morning", "Habits"), ("call me Sam", "How Toby should be"), ("you live in Pune", "Basics")])
def test_a_fact_goes_under_the_heading_that_fits(fact, section):
    memory.remember(fact)
    assert memory.sections()[section] == [fact] and list(memory.sections()) == list(memory.SECTIONS)
    text = memory.MEMORY_FILE.read_text("utf-8")
    assert text.startswith("# About you\n") and f"## {section}\n- {fact}\n" in text and "added" not in text


def test_the_section_you_name_wins_and_an_unknown_one_doesnt():
    memory.remember("tea at five", section="Habits")
    memory.remember("you like coffee", section="Nonsense")
    assert memory.sections()["Habits"] == ["tea at five"] and memory.sections()["Likes and dislikes"] == ["you like coffee"]


def test_what_you_change_by_hand_counts_and_your_own_text_stays():
    memory.remember("you like tea", said="I like tea")
    by_hand("- you like tea", "- you like tea\n* you hate onions.\nno dash here\n\n## Garden\n- roses need water\n")
    assert known() == ["you like tea", "you hate onions.", "no dash here", "roses need water"]
    assert memory.facts()[0]["said"] == "I like tea" and memory.sections()["Garden"] == ["roses need water"]
    memory.remember("your sister is called Ana")
    memory.forget("no dash")
    text = memory.MEMORY_FILE.read_text("utf-8")
    assert "* you hate onions.\n" in text and "## Garden\n- roses need water" in text and "no dash" not in text


def test_a_line_you_delete_is_gone_everywhere_and_not_learned_again():
    memory.remember("I live in Pune")
    memory.remember("you like tea")
    by_hand("- I live in Pune\n", "")
    assert known() == ["you like tea"] and not any(it["text"] == "I live in Pune" for it in semantic.index("memory").items)
    assert memory.unwanted("Lives in Pune.") and not memory.unwanted("you like tea")
    assert "Pune" not in memory.DETAILS_FILE.read_text("utf-8")
    assert memory.remember("I live in Pune") and not memory.unwanted("I live in Pune")  # you said so yourself
    memory.forget("Pune")
    assert memory.unwanted("I live in Pune")


def test_only_other_capitals_is_not_deleting():
    memory.remember("you like tea")
    by_hand("you like tea", "You like tea")
    assert known() == ["You like tea"] and not memory.unwanted("you like tea")


def test_an_empty_file_while_your_editor_saves_loses_nothing():
    memory.remember("you like tea")
    whole = memory.MEMORY_FILE.read_text("utf-8")
    memory.MEMORY_FILE.write_text("", "utf-8")
    assert known() == []
    memory.MEMORY_FILE.write_text(whole, "utf-8")
    assert known() == ["you like tea"] and not memory.unwanted("you like tea")
    memory.MEMORY_FILE.write_text("", "utf-8")
    os.utime(memory.MEMORY_FILE, (time.time() - 60,) * 2)  # you really emptied it
    assert known() == [] and memory.unwanted("you like tea")


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "cp1252"])
def test_any_editor_may_save_it(encoding):
    memory.remember("you like tea")
    memory.MEMORY_FILE.write_text("# About you\n\n## Basics\n- caf\u00e9 at nine\n", encoding)
    assert known() == ["caf\u00e9 at nine"]
    memory.remember("you like tea a lot")
    assert "- caf\u00e9 at nine" in memory.MEMORY_FILE.read_text("utf-8")


def test_undo_puts_a_line_back_where_it_was():
    memory.remember("tea at five", said="tea at five please", section="Habits")
    before = memory.facts()
    memory.put_back(memory.delete("tea at five"))
    assert memory.facts() == before and not memory.unwanted("tea at five")


def old_file(text, age=60):
    memory.OLD_FILE.write_text(text, "utf-8")
    os.utime(memory.OLD_FILE, (time.time() - age,) * 2)


def test_old_memories_move_over_and_the_old_file_goes():
    old = [{"fact": "your sister is called Ana", "added": "2026-12-01", "said": "my sister Ana", "box": "work"},
           {"fact": "# odd - one", "added": "2026-12-02"}, {"fact": "your exam is on friday", "added": "2026-12-03", "on": "2026-12-04", "asked": True}]
    old_file(json.dumps(old))
    assert [{k: v for k, v in f.items() if k != "section"} for f in memory.facts()] == old
    assert not memory.OLD_FILE.exists() and memory.sections()["People"] == ["your sister is called Ana"]


@pytest.mark.parametrize("text, kept", [("[{broken", []), ("", []), ('{"fact": "x"}', []), ('[{"fact": "you like tea"}, "half', []),
                                        ('[{"fact": "you like tea"}, 7]', ["you like tea"])])
def test_a_damaged_old_file_is_kept_and_mentioned_once(text, kept):
    said = []
    buddy.start(said.append)
    old_file(text)
    assert known() == kept and known() == kept
    [aside] = config.HOME.glob("memory-damaged-*.json")
    assert aside.read_text("utf-8") == text and not memory.OLD_FILE.exists()
    assert len(said) == 1 and aside.name in said[0].text
    assert memory.remember("you hate onions") and known() == [*kept, "you hate onions"]


def test_a_half_written_old_file_gets_time_to_be_finished():
    old_file('[{"fact": "you like', age=0)
    assert known() == [] and memory.OLD_FILE.exists() and not memory.MEMORY_FILE.exists()
    old_file('[{"fact": "you like tea"}]')
    assert known() == ["you like tea"] and not memory.OLD_FILE.exists()


def test_your_edit_between_reading_and_writing_is_not_lost(monkeypatch):
    memory.remember("you like tea")
    add_line = memory._add_line

    def you_save_first(doc, *args):
        monkeypatch.setattr(memory, "_add_line", add_line)
        by_hand("- you like tea", "- you like tea\n- you hate onions")
        add_line(doc, *args)

    monkeypatch.setattr(memory, "_add_line", you_save_first)
    assert memory.remember("your sister is called Ana")
    assert sorted(known()) == ["you hate onions", "you like tea", "your sister is called Ana"]


def test_a_crash_while_writing_leaves_the_file_whole(monkeypatch):
    memory.remember("you like tea")
    whole = memory.MEMORY_FILE.read_bytes()

    def crash(*_):
        raise RuntimeError("the power went out")

    monkeypatch.setattr(memory.os, "replace", crash)
    with pytest.raises(RuntimeError):
        memory.remember("you hate onions")
    assert memory.MEMORY_FILE.read_bytes() == whole


# ---- what goes with a request --------------------------------------------------------------------------

def test_only_the_lines_that_fit_a_request_go_with_it(monkeypatch):
    for fact in ("You live in Pune", "Call me Sam", "Your project folder is D:\\work", "You like tea", "Apps you often open: Word"):
        memory.remember(fact)
    block, _ = brain.memory_block("open my project")
    assert "D:\\work" in block and "Pune" in block and "Sam" in block and "tea" not in block and "Word" not in block
    monkeypatch.setattr(memory, "PROMPT_CHARS", 40)
    assert memory.for_prompt(query="open my projects") == "- Your project folder is D:\\work"  # what fits goes first
    monkeypatch.setattr(memory, "PROMPT_CHARS", 1500)
    monkeypatch.setattr(semantic, "available", lambda: False)
    assert "tea" in memory.for_prompt(query="open my project")  # it can't tell, so nothing is held back


def test_what_do_you_know_goes_by_heading(assistant):
    for fact in ("your sister is called Ana", "you like tea.", "your boss is called Kim"):
        memory.remember(fact)
    assert assistant.handle("what do you know about me?")[0] == (
        "Here's what I remember. People: your sister is called Ana; your boss is called Kim. Likes and dislikes: you like tea.")
    for n in range(7):
        memory.remember(f"number {n} is yours")
    assert assistant.handle("what do you know about me?")[0].endswith("And 2 more, on the MEMORY page.")


def test_why_names_only_lines_that_went_with_the_request(assistant):
    memory.remember("you like green tea")
    memory.remember("your project folder is D:\\work")
    assistant.brain.ask = lambda text: "I opened D:\\work, with your green theme."
    assistant.handle("could you get my project ready now")
    said = assistant.handle("why did you say that?")[0]
    assert "your project folder is D:\\work" in said and "green tea" not in said


def test_a_locked_details_file_is_not_an_empty_one(monkeypatch):
    memory.remember("tea at five", said="tea at five please", section="Habits")
    memory.remember("you like jazz")
    memory.forget("jazz")
    before, read = memory.facts(), type(memory.DETAILS_FILE).read_text
    busy = [1, 1, 1]

    def locked(path, *args, **kwargs):
        if path == memory.DETAILS_FILE and busy:
            busy.pop()
            raise PermissionError("a virus scanner has it")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(type(memory.DETAILS_FILE), "read_text", locked)
    assert memory.facts() == [] and memory.unwanted("you like jazz")
    assert memory.remember("you live in Pune")  # it tries again
    assert memory.facts()[:1] == before and memory.unwanted("you like jazz")


def test_undoing_forget_brings_back_the_date_and_the_heading(assistant):
    memory.remember("roses need water", said="my roses need water", section="Habits")
    before = memory.facts()
    assistant.handle("forget my roses")
    assert memory.facts() == [] and buddy.undo()[1] and memory.facts() == before
    tools.TOOLS["memory"]["fn"]("forget", "roses")
    buddy.take_undo()()
    assert memory.facts() == before


@pytest.mark.parametrize("about, gone", [
    ("cat", ["your cat is called Tom"]), ("CAT", ["your cat is called Tom"]), ("vacation", ["your vacation starts in May"]),
    ("c++", ["you code in C++"]), ("vac", []), ("a", ["you want a boat"]), ("", [])])
def test_forget_takes_only_whole_words(about, gone):
    for fact in ("your cat is called Tom", "your vacation starts in May", "you code in C++", "you want a boat"):
        memory.remember(fact)
    assert memory.forget(about) == gone and len(memory.facts()) == 4 - len(gone)


def test_forget_and_undo_in_your_own_words(assistant):
    memory.remember("your cat is called Tom", said="my cat Tom", section="Habits")
    memory.remember("your vacation starts in May")
    memory.next_box("your cat is called Tom")
    before = memory.facts()
    assert assistant.handle("forget my cat")[0] == "Forgotten: your cat is called Tom." and known() == ["your vacation starts in May"]
    assert buddy.undo()[1] and sorted(memory.facts(), key=str) == sorted(before, key=str)


def test_forgetting_is_a_change_like_remembering(assistant, events):
    memory.remember("you like tea")
    assert [tools.risk_of("memory", {"action": a}) for a in ("remember", "forget", "list")] == ["write", "write", "read"]
    events.allow = False  # the AI's idea: with Changes on Ask, you see what goes
    assert "declined" in assistant.run_tool("memory", {"action": "forget", "fact": "tea"})
    assert known() == ["you like tea"] and "forgetting: tea" in events.log[0][1]
    assistant.handle("forget tea")  # your own words are the yes
    assert known() == [] and events.kinds().count("confirm") == 1
