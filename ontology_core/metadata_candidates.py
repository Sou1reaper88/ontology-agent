"""Deterministic metadata retrieval over one immutable ontology snapshot."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict

from ontology_core.inference_models import (
    CandidateContext,
    CandidateField,
    CandidateObject,
    CandidateTableFamily,
    CandidateTemporalPolicy,
)
from ontology_core.normalization import normalize_text
from ontology_core.repository import OntologySnapshot
from ontology_core.semantic_models import PhysicalMapping, SemanticElement

_WORD = re.compile(r"[a-z0-9_]+")
_CJK = re.compile(r"[\u3400-\u9fff]+")

# 可选依赖：装了 jieba/rank_bm25 就走混合打分，没装则退回纯词项打分。
try:  # pragma: no cover - 依赖是否安装由环境决定
    import jieba
except ImportError:  # pragma: no cover
    jieba = None

try:  # pragma: no cover
    from rank_bm25 import BM25Okapi
except ImportError:  # pragma: no cover
    BM25Okapi = None

# BM25 归一化后叠加到词项分数上的权重（词项单项命中约 100~140）。
BM25_OBJECT_WEIGHT = 120
BM25_FIELD_WEIGHT = 60


def _bm25_tokens(text: str) -> list[str]:
    """中文用 jieba 分词，英文/数字保留原有切分；无 jieba 时退回 n-gram。"""
    value = normalize_text(text)
    if jieba is not None:
        return [token for token in jieba.lcut(value) if token.strip()]
    return list(_terms(value))


def _bm25_index(documents) -> object | None:
    if BM25Okapi is None:
        return None
    tokenized = [_bm25_tokens(text) for text in documents]
    if not tokenized or not any(tokenized):
        return None
    return BM25Okapi(tokenized)


def _bm25_boosts(index, tokens: list[str], weight: int) -> list[int]:
    """按本次查询的最高分归一化，避免不同查询之间量纲不一致。"""
    if index is None or not tokens:
        return []
    values = [float(value) for value in index.get_scores(tokens)]
    peak = max(values) if values else 0.0
    if peak <= 0:
        return [0] * len(values)
    return [int(value / peak * weight) for value in values]



def _explicit_name(name: str, request: str) -> bool:
    return bool(re.search(r"(?<![a-z0-9_])" + re.escape(name.casefold())
                          + r"(?![a-z0-9_])", request.casefold()))


def _terms(request: str) -> tuple[str, ...]:
    normalized = normalize_text(request)
    found: set[str] = set(_WORD.findall(normalized))
    for sequence in _CJK.findall(normalized):
        if len(sequence) >= 2:
            found.add(sequence)
        for width in range(2, min(4, len(sequence)) + 1):
            found.update(
                sequence[index : index + width]
                for index in range(len(sequence) - width + 1)
            )
    return tuple(sorted(found, key=lambda item: (-len(item), item)))


def _rank(
    terms: tuple[str, ...],
    weighted_values: tuple[tuple[str | None, int], ...],
) -> tuple[int, tuple[str, ...]]:
    matched: set[str] = set()
    score = 0
    for value, weight in weighted_values:
        normalized = normalize_text(value or "")
        if not normalized:
            continue
        for term in terms:
            if term and term in normalized:
                matched.add(term)
                score += weight + min(len(term), 8)
    return score, tuple(sorted(matched, key=lambda item: (-len(item), item)))


def _best_mapping(
    mappings: tuple[PhysicalMapping, ...],
    *,
    require_object: bool = False,
    require_field: bool = False,
) -> PhysicalMapping | None:
    candidates = tuple(
        item
        for item in mappings
        if item.enabled
        and (not require_object or item.object_name is not None)
        and (not require_field or item.field_name is not None)
    )
    return min(candidates, key=lambda item: (-item.priority, item.uri), default=None)


def _alternate_labels(element: SemanticElement) -> tuple[str, ...]:
    """Return rdfs:label aliases minus the preferred label, deduplicated in order."""
    preferred = element.label
    alternates: list[str] = []
    for item in element.labels:
        value = item.value.strip()
        if value and value != preferred and value not in alternates:
            alternates.append(value)
    return tuple(alternates)


class MetadataCandidateCatalog:
    """A read-only physical candidate index derived from one published package."""

    def __init__(
        self,
        snapshot: OntologySnapshot,
        objects: tuple[CandidateObject, ...],
        families: tuple[CandidateTableFamily, ...],
    ) -> None:
        self._snapshot = snapshot
        self._objects = objects
        self._families = families
        self._objects_by_ref = {item.ref: item for item in objects}
        self._fields_by_ref = {
            field.ref: field for object_ in objects for field in object_.fields
        }
        self._families_by_ref = {item.ref: item for item in families}
        # 混合检索索引：对象级与对象内字段级各建一个 BM25 语料。
        self._object_bm25 = _bm25_index(
            " ".join((item.label, item.description or "", *item.labels, item.physical_name, item.ref))
            for item in objects
        )
        self._field_bm25 = {
            item.ref: _bm25_index(
                " ".join((field.label, field.description or "", *field.labels,
                          field.physical_name, field.ref))
                for field in item.fields
            )
            for item in objects
        }

    @property
    def snapshot(self) -> OntologySnapshot:
        return self._snapshot

    @property
    def objects(self) -> tuple[CandidateObject, ...]:
        return self._objects

    @property
    def families(self) -> tuple[CandidateTableFamily, ...]:
        return self._families

    @classmethod
    def from_snapshot(cls, snapshot: OntologySnapshot) -> MetadataCandidateCatalog:
        catalog = snapshot.catalog
        mappings_by_element: dict[str, list[PhysicalMapping]] = defaultdict(list)
        for mapping in catalog.mappings:
            mappings_by_element[mapping.semantic_element_uri].append(mapping)
        properties_by_concept = defaultdict(list)
        for property_ in catalog.properties:
            properties_by_concept[property_.concept_uri].append(property_)
        policies_by_concept = defaultdict(list)
        for policy in catalog.temporal_policies:
            if policy.status == "active":
                policies_by_concept[policy.applies_to_uri].append(policy)

        objects: list[CandidateObject] = []
        for concept in sorted(catalog.concepts, key=lambda item: (item.short_name, item.uri)):
            object_mapping = _best_mapping(
                tuple(mappings_by_element[concept.uri]),
                require_object=True,
            )
            if object_mapping is None or object_mapping.object_name is None:
                continue
            fields: list[CandidateField] = []
            for property_ in sorted(
                properties_by_concept[concept.uri],
                key=lambda item: (item.short_name, item.uri),
            ):
                field_mapping = _best_mapping(
                    tuple(
                        item
                        for item in mappings_by_element[property_.uri]
                        if item.data_source_uri == object_mapping.data_source_uri
                    ),
                    require_field=True,
                )
                if field_mapping is None or field_mapping.field_name is None:
                    continue
                fields.append(
                    CandidateField(
                        ref=property_.short_name,
                        object_ref=concept.short_name,
                        label=property_.label,
                        labels=_alternate_labels(property_),
                        description=property_.description,
                        datatype_uri=property_.datatype_uri,
                        physical_name=field_mapping.field_name,
                    )
                )
            if not fields:
                continue
            policy = min(
                policies_by_concept[concept.uri],
                key=lambda item: (-item.priority, item.uri),
                default=None,
            )
            candidate_policy = None
            if policy is not None:
                partition = next(
                    (
                        item
                        for item in catalog.properties
                        if item.uri == policy.partition_property_uri
                    ),
                    None,
                )
                if partition is not None:
                    candidate_policy = CandidateTemporalPolicy(
                        ref=policy.short_name,
                        partition_field_ref=partition.short_name,
                        grain=policy.grain,
                        default_strategy=policy.default_strategy,
                        allow_query_override=policy.allow_query_override,
                    )
            objects.append(
                CandidateObject(
                    ref=concept.short_name,
                    label=concept.label,
                    labels=_alternate_labels(concept),
                    description=concept.description,
                    data_source_ref=object_mapping.data_source_uri,
                    physical_namespace=object_mapping.physical_namespace,
                    physical_name=object_mapping.object_name,
                    fields=tuple(fields),
                    temporal_policy=candidate_policy,
                )
            )

        families = cls._build_families(tuple(objects))
        family_by_member = {
            member: family.ref for family in families for member in family.member_refs
        }
        bound_objects = tuple(
            item.model_copy(update={"family_ref": family_by_member.get(item.ref)})
            for item in objects
        )
        return cls(snapshot, bound_objects, families)

    @staticmethod
    def _build_families(
        objects: tuple[CandidateObject, ...],
    ) -> tuple[CandidateTableFamily, ...]:
        signature_groups: dict[tuple, list[CandidateObject]] = defaultdict(list)
        for object_ in objects:
            field_signature = tuple(
                sorted(
                    (item.physical_name.casefold(), item.datatype_uri)
                    for item in object_.fields
                )
            )
            policy = object_.temporal_policy
            temporal_signature = (
                policy.grain.value,
                policy.default_strategy.value,
                next(
                    (
                        field.physical_name.casefold()
                        for field in object_.fields
                        if field.ref == policy.partition_field_ref
                    ),
                    None,
                ),
            ) if policy is not None else None
            tokens = tuple(object_.physical_name.casefold().split("_"))
            signature_groups[
                (
                    object_.data_source_ref,
                    normalize_text(object_.physical_namespace or ""),
                    field_signature,
                    temporal_signature,
                    len(tokens),
                )
            ].append(object_)

        candidates: dict[tuple[str, ...], tuple[int, tuple[CandidateObject, ...]]] = {}
        for grouped in signature_groups.values():
            if len(grouped) < 2:
                continue
            by_template: dict[
                tuple[int, tuple[str, ...]], list[CandidateObject]
            ] = defaultdict(list)
            for object_ in grouped:
                tokens = tuple(object_.physical_name.casefold().split("_"))
                for index in range(len(tokens)):
                    template = (*tokens[:index], "*", *tokens[index + 1 :])
                    by_template[(index, template)].append(object_)
            for (index, _), members in by_template.items():
                values = {
                    item.physical_name.casefold().split("_")[index] for item in members
                }
                member_refs = tuple(sorted(item.ref for item in members))
                if len(values) >= 2 and len(member_refs) >= 2:
                    previous = candidates.get(member_refs)
                    ordered = tuple(sorted(members, key=lambda item: item.ref))
                    if previous is None or index < previous[0]:
                        candidates[member_refs] = (index, ordered)

        families: list[CandidateTableFamily] = []
        for member_refs, (index, members) in sorted(candidates.items()):
            digest = hashlib.sha256("\0".join(member_refs).encode("utf-8")).hexdigest()[:16]
            families.append(
                CandidateTableFamily(
                    ref=f"family.{digest}",
                    label=f"{members[0].label}等同构表",
                    member_refs=member_refs,
                    varying_token_index=index,
                )
            )
        return tuple(families)

    def retrieve(
        self,
        request: str,
        *,
        object_limit: int = 8,
        field_limit_per_object: int = 12,
    ) -> CandidateContext:
        terms = _terms(request)
        query_tokens = _bm25_tokens(request)
        object_boosts = _bm25_boosts(self._object_bm25, query_tokens, BM25_OBJECT_WEIGHT)
        key_uris = {
            uri for relation in self._snapshot.catalog.relations
            for uri in (relation.source_property_uri, relation.target_property_uri) if uri
        }
        key_refs = {p.short_name for p in self._snapshot.catalog.properties if p.uri in key_uris}
        ranked: list[CandidateObject] = []
        for object_index, object_ in enumerate(self._objects):
            field_boosts = _bm25_boosts(
                self._field_bm25.get(object_.ref), query_tokens, BM25_FIELD_WEIGHT
            )
            fields: list[CandidateField] = []
            for field_index, field in enumerate(object_.fields):
                score, matched = _rank(
                    terms,
                    (
                        (field.physical_name, 120),
                        (field.label, 100),
                        *(tuple((alias, 80) for alias in field.labels)),
                        (field.description, 70),
                    ),
                )
                if field_index < len(field_boosts):
                    score += field_boosts[field_index]
                fields.append(
                    field.model_copy(
                        update={"retrieval_score": score, "matched_terms": matched}
                    )
                )
            fields.sort(key=lambda item: (-item.retrieval_score, item.ref))
            detailed_refs = {f.ref for f in fields[:max(0, field_limit_per_object)]}
            detailed_refs.update(
                f.ref for f in fields
                if _explicit_name(f.physical_name, request)
                or (len(f.label) > 1 and normalize_text(f.label) in normalize_text(request))
                or f.ref in key_refs
            )
            policy = object_.temporal_policy
            if policy is not None:
                detailed_refs.add(policy.partition_field_ref)
            selected_fields = tuple(
                field if field.ref in detailed_refs else field.model_copy(
                    update={"description": None, "details_loaded": False}
                ) for field in fields
            )
            object_score, object_terms = _rank(
                terms,
                (
                    (object_.physical_name, 140),
                    (object_.label, 120),
                    # Aliases are a secondary signal: they recall an object, but
                    # never outrank a published label that matches the request.
                    *(tuple((alias, 90) for alias in object_.labels)),
                    (object_.description, 90),
                ),
            )
            field_score = fields[0].retrieval_score // 4 if fields else 0
            object_boost = object_boosts[object_index] if object_index < len(object_boosts) else 0
            ranked.append(
                object_.model_copy(
                    update={
                        "fields": tuple(selected_fields),
                        "retrieval_score": object_score + field_score + object_boost,
                        "matched_terms": object_terms,
                    }
                )
            )
        ranked.sort(key=lambda item: (-item.retrieval_score, item.ref))
        explicit = [item for item in ranked if _explicit_name(item.physical_name, request)]
        # Mentioned tables are anchors, not an exhaustive allowlist: output
        # fields and join partners may live on other published objects.
        explicit_refs = {item.ref for item in explicit}
        related = [
            item for item in ranked
            if item.ref not in explicit_refs and item.retrieval_score > 0
        ]
        selected = explicit + related[:max(0, object_limit - len(explicit))]

        # A visible family must be selectable in full. The ranking limit is
        # soft for its members; the model can still choose only one city table.
        if selected:
            selected_refs = {item.ref for item in selected}
            matching_families = tuple(
                family
                for family in self._families
                if selected_refs.intersection(family.member_refs)
            )
            expanded_refs = {
                member for family in matching_families for member in family.member_refs
            }
            selected.extend(item for item in ranked if item.ref in expanded_refs - selected_refs)

        selected_refs = {item.ref for item in selected}
        families = tuple(
            family
            for family in self._families
            if selected_refs.intersection(family.member_refs)
        )
        info = self._snapshot.info
        return CandidateContext(
            package_id=info.package_id,
            package_version=info.version,
            package_sha256=info.sha256,
            objects=tuple(selected),
            families=families,
        )

    def object(self, ref: str) -> CandidateObject:
        return self._objects_by_ref[ref]

    def field(self, ref: str) -> CandidateField:
        return self._fields_by_ref[ref]

    def family(self, ref: str) -> CandidateTableFamily:
        return self._families_by_ref[ref]
