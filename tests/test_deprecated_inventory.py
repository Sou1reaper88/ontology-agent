"""废弃清单与代码横幅必须保持一致。

docs/deprecated.md 是唯一清单；任何一个被列为「阶段 1/2」的模块，
文件顶部都必须带 `# DEPRECATED 2026-12-05` 横幅。删除模块时两者一起改，
否则这个测试会提醒。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "deprecated.md"
MARKER = "# DEPRECATED 2026-12-05"
ROW = re.compile(r"^\|\s*`((?:agent|ontology_core)/[^`]+)`\s*\|")

STAGED_SECTIONS = ("## 阶段 1", "## 阶段 2")


def _documented_modules() -> list[str]:
    modules: list[str] = []
    section = ""
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line
            continue
        if section.startswith(STAGED_SECTIONS):
            match = ROW.match(line)
            if match:
                modules.append(match.group(1))
    return modules


def test_every_documented_module_is_marked_in_code() -> None:
    modules = _documented_modules()
    assert modules, "docs/deprecated.md 里没有解析到任何模块，检查表格格式"

    unmarked = []
    for relative in modules:
        path = ROOT / relative
        assert path.exists(), f"{relative} 列在废弃清单里但文件不存在"
        if MARKER not in path.read_text(encoding="utf-8"):
            unmarked.append(relative)
    assert not unmarked, f"以下模块缺少废弃横幅：{unmarked}"


def test_shadow_runtime_marker_keeps_the_live_half_documented() -> None:
    text = (ROOT / "agent" / "ontology_shadow.py").read_text(encoding="utf-8")
    assert MARKER in text
    # 运行时类仍是生产代码，横幅必须写明保留原因，避免被整文件删除。
    assert "OntologyRuntime" in text and "生产" in text
