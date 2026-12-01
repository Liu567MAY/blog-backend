from pathlib import Path

from app.modules.assistant.chunking import chunk_text, read_profile_text


def test_read_utf8_bom_and_gb18030(tmp_path: Path):
    p = tmp_path / "a.txt"
    p.write_bytes("你好 AKiL".encode("utf-8-sig"))
    assert read_profile_text(p) == "你好 AKiL"
    p.write_bytes("项目经历".encode("gb18030"))
    assert read_profile_text(p) == "项目经历"


def test_read_undecodable_returns_none(tmp_path: Path):
    p = tmp_path / "bad.txt"
    p.write_bytes(b"\xff\xfe\x00\xd2\xbb")
    assert read_profile_text(p) is None


def test_chunks_carry_source_prefix_and_parts():
    chunks = chunk_text("第一段经历。\n\n第二段经历。", "项目经历.txt", max_chars=1200)
    assert len(chunks) == 1
    assert chunks[0]["text"].startswith("【项目经历.txt】")
    assert chunks[0]["metadata"] == {"source": "项目经历.txt", "part": 0}


def test_paragraphs_split_at_max_chars():
    text = "\n\n".join("段" * 400 for _ in range(5))
    chunks = chunk_text(text, "a.txt", max_chars=1000)
    assert len(chunks) >= 3
    assert all(len(c["text"]) <= 1000 + len("【a.txt】") + 1 for c in chunks)
    assert [c["metadata"]["part"] for c in chunks] == list(range(len(chunks)))


def test_oversized_single_line_hard_split():
    chunks = chunk_text("字" * 3000, "a.txt", max_chars=1000)
    assert len(chunks) >= 3
    assert all(len(c["text"]) <= 1000 + len("【a.txt】") + 1 for c in chunks)


def test_empty_text_yields_no_chunks():
    assert chunk_text("  \n\n ", "a.txt", max_chars=1000) == []
