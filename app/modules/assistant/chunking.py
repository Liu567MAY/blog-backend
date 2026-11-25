"""博客个人知识助手 TXT 读取与分块。

读取：utf-8-sig 优先、gb18030 回退，均失败返回 None（调用方跳过该文件）。
分块：按空行切段落，顺序聚合至预算（含前缀）；单段超限按行聚合；单行超限硬拆。
"""
import logging
import re
from collections.abc import Iterator
from pathlib import Path

logger = logging.getLogger(__name__)


def read_profile_text(path: Path) -> str | None:
    """读取 TXT 文本；utf-8-sig 优先、gb18030 回退，都失败记录 warning 并返回 None。"""
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    # 隐私：仅记录路径，不记录文件内容
    logger.warning("无法解码个人知识 TXT 文件（utf-8-sig/gb18030 均失败）：%s", path)
    return None


def _split_paragraph(paragraph: str, budget: int) -> Iterator[str]:
    """把单个段落拆成不超过 budget 字符的内容单元：先按行聚合，单行超限硬拆。"""
    if len(paragraph) <= budget:
        yield paragraph
        return
    cur = ""
    for line in paragraph.splitlines():
        if len(line) > budget:
            if cur:
                yield cur
                cur = ""
            for i in range(0, len(line), budget):
                yield line[i : i + budget]
        elif not cur:
            cur = line
        elif len(cur) + 1 + len(line) <= budget:
            cur += "\n" + line
        else:
            yield cur
            cur = line
    if cur:
        yield cur


def chunk_text(text: str, source: str, max_chars: int) -> list[dict]:
    """按空行分段落并聚合为块，每块 text = 【source】\\n + 内容，part 从 0 递增。

    每块总长（含前缀与换行）不超过 max_chars；空/纯空白文本返回 []。
    """
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paragraphs:
        return []
    prefix = f"【{source}】"
    # 内容预算 = max_chars - 前缀 - 换行，保证整块（含前缀）≤ max_chars
    budget = max(1, max_chars - len(prefix) - 1)

    parts: list[str] = []
    cur = ""
    for paragraph in paragraphs:
        for unit in _split_paragraph(paragraph, budget):
            if not cur:
                cur = unit
            elif len(cur) + 2 + len(unit) <= budget:
                cur += "\n\n" + unit
            else:
                parts.append(cur)
                cur = unit
    if cur:
        parts.append(cur)

    return [
        {"text": f"{prefix}\n{part}", "metadata": {"source": source, "part": i}}
        for i, part in enumerate(parts)
    ]
