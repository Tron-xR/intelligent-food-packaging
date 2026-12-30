from app.knowledge_base import COMMODITY_REFERENCE, MATERIALS, SOURCES
from app.schemas import CommodityInput


def test_commodity_records_are_valid_and_names_are_unique() -> None:
    names: list[str] = []
    for record in COMMODITY_REFERENCE:
        names += [value.casefold() for value in (record["name"], *record["aliases"])]
        CommodityInput(
            name=record["name"],
            category=record["category"],
            moisture_content_pct=record["moisture_content_pct"],
            fat_content_pct=record["fat_content_pct"],
            ph=7 if record["ph"] is None else record["ph"],
            respiration_rate_ml_co2_per_kg_hr=record["respiration_rate_ml_co2_per_kg_hr"],
        )
        recipe = record.get("map_recipe")
        if recipe:
            assert recipe["o2_pct"][0] <= recipe["o2_pct"][1]
            assert recipe["co2_pct"][0] <= recipe["co2_pct"][1]
            assert recipe["o2_pct"][1] + recipe["co2_pct"][1] < 100
    assert len(names) == len(set(names))


def test_every_cited_source_exists() -> None:
    for record in COMMODITY_REFERENCE:
        for citation in record["sources"].values():
            if citation is not None:
                assert citation.split(":")[0].split(" ")[0] in SOURCES
        for shelf_life in record["shelf_life"].values():
            if shelf_life is not None:
                assert shelf_life["source"] in SOURCES
                assert 0 < shelf_life["days"][0] <= shelf_life["days"][1]
    for material in MATERIALS:
        assert set(material["sources"]) <= SOURCES.keys()
        for field in ("otr_cc_m2_day", "wvtr_g_m2_day", "thickness_micron"):
            assert 0 < material[field]["min"] < material[field]["max"]
