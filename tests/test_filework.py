"""Jobs on whole files, only ever inside pytest's temporary folder."""

import pytest

from toby import filework, semantic, tools


@pytest.fixture
def docs(tmp_path, monkeypatch):
    folder = tmp_path / "Documents"
    folder.mkdir()
    monkeypatch.setattr(tools, "known_folder", lambda name: folder if tools._normal(name) == "documents" else None)

    def no_model(texts):
        raise semantic.SemanticUnavailable

    monkeypatch.setattr(semantic, "embed", no_model)
    return folder


def test_a_short_file_is_read_whole_and_a_long_one_by_the_question(docs, assistant):
    (docs / "bill.txt").write_text("Total due: 1,840")
    assert "Total due: 1,840" in assistant.run_tool("ask_file", {"file": "bill", "question": "how much?"})
    filler = "\n\n".join(f"Paragraph {i} about gardens and rivers. " * 12 for i in range(60))
    (docs / "contract.txt").write_text(filler + "\n\nThe notice period is ninety days.\n\n" + filler)
    said = filework.ask_file("contract.txt", "what is the notice period?")
    assert "ninety days" in said and len(said) < 5000


def test_which_file(docs, tmp_path):
    (docs / "a").mkdir()
    for name in ("report.txt", "a/report.txt", "photo.xyz", "empty.txt"):
        (docs / name).write_text("" if "empty" in name else "x")
    with pytest.raises(tools.ToolError, match="which one"):
        filework.find("report")
    assert filework.find(str(docs / "report.txt")).name == "report.txt"
    (tmp_path / "secret.txt").write_text("x")
    for path in (str(tmp_path / "secret.txt"), str(docs / ".." / "secret.txt")):
        with pytest.raises(tools.ToolError, match="your own folders"):
            filework.find(path)
    for name, why in (("nothing", "couldn't find"), (str(docs / "a"), "a folder")):
        with pytest.raises(tools.ToolError, match=why):
            filework.find(name)
    for name, why in (("photo.xyz", "I can read"), ("empty", "no text")):
        with pytest.raises(tools.ToolError, match=why):
            filework.ask_file(name, "?")
