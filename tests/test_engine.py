import pytest

from app.engine import recommend
from app.schemas import (
    CommodityCategory,
    CommodityInput,
    EnvironmentInput,
    GasMix,
    RecommendationRequest,
    RecommendationResponse,
    RequirementsInput,
    StorageType,
)


def make_request(
    *,
    name: str = "Unlisted sample",
    category: CommodityCategory = CommodityCategory.FRESH_PRODUCE,
    moisture: float = 90,
    fat: float = 2,
    ph: float = 5,
    respiration: float = 12,
    storage: StorageType = StorageType.CHILLED,
    temperature: float = 8,
    humidity: float = 85,
    shelf_life: int = 14,
    transport_hours: float = 24,
) -> RecommendationRequest:
    return RecommendationRequest(
        commodity=CommodityInput(
            name=name,
            category=category,
            moisture_content_pct=moisture,
            fat_content_pct=fat,
            ph=ph,
            respiration_rate_ml_co2_per_kg_hr=respiration,
        ),
        requirements=RequirementsInput(desired_shelf_life_days=shelf_life),
        environment=EnvironmentInput(
            storage_type=storage,
            storage_temp_c=temperature,
            relative_humidity_pct=humidity,
            transport_mode="refrigerated_truck",
            transport_duration_hr=transport_hours,
        ),
    )


def test_oil_rich_product_prefers_high_oxygen_barrier_material() -> None:
    response = recommend(
        make_request(
            category=CommodityCategory.OIL_FAT_RICH,
            moisture=5,
            fat=35,
            respiration=0,
            storage=StorageType.AMBIENT,
            temperature=25,
            humidity=50,
        )
    )

    first_material = response.recommendations[0]
    assert first_material.specs.otr_cc_m2_day != ""
    assert first_material.specs.otr_cc_m2_day.split("-")[0] != "1500"
    assert "oxidation" in first_material.explanation.casefold()


def test_frozen_storage_excludes_non_freezer_grade_materials() -> None:
    response = recommend(
        make_request(
            category=CommodityCategory.DRY_STAPLE,
            moisture=12,
            fat=2,
            respiration=0,
            storage=StorageType.FROZEN,
            temperature=-18,
            humidity=60,
        )
    )

    material_names = {item.material for item in response.recommendations}
    assert "PLA/PBAT biodegradable film" not in material_names
    assert "EVOH barrier film" in material_names


def test_respiring_produce_returns_a_controlled_gas_option() -> None:
    response = recommend(make_request())

    first = response.recommendations[0]
    assert first.specs.map_suitable is True
    assert first.specs.map_gas_mix is not None
    assert first.specs.map_gas_mix.n2_pct == pytest.approx(
        100 - first.specs.map_gas_mix.o2_pct - first.specs.map_gas_mix.co2_pct
    )


def test_contradictory_frozen_respiration_input_degrades_with_warning() -> None:
    response = recommend(
        make_request(
            storage=StorageType.FROZEN,
            temperature=-18,
            respiration=40,
        )
    )

    assert response.recommendations
    assert response.warnings
    assert any("respiration" in warning.casefold() for warning in response.warnings)


def oil_request(shelf_life: int = 365) -> RecommendationRequest:
    return make_request(
        category=CommodityCategory.OIL_FAT_RICH,
        moisture=0.1,
        fat=100,
        respiration=0,
        storage=StorageType.AMBIENT,
        temperature=25,
        humidity=50,
        shelf_life=shelf_life,
    )


def chicken_request(storage: StorageType, temperature: float) -> RecommendationRequest:
    return make_request(
        category=CommodityCategory.MEAT_POULTRY,
        moisture=75,
        fat=5,
        respiration=0,
        storage=storage,
        temperature=temperature,
        humidity=80,
    )


def test_warns_only_when_shelf_life_target_is_missed() -> None:
    missed = recommend(oil_request(shelf_life=365))
    met = recommend(oil_request(shelf_life=5))

    assert any("365-day shelf-life target" in warning for warning in missed.warnings)
    assert met.warnings == []


def test_frozen_shelf_life_uses_frozen_baseline_only_at_frozen_temperatures() -> None:
    frozen = recommend(chicken_request(StorageType.FROZEN, -18))
    mislabelled = recommend(chicken_request(StorageType.FROZEN, 40))

    assert frozen.recommendations[0].predicted_shelf_life_days >= 180
    assert mislabelled.recommendations[0].predicted_shelf_life_days < 10


def test_oil_gets_only_high_barrier_materials() -> None:
    assert {item.material for item in recommend(oil_request()).recommendations} == {
        "Aluminum foil laminate",
        "EVOH barrier film",
        "Metalized barrier film",
    }


def test_respiring_produce_keeps_an_oxygen_floor() -> None:
    response = recommend(make_request())

    assert response.recommendations[0].material == "Micro-perforated LDPE film"
    assert any("OTR 2000-10000" in step for step in response.recommendations[0].rule_trace)


@pytest.mark.parametrize("category", list(CommodityCategory))
@pytest.mark.parametrize(
    ("storage", "temperature"),
    [(StorageType.AMBIENT, 25), (StorageType.CHILLED, 4), (StorageType.FROZEN, -18)],
)
@pytest.mark.parametrize("transport_hours", [24, 150])
def test_specification_ranges_are_ordered(
    category: CommodityCategory,
    storage: StorageType,
    temperature: float,
    transport_hours: float,
) -> None:
    response = recommend(
        make_request(
            category=category,
            storage=storage,
            temperature=temperature,
            transport_hours=transport_hours,
        )
    )

    assert response.recommendations
    for item in response.recommendations:
        specs = item.specs
        for value in (specs.otr_cc_m2_day, specs.wvtr_g_m2_day, specs.thickness_micron):
            lower, upper = map(float, value.split("-"))
            assert lower < upper


@pytest.mark.parametrize(
    ("storage", "temperature", "expected"),
    [
        (StorageType.FROZEN, 40, ["outside the", "Food-safety risk"]),
        (StorageType.AMBIENT, 35, ["Food-safety risk"]),
        (StorageType.CHILLED, 5, []),
        (StorageType.CHILLED, 6, ["Food-safety risk"]),
        (StorageType.FROZEN, -18, []),
    ],
)
def test_unsafe_storage_temperatures_are_flagged(
    storage: StorageType, temperature: float, expected: list[str]
) -> None:
    warnings = recommend(chicken_request(storage, temperature)).warnings
    storage_warnings = [item for item in warnings if "shelf-life target" not in item]

    assert len(storage_warnings) == len(expected)
    for warning, text in zip(storage_warnings, expected, strict=True):
        assert text in warning


def test_fallback_never_returns_safety_excluded_materials() -> None:
    respiring = recommend(make_request())
    assert any("nearest compatible" in item.explanation for item in respiring.recommendations)
    respiring_names = {item.material for item in respiring.recommendations}
    respiring_names.update(respiring.alternatives)
    assert respiring_names == {
        "Micro-perforated LDPE film",
        "LDPE film",
        "PLA/PBAT biodegradable film",
    }

    fatty = recommend(make_request(fat=25))
    fatty_names = {item.material for item in fatty.recommendations} | set(fatty.alternatives)
    assert fatty_names == {"PLA/PBAT biodegradable film"}


def test_humidity_trace_matches_the_relaxed_moisture_limit() -> None:
    normal = recommend(make_request(humidity=60)).recommendations[0].rule_trace
    humid = recommend(make_request(humidity=90)).recommendations[0].rule_trace

    assert any("WVTR 2-20 " in step for step in normal)
    assert any("WVTR 2-24 " in step for step in humid)
    assert any("higher WVTR is acceptable" in step for step in humid)


def test_reference_mismatches_are_flagged() -> None:
    matching = recommend(make_request(name="Tomato", moisture=94.5))
    wrong_category = recommend(
        make_request(name="Tomato", moisture=94.5, category=CommodityCategory.DRY_STAPLE)
    )
    wrong_moisture = recommend(make_request(name="Tomato", moisture=30))

    assert not any("Tomato" in warning for warning in matching.warnings)
    assert any("normally fresh_produce" in warning for warning in wrong_category.warnings)
    assert any("Submitted moisture 30%" in warning for warning in wrong_moisture.warnings)


def test_gas_mix_uses_the_commodity_recipe() -> None:
    def gas_mix(name: str) -> GasMix | None:
        return recommend(make_request(name=name)).recommendations[0].specs.map_gas_mix

    assert gas_mix("Mango") == GasMix(o2_pct=4, co2_pct=7.5, n2_pct=88.5)
    assert gas_mix("Carrot") is None
    assert gas_mix("Unlisted sample") is not None


def test_sources_are_cited_and_unverified_materials_are_flagged() -> None:
    for item in recommend(make_request()).recommendations:
        assert bool(item.sources) != ("unverified" in item.explanation)


def shelf_life(
    name: str,
    category: CommodityCategory,
    moisture: float,
    storage: StorageType,
    temperature: float,
) -> RecommendationResponse:
    return recommend(
        make_request(
            name=name,
            category=category,
            moisture=moisture,
            storage=storage,
            temperature=temperature,
            respiration=0,
            transport_hours=0,
        )
    )


def test_sourced_shelf_life_matches_the_reference_at_its_temperature() -> None:
    rice = shelf_life("Rice", CommodityCategory.DRY_STAPLE, 12, StorageType.AMBIENT, 21)
    first = rice.recommendations[0]
    assert first.predicted_shelf_life_days == 730
    assert first.shelf_life_source is not None

    chicken = shelf_life("Chicken", CommodityCategory.MEAT_POULTRY, 69, StorageType.CHILLED, 4)
    assert chicken.recommendations[0].predicted_shelf_life_range_days == (1, 2)

    unlisted = recommend(make_request()).recommendations[0]
    assert unlisted.shelf_life_source is None


def test_shelf_life_falls_with_heat_and_never_grows_below_the_reference() -> None:
    def days(temperature: float) -> int:
        response = shelf_life(
            "Lentils", CommodityCategory.DRY_STAPLE, 8, StorageType.AMBIENT, temperature
        )
        return response.recommendations[0].predicted_shelf_life_days

    assert days(10) == days(21) == 365
    assert days(31) == pytest.approx(365 / (2.0**0.9 * 1.5**0.1), abs=1)


def test_reference_is_ignored_when_inputs_contradict_it() -> None:
    dried = shelf_life("Mango", CommodityCategory.FRESH_PRODUCE, 15, StorageType.AMBIENT, 25)
    assert dried.recommendations[0].shelf_life_source is None


def test_freezing_unsuitable_foods_is_flagged() -> None:
    lettuce = shelf_life("Lettuce", CommodityCategory.FRESH_PRODUCE, 94, StorageType.FROZEN, -18)
    mango = shelf_life("Mango", CommodityCategory.FRESH_PRODUCE, 83, StorageType.FROZEN, -18)

    assert any("not recommended for Lettuce" in warning for warning in lettuce.warnings)
    assert not any("Freezing" in warning for warning in mango.warnings)


@pytest.mark.parametrize(
    ("storage", "temperature", "expected"),
    [
        (StorageType.CHILLED, 4, True),
        (StorageType.CHILLED, 10, False),
        (StorageType.FROZEN, -18, False),
    ],
)
def test_chilling_injury_is_flagged(
    storage: StorageType, temperature: float, expected: bool
) -> None:
    mango = shelf_life("Mango", CommodityCategory.FRESH_PRODUCE, 83, storage, temperature)
    assert any("chilling injury" in warning for warning in mango.warnings) is expected


@pytest.mark.parametrize("respiration", [0, 2, 12])
def test_unfrozen_produce_is_never_offered_airtight_materials(respiration: float) -> None:
    for storage, temperature in ((StorageType.CHILLED, 8), (StorageType.AMBIENT, 25)):
        response = recommend(
            make_request(respiration=respiration, storage=storage, temperature=temperature)
        )
        names = {item.material for item in response.recommendations} | set(response.alternatives)
        assert names == {
            "Micro-perforated LDPE film",
            "LDPE film",
            "PLA/PBAT biodegradable film",
        }
