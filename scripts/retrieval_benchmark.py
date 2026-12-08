"""检索 baseline：用评测用例的参考 SQL 作为期望，衡量现有 n-gram 召回的命中情况。

指标：
  hit@K   前 K 个候选里是否出现任意一个期望对象
  full@K  期望对象是否全部出现在前 K 个候选
  MRR@8   第一个期望对象的排名倒数

只统计"期望表在本体映射里"的用例；引用包外表的一律记为 not_covered，不参与召回率。
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlalchemy import create_engine, text

from config.settings import settings
from ontology_core.management.paths import safe_child
from ontology_core.metadata_candidates import MetadataCandidateCatalog
from ontology_core.repository import OntologyRepository


def load_catalog() -> tuple[str, MetadataCandidateCatalog, dict[str, str]]:
    base = Path(settings.ontology.management_root) / "workspaces" / settings.ontology.management_workspace
    active = json.loads((base / "active-version.json").read_text(encoding="utf-8"))
    repository = OntologyRepository()
    repository.publish(safe_child(base / "versions", active["version"]))
    snapshot = repository.current()
    catalog = MetadataCandidateCatalog.from_snapshot(snapshot)
    table_to_ref = {
        obj.physical_name.casefold(): obj.ref for obj in catalog.objects
    }
    return active["version"], catalog, table_to_ref


def load_cases(mode: str = "full") -> list[dict]:
    engine = create_engine(settings.database.url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT case_number, requirement, reference_sql FROM evaluation_cases "
                "ORDER BY run_id, case_number"
            )).fetchall()
    finally:
        engine.dispose()

    seen, cases = set(), []
    for case_number, requirement, reference_sql in rows:
        key = (requirement.strip(), reference_sql.strip())
        if key in seen:
            continue
        seen.add(key)
        text_ = requirement.strip()
        if mode == "terse":
            # 只保留第一句，模拟真实用户的一句话提问。
            for separator in ("。", "；", "\n", "，"):
                index = text_.find(separator)
                if index > 0:
                    text_ = text_[:index]
                    break
            text_ = text_[:80]
        cases.append({
            "case_number": case_number,
            "requirement": requirement,
            "query": text_,
            "reference_sql": reference_sql,
        })
    return cases


def expected_tables(sql: str) -> set[str]:
    try:
        statements = sqlglot.parse(sql or "", read="hive")
    except Exception:
        return set()
    names = set()
    for statement in statements:
        if statement is None:
            continue
        for table in statement.find_all(exp.Table):
            name = (table.name or "").upper()
            if name and not name.startswith("TEMP_"):
                names.add(name)
    return names


def load_fixture(path: str) -> list[dict]:
    """冻结的改写评测集：每条自带 query 与 expected_tables，不依赖数据库。"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        {
            "case_number": item["id"],
            "requirement": item["query"],
            "query": item["query"],
            "expected_tables": item["expected_tables"],
        }
        for item in data
    ]


def rank_of(expected: set[str], returned: list[str]) -> int | None:
    for index, ref in enumerate(returned, start=1):
        if ref in expected:
            return index
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="检索 baseline")
    parser.add_argument("--out", default="artifacts/retrieval-baseline.json")
    parser.add_argument("--limits", default="1,3,5,8")
    parser.add_argument("--mode", default="full", choices=("full", "terse"), help="terse=只取第一句")
    parser.add_argument("--fixture", default="", help="冻结评测集 JSON（含 query 与 expected_tables）")
    args = parser.parse_args()
    limits = [int(item) for item in args.limits.split(",")]

    version, catalog, table_to_ref = load_catalog()
    cases = load_fixture(args.fixture) if args.fixture else load_cases(args.mode)

    details = []
    totals = {k: {"hit": 0, "full": 0} for k in limits}
    mrr_sum = 0.0
    covered = 0
    for case in cases:
        if case.get("expected_tables"):
            tables = {name.upper() for name in case["expected_tables"]}
        else:
            tables = expected_tables(case["reference_sql"])
        expected = {table_to_ref[t.casefold()] for t in tables if t.casefold() in table_to_ref}
        unmapped = sorted(t for t in tables if t.casefold() not in table_to_ref)
        record = {
            "case_number": case["case_number"],
            "requirement_chars": len(case["requirement"]),
            "expected_tables": sorted(tables),
            "unmapped_tables": unmapped,
            "expected_refs": sorted(expected),
            "covered": bool(expected),
            "recall": {},
        }
        if not expected:
            details.append(record)
            continue
        covered += 1
        top = catalog.retrieve(case["query"], object_limit=max(limits))
        returned = [obj.ref for obj in top.objects]
        record["returned"] = returned
        record["returned_count"] = len(returned)
        for limit in limits:
            window = returned[:limit]
            hit = bool(expected & set(window))
            full_window = expected <= set(window)
            record["recall"][f"hit@{limit}"] = hit
            record["recall"][f"full@{limit}"] = full_window
            totals[limit]["hit"] += int(hit)
            totals[limit]["full"] += int(full_window)
        # 家族展开会让返回数超过 limit；模型实际看到的是全部返回，单独统计一次。
        record["recall"]["full@returned"] = expected <= set(returned)
        totals[max(limits)]["full_returned"] = totals[max(limits)].get("full_returned", 0) + int(
            expected <= set(returned)
        )
        rank = rank_of(expected, returned[: max(limits)])
        record["first_hit_rank"] = rank
        mrr_sum += 1.0 / rank if rank else 0.0
        details.append(record)

    summary = {
        "package_version": version,
        "cases_total": len(cases),
        "cases_covered": covered,
        "cases_not_covered": len(cases) - covered,
        "metrics": {
            f"hit@{limit}": round(totals[limit]["hit"] / covered, 4) if covered else None
            for limit in limits
        } | {
            f"full@{limit}": round(totals[limit]["full"] / covered, 4) if covered else None
            for limit in limits
        } | {
            "mrr@max": round(mrr_sum / covered, 4) if covered else None,
        } | {
            "full@returned": round(totals[max(limits)]["full_returned"] / covered, 4) if covered else None,
        },
    }
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "retriever": "metadata_candidates.retrieve (n-gram lexical)",
        "mode": args.mode,
        "summary": summary,
        "cases": details,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"written: {out}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for record in details:
        if not record["covered"]:
            print(f"  case {record['case_number']}: NOT COVERED {record['expected_tables']}")
    misses = [
        r for r in details
        if r["covered"] and not r["recall"].get(f"hit@{limits[-1]}")
    ]
    for record in misses:
        print(f"  case {record['case_number']}: miss, expected={record['expected_refs']}, got={record.get('returned_top', [])[:3]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
