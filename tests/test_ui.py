import importlib.util
from pathlib import Path
from typing import Any
from unittest.mock import Mock

from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from app.main import app as api_app

spec = importlib.util.spec_from_file_location("packaging_ui", Path(__file__).parents[1] / "app.py")
assert spec is not None and spec.loader is not None
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


def sample_payload() -> dict[str, Any]:
    return ui.build_request_payload(
        commodity_name="Tomato",
        category="fresh_produce",
        desired_shelf_life=14,
        moisture=94.5,
        fat_content=0.2,
        ph_level=4.3,
        respiration=15.0,
        storage_type="chilled",
        storage_temp_c=8.0,
        relative_humidity_pct=90.0,
        transport_mode="refrigerated_truck",
        transport_duration_hr=24.0,
    )


def test_ui_payload_is_accepted_by_recommendation_api() -> None:
    response = TestClient(api_app).post("/recommend", json=sample_payload())

    assert response.status_code == 200
    result = response.json()
    assert result["recommendations"]


def test_fetch_recommendation_uses_configured_api_endpoint(monkeypatch: Any) -> None:
    response = Mock()
    response.json.return_value = {"recommendations": [], "warnings": []}
    calls: list[tuple[Any, ...]] = []

    def fake_post(
        url: str,
        *,
        json: dict[str, Any],
        headers: dict[str, str],
        timeout: tuple[int, int],
    ) -> Mock:
        calls.append((url, json, headers, timeout))
        return response

    monkeypatch.setattr(ui.requests, "post", fake_post)
    monkeypatch.setattr(ui, "API_KEY", "test-key")
    payload = sample_payload()

    result = ui.fetch_recommendation(payload)

    assert result == {"recommendations": [], "warnings": []}
    assert calls == [(f"{ui.API_BASE_URL}/recommend", payload, {"X-API-Key": "test-key"}, (5, 30))]
    response.raise_for_status.assert_called_once_with()


def field(widgets: Any, label: str) -> Any:
    return next(widget for widget in widgets if widget.label == label)


def open_page(monkeypatch: Any) -> tuple[AppTest, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []
    api = TestClient(api_app)

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: Any) -> Any:
        sent.append(json)
        return api.post(url.removeprefix(ui.API_BASE_URL), json=json, headers=headers)

    def fake_get(
        url: str, *, params: dict[str, Any], headers: dict[str, str], timeout: Any
    ) -> Any:
        return api.get(url.removeprefix(ui.API_BASE_URL), params=params, headers=headers)

    monkeypatch.setattr(ui.requests, "post", fake_post)
    monkeypatch.setattr(ui.requests, "get", fake_get)
    page = AppTest.from_file(str(Path(__file__).parents[1] / "app.py")).run(timeout=30)
    return page, sent


def test_reference_prefill_and_blank_observed_shelf_life(monkeypatch: Any) -> None:
    page, sent = open_page(monkeypatch)
    field(page.selectbox, "Prefill from reference commodity").set_value("Tomato").run(timeout=30)
    field(page.button, "Generate packaging specification").click().run(timeout=30)

    assert not page.exception
    assert sent[0]["commodity"] == {
        "name": "Tomato",
        "category": "fresh_produce",
        "moisture_content_pct": 94.5,
        "fat_content_pct": 0.2,
        "ph": 4.6,
        "respiration_rate_ml_co2_per_kg_hr": 7.9,
    }

    field(page.button, "Save feedback").click().run(timeout=30)

    assert not page.exception
    assert sent[1]["actual_shelf_life_days"] is None
    assert any("Feedback recorded" in message.value for message in page.success)


def test_outcome_can_be_recorded_in_a_later_session(monkeypatch: Any) -> None:
    saved = TestClient(api_app).post("/recommend", json=sample_payload()).json()
    saved_id = saved["recommendations"][0]["recommendation_id"]
    page, sent = open_page(monkeypatch)
    field(page.toggle, "Record an outcome for an earlier recommendation").set_value(True).run(
        timeout=30
    )
    field(page.selectbox, "Recommendation").set_value(saved_id)
    field(page.number_input, "Observed shelf life (days)").set_value(8)
    field(page.button, "Save feedback").click().run(timeout=30)

    assert not page.exception
    assert sent[0]["recommendation_id"] == saved_id
    assert sent[0]["actual_shelf_life_days"] == 8
    assert any("Feedback recorded" in message.value for message in page.success)
    assert saved_id not in {
        record["recommendation"]["recommendation_id"] for record in ui.fetch_open_recommendations()
    }


def test_ui_submits_the_typed_frozen_temperature(monkeypatch: Any) -> None:
    page, sent = open_page(monkeypatch)
    storage = field(page.selectbox, "Storage condition")
    storage.set_value("Frozen (-18 C or below)").run(timeout=30)
    temperature = field(page.number_input, "Storage temperature (C)")
    assert temperature.value == -18.0

    temperature.set_value(-30.0)
    field(page.text_input, "Food commodity").set_value("Peas")
    field(page.button, "Generate packaging specification").click().run(timeout=30)

    assert not page.exception
    assert sent[0]["environment"]["storage_type"] == "frozen"
    assert sent[0]["environment"]["storage_temp_c"] == -30.0


def test_ui_password_hides_the_form_until_it_is_correct(monkeypatch: Any) -> None:
    monkeypatch.setenv("FOOD_PACKAGING_UI_PASSWORD", "test-password")
    page, _ = open_page(monkeypatch)
    assert [button.label for button in page.button] == ["Sign in"]

    field(page.text_input, "Password").set_value("wrong")
    field(page.button, "Sign in").click().run(timeout=30)
    assert [button.label for button in page.button] == ["Sign in"]
    assert page.error

    field(page.text_input, "Password").set_value("test-password")
    field(page.button, "Sign in").click().run(timeout=30)
    assert field(page.button, "Generate packaging specification")


def test_qr_payload_contains_recommendation_traceability() -> None:
    request_payload = sample_payload()
    recommendation_response = {
        "recommendations": [{"recommendation_id": "rec-123"}],
        "model_version": "rules-v1",
        "disclaimer": "Engineering starting point.",
    }

    qr_payload = ui._qr_payload(request_payload, recommendation_response)
    qr_image = ui.generate_qr(qr_payload)

    assert qr_payload["recommendation_ids"] == ["rec-123"]
    assert qr_image.startswith(b"\x89PNG\r\n\x1a\n")
