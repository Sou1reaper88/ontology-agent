"""从 MySQL 元数据生成本体候选（确定性规则版，不调用任何模型）。

输入：
  - MySQL `ontology` 库的 information_schema（表、字段、类型、注释）
  - MySQL `ontology_meta` 的表描述 / 字段描述
  - 已发布本体包的 mappings.ttl（判断哪些物理表已覆盖）
输出：
  - 候选对象、候选字段、诊断，写入 JSON，供人工审阅
  - 不写 draft.json，不发布，不改变任何运行时状态

用法：
  python -m scripts.suggest_ontology_candidates --out artifacts/candidates.json
  python -m scripts.suggest_ontology_candidates --sample 20
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import pymysql
import rdflib

from config.settings import settings

OA = rdflib.Namespace("urn:ontology-agent:core#")

TYPE_MAP = (
    (re.compile(r"^(tiny|small|medium|big)?int|^integer", re.I), "xsd:integer"),
    (re.compile(r"^decimal|^numeric", re.I), "xsd:decimal"),
    (re.compile(r"^(double|float|real)", re.I), "xsd:double"),
    (re.compile(r"^(datetime|timestamp)", re.I), "xsd:dateTime"),
    (re.compile(r"^date", re.I), "xsd:date"),
    (re.compile(r"^time", re.I), "xsd:time"),
    (re.compile(r"^(bool|tinyint\(1\))", re.I), "xsd:boolean"),
)
GRAIN_SUFFIX = re.compile(r"[_\-]?([DM])$", re.I)


def xsd_type(column_type: str) -> str:
    for pattern, target in TYPE_MAP:
        if pattern.search(column_type or ""):
            return target
    return "xsd:string"


def slug(table: str) -> str:
    """与现有包保持同一命名约定：Concept_object_<physical_table>。"""
    cleaned = re.sub(r"[^0-9a-zA-Z_]+", "_", table.strip().lower()).strip("_")
    return f"Concept_object_{cleaned}"


def grain_of(table: str) -> str | None:
    match = GRAIN_SUFFIX.search(table)
    if not match:
        return None
    return "月" if match.group(1).upper() == "M" else "日"


def clean_label(comment: str, table: str) -> str:
    text = (comment or "").strip()
    if not text:
        return table
    return text


def load_package_tables() -> tuple[str, set[str]]:
    base = Path(settings.ontology.management_root) / "workspaces" / settings.ontology.management_workspace
    active = json.loads((base / "active-version.json").read_text(encoding="utf-8"))
    mappings = base / "versions" / active["version"] / "mappings.ttl"
    graph = rdflib.Graph().parse(str(mappings), format="turtle")
    names = {str(obj).casefold() for obj in graph.objects(None, OA.objectName)}
    return active["version"], names


def load_metadata() -> tuple[list[dict], dict[str, list[dict]], dict[str, str], dict[str, dict]]:
    conn = pymysql.connect(
        host=settings.mysql.host, port=settings.mysql.port, user=settings.mysql.user,
        password=settings.mysql.password, charset="utf8mb4",
    )
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT TABLE_NAME, TABLE_COMMENT FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA=%s ORDER BY TABLE_NAME",
            (settings.mysql.database,),
        )
        tables = [{"table": name, "comment": (comment or "").strip()} for name, comment in cur.fetchall()]

        columns: dict[str, list[dict]] = defaultdict(list)
        cur.execute(
            "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, COLUMN_COMMENT, ORDINAL_POSITION "
            "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s ORDER BY TABLE_NAME, ORDINAL_POSITION",
            (settings.mysql.database,),
        )
        for table, name, column_type, comment, position in cur.fetchall():
            columns[table].append({
                "name": name, "type": column_type, "comment": (comment or "").strip(), "position": position,
            })

        table_desc: dict[str, str] = {}
        cur.execute(f"SELECT table_name, table_desc FROM {settings.mysql.meta_database}.ontology_table_meta")
        for name, desc in cur.fetchall():
            if name and desc:
                table_desc[name.casefold()] = str(desc).strip()

        field_meta: dict[str, dict] = {}
        cur.execute(
            f"SELECT table_name, field_name, field_desc FROM {settings.mysql.meta_database}.ontology_field_meta"
        )
        for table, field, desc in cur.fetchall():
            if not table or not field:
                continue
            key = f"{str(table).casefold()}.{str(field).casefold()}"
            text = str(desc or "").strip()
            current = field_meta.get(key)
            if current is None or len(text) > len(current["desc"]):
                field_meta[key] = {"desc": text, "duplicates": 1 if current is None else current["duplicates"] + 1}
    finally:
        conn.close()
    return tables, columns, table_desc, field_meta


def build_candidates(tables, columns, table_desc, field_meta, package_version, package_tables):
    objects, fields, diagnostics = [], [], []
    covered = 0
    for table in tables:
        name = table["table"]
        physical = name.casefold()
        comment = table["comment"]
        description = table_desc.get(physical) or comment
        in_package = physical in package_tables
        covered += int(in_package)

        evidence = [f"表注释：{comment}"] if comment else []
        confidence = "high" if len(comment) >= 4 else "medium" if comment else "low"
        if in_package:
            diagnostics.append({
                "code": "table_already_in_package", "target": name,
                "message": f"{name} 已在本体包 {package_version} 中，候选仅用于补充描述",
            })
        if len(comment) < 4:
            diagnostics.append({
                "code": "table_comment_too_short", "target": name,
                "message": f"表注释仅 {len(comment)} 字：{comment!r}，建议人工补全",
            })

        grain = grain_of(name)
        object_entry = {
            "short_name": slug(name),
            "label": clean_label(comment, name),
            "description": description,
            "physical_table": name,
            "physical_namespace": None,
            "grain": grain,
            "already_in_package": in_package,
            "evidence": evidence,
            "confidence": confidence,
            "confirmed": False,
        }
        objects.append(object_entry)

        for column in columns.get(name, []):
            key = f"{physical}.{column['name'].casefold()}"
            meta = field_meta.get(key)
            field_desc = (meta or {}).get("desc") or column["comment"]
            if meta and meta["duplicates"] > 1:
                diagnostics.append({
                    "code": "field_meta_duplicate", "target": f"{name}.{column['name']}",
                    "message": f"字段描述在 ontology_field_meta 中有 {meta['duplicates']} 条，已取最长一条",
                })
            if not column["comment"]:
                diagnostics.append({
                    "code": "field_comment_missing", "target": f"{name}.{column['name']}",
                    "message": "字段无注释，候选描述可能为空",
                })
            fields.append({
                "object_ref": object_entry["short_name"],
                "physical_table": name,
                "physical_name": column["name"],
                "label": column["comment"] or column["name"],
                "description": field_desc,
                "datatype": xsd_type(column["type"]),
                "column_type": column["type"],
                "position": column["position"],
                "evidence": [f"字段注释：{column['comment']}"] if column["comment"] else [],
                "confidence": "high" if field_desc else "low",
                "confirmed": False,
            })

    stats = {
        "objects": len(objects),
        "objects_already_in_package": covered,
        "fields": len(fields),
        "fields_with_description": sum(1 for f in fields if f["description"]),
        "diagnostics": len(diagnostics),
    }
    return objects, fields, diagnostics, stats


def main() -> int:
    parser = argparse.ArgumentParser(description="从 MySQL 元数据生成本体候选（规则版）")
    parser.add_argument("--out", default="artifacts/candidates.json")
    parser.add_argument("--sample", type=int, default=0, help="在终端打印前 N 个字段候选")
    args = parser.parse_args()

    package_version, package_tables = load_package_tables()
    tables, columns, table_desc, field_meta = load_metadata()
    objects, fields, diagnostics, stats = build_candidates(
        tables, columns, table_desc, field_meta, package_version, package_tables,
    )

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source": {
            "mysql_database": settings.mysql.database,
            "mysql_meta_database": settings.mysql.meta_database,
            "package_version": package_version,
        },
        "stats": stats,
        "objects": objects,
        "fields": fields,
        "diagnostics": diagnostics,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"written: {out}")
    print(json.dumps(stats, ensure_ascii=False))
    for obj in objects:
        count = sum(1 for f in fields if f["object_ref"] == obj["short_name"])
        print(f"  {obj['short_name']:<48} fields={count:<4} in_package={obj['already_in_package']}")
    for field in fields[: args.sample]:
        print(f"  sample: {field['physical_table']}.{field['physical_name']} -> {field['description'][:40]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
