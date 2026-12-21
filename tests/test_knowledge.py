"""Indexing documents/project by meaning: chunking, reading, incremental updates, search."""

import os
import zipfile

import pytest

from toby import knowledge, semantic, tools


def test_chunks_keep_paragraphs_and_cap_size():
    text = "\n\n".join(f"paragraph {i} " + "word " * 40 for i in range(10))
    parts = knowledge.chunks(text)
    assert all(len(p) <= knowledge.CHUNK for p in parts) and len(parts) > 1
    assert parts[0].startswith("paragraph 0")
    huge = knowledge.chunks("x" * 2000)
    assert len(huge) >= 3 and all(len(p) <= knowledge.CHUNK for p in huge)


def test_read_docx(tmp_path):
    path = tmp_path / "essay.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", "<w:p><w:t>Neural networks learn</w:t></w:p><w:p><w:t>weights</w:t></w:p>")
    assert "Neural networks learn" in knowledge.read_text(path)


@pytest.fixture
def docs(tmp_path, monkeypatch):
    folder = tmp_path / "Documents"
    folder.mkdir()
    (folder / "ml-week3.md").write_text("Neural networks learn weights with gradient descent.", "utf-8")
    (folder / "shopping.txt").write_text("milk eggs bread", "utf-8")
    (folder / "node_modules").mkdir()
    (folder / "node_modules" / "skip.md").write_text("neural networks in a dependency", "utf-8")
    monkeypatch.setattr(knowledge, "roots", lambda name: [(folder, knowledge.TEXT_SUFFIXES)])
    monkeypatch.setattr(knowledge, "SEARCH_MIN", 0.1)  # the fake embedder scores lower than the real model
    return folder


def test_build_search_and_incremental_updates(docs):
    assert knowledge.build("documents") == (2, 2)
    best = knowledge.search("notes about neural networks gradient", k=1)
    assert best and best[0][1]["path"].endswith("ml-week3.md")
    assert knowledge.build("documents") == (0, 0)  # nothing changed, nothing re-read
    note = docs / "shopping.txt"
    note.write_text("milk eggs bread butter jam", "utf-8")
    os.utime(note, (note.stat().st_atime, note.stat().st_mtime + 5))
    assert knowledge.build("documents") == (1, 1)
    (docs / "ml-week3.md").unlink()
    knowledge.build("documents")
    assert {it["path"] for it in semantic.index("documents").items} == {str(note)}


def test_search_tool(docs):
    knowledge.build("documents")
    out = tools.TOOLS["search_knowledge"]["fn"]("neural networks gradient descent")
    assert "ml-week3.md" in out and "gradient descent" in out


def test_project_index_reads_toby_itself():
    names = {p.name for p in knowledge.files("project")}
    assert {"overlay.py", "README.md"} <= names
