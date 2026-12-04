"""同义词：额外的 rdfs:label 参与召回，但不改变候选身份。"""

from __future__ import annotations

from datetime import UTC, datetime

from ontology_core.metadata_candidates import MetadataCandidateCatalog
from ontology_core.models import PackageInfo
from ontology_core.repository import OntologySnapshot
from ontology_core.semantic_models import (
    Concept,
    DataSource,
    LocalizedText,
    PhysicalMapping,
    Property,
    SemanticCatalog,
)

XSD_STRING = "http://www.w3.org/2001/XMLSchema#string"
SOURCE_URI = "https://example.invalid/source/Hive"


def _concept(ref, label, aliases, description, physical, fields):
    uri = f"https://example.invalid/concept/{ref}"
    concept = Concept(
        uri=uri,
        short_name=ref,
        label=label,
        labels=tuple(LocalizedText(value=value) for value in aliases),
        description=description,
    )
    properties = []
    mappings = [
        PhysicalMapping(
            uri=f"https://example.invalid/mapping/{ref}",
            short_name=f"{ref}Mapping",
            label=f"{label}映射",
            labels=(),
            semantic_element_uri=uri,
            data_source_uri=SOURCE_URI,
            physical_namespace="dw",
            object_name=physical,
        )
    ]
    for index, (field_label, field_aliases, field_physical) in enumerate(fields):
        field_uri = f"https://example.invalid/property/{ref}{index}"
        properties.append(
            Property(
                uri=field_uri,
                short_name=f"{ref}Field{index}",
                label=field_label,
                labels=tuple(LocalizedText(value=value) for value in field_aliases),
                concept_uri=uri,
                datatype_uri=XSD_STRING,
            )
        )
        mappings.append(
            PhysicalMapping(
                uri=f"https://example.invalid/mapping/{ref}{index}",
                short_name=f"{ref}Field{index}Mapping",
                label=f"{field_label}映射",
                labels=(),
                semantic_element_uri=field_uri,
                data_source_uri=SOURCE_URI,
                field_name=field_physical,
            )
        )
    return concept, tuple(properties), tuple(mappings)


def _snapshot(*concepts) -> OntologySnapshot:
    source = DataSource(
        uri=SOURCE_URI,
        short_name="Hive",
        label="数仓 Hive",
        labels=(),
        platform_type="hive",
        dialect="hive",
    )
    return OntologySnapshot(
        info=PackageInfo(
            package_id="fixture",
            version="1.0.0",
            sha256="b" * 64,
            loaded_at=datetime.now(UTC),
            source="fixture",
        ),
        catalog=SemanticCatalog(
            concepts=tuple(item[0] for item in concepts),
            properties=tuple(field for item in concepts for field in item[1]),
            data_sources=(source,),
            mappings=tuple(mapping for item in concepts for mapping in item[2]),
            temporal_policies=(),
        ),
        _data_nt="",
        _shapes_nt="",
    )


def test_alias_recalls_object_without_character_overlap() -> None:
    """主标签、描述、物理名都不含“开通客户”，只有别名含。"""
    concept = _concept(
        "BroadbandUser",
        "宽带在网用户",
        ("开通客户",),
        "统计口径内的宽带在网明细",
        "D_BBZX_DR_BB_USER_D",
        (("移网号码", (), "MOBILE_NO"),),
    )
    catalog = MetadataCandidateCatalog.from_snapshot(_snapshot(concept))

    context = catalog.retrieve("开通客户数", object_limit=5)

    assert [item.ref for item in context.objects] == ["BroadbandUser"]
    assert context.objects[0].retrieval_score > 0
    assert context.objects[0].matched_terms


def test_alias_never_becomes_the_preferred_label() -> None:
    concept = _concept(
        "BroadbandUser",
        "宽带在网用户",
        ("开通客户", "装机用户"),
        None,
        "D_BBZX_DR_BB_USER_D",
        (("移网号码", (), "MOBILE_NO"),),
    )
    catalog = MetadataCandidateCatalog.from_snapshot(_snapshot(concept))

    candidate = catalog.object("BroadbandUser")

    assert candidate.label == "宽带在网用户"
    assert candidate.labels == ("开通客户", "装机用户")


def test_primary_label_outranks_alias_match() -> None:
    by_label = _concept(
        "InstalledUser",
        "装机用户明细",
        (),
        None,
        "D_BBZX_DR_INSTALL_USER_D",
        (("移网号码", (), "MOBILE_NO"),),
    )
    by_alias = _concept(
        "BroadbandUser",
        "宽带在网用户",
        ("装机用户",),
        None,
        "D_BBZX_DR_BB_USER_D",
        (("移网号码", (), "MOBILE_NO"),),
    )
    catalog = MetadataCandidateCatalog.from_snapshot(_snapshot(by_label, by_alias))

    context = catalog.retrieve("装机用户", object_limit=5)

    assert context.objects[0].ref == "InstalledUser"


def test_field_alias_ranks_that_field_first() -> None:
    concept = _concept(
        "BroadbandUser",
        "宽带在网用户",
        (),
        None,
        "D_BBZX_DR_BB_USER_D",
        (
            ("移网号码", ("手机号",), "MOBILE_NO"),
            ("开户日期", (), "OPEN_DATE"),
        ),
    )
    catalog = MetadataCandidateCatalog.from_snapshot(_snapshot(concept))

    context = catalog.retrieve("手机号", object_limit=5, field_limit_per_object=2)

    field = context.objects[0].fields[0]
    assert field.label == "移网号码"
    assert field.retrieval_score > 0
