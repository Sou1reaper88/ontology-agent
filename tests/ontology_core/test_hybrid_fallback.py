"""混合检索的降级路径：没有 jieba / rank_bm25 时仍须可用。"""

from __future__ import annotations

from ontology_core import metadata_candidates
from ontology_core.metadata_candidates import MetadataCandidateCatalog
from tests.ontology_core.test_metadata_candidates import _snapshot


def test_tokens_fall_back_to_terms_without_jieba(monkeypatch) -> None:
    monkeypatch.setattr(metadata_candidates, "jieba", None)
    tokens = metadata_candidates._bm25_tokens("湖州 GSM 用户手机号码")
    assert tokens, "无 jieba 时应退回 n-gram 切分"
    assert any("湖州" in token for token in tokens)


def test_catalog_works_without_bm25(monkeypatch) -> None:
    monkeypatch.setattr(metadata_candidates, "BM25Okapi", None)
    catalog = MetadataCandidateCatalog.from_snapshot(_snapshot())
    context = catalog.retrieve("湖州用户手机号码", object_limit=2)
    assert context.objects, "无 BM25 时仍应返回候选"
    assert context.objects[0].ref == "GsmHu"
