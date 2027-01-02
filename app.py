from __future__ import annotations

import hmac
import json
import os
import time
from io import BytesIO
from typing import Any

import qrcode
import requests
import streamlit as st

from app.knowledge_base import COMMODITY_REFERENCE, MATERIALS

API_BASE_URL = os.getenv("FOOD_PACKAGING_API_URL", "http://127.0.0.1:8000").rstrip("/")
API_KEY = os.getenv("FOOD_PACKAGING_API_KEY", "")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3-coder")

CATEGORY_OPTIONS = {
    "Fresh produce": "fresh_produce",
    "Dairy": "dairy",
    "Dry staple / processed": "dry_staple",
    "Meat / poultry": "meat_poultry",
    "Bakery": "bakery",
    "Oil / fat rich": "oil_fat_rich",
    "Ready-to-eat": "ready_to_eat",
}

RESPIRATION_OPTIONS = {
    "None / non-respiring": 0.0,
    "Low (<10 mL CO2/kg-h)": 7.5,
    "Moderate (10-20 mL CO2/kg-h)": 15.0,
    "High (20-40 mL CO2/kg-h)": 30.0,
    "Extremely high (>40 mL CO2/kg-h)": 50.0,
}

STORAGE_OPTIONS = {
    "Ambient (20-28 C)": ("ambient", 25.0),
    "Chilled (2-8 C)": ("chilled", 5.0),
    "Frozen (-18 C or below)": ("frozen", -18.0),
}

CUSTOM_COMMODITY = "Custom commodity"
CUSTOM_DEFAULTS: dict[str, Any] = {
    "name": "",
    "category": "fresh_produce",
    "moisture_content_pct": 65.0,
    "fat_content_pct": 5.0,
    "ph": 5.5,
    "respiration_rate_ml_co2_per_kg_hr": 0.0,
}

TRANSPORT_OPTIONS = {
    "Local transit": "local_delivery",
    "Refrigerated truck": "refrigerated_truck",
    "Long-haul road": "ambient_truck",
    "Export / sea freight": "sea_freight",
}


def build_request_payload(
    *,
    commodity_name: str,
    category: str,
    desired_shelf_life: int,
    moisture: float,
    fat_content: float,
    ph_level: float,
    respiration: float,
    storage_type: str,
    storage_temp_c: float,
    relative_humidity_pct: float,
    transport_mode: str,
    transport_duration_hr: float,
) -> dict[str, Any]:
    return {
        "commodity": {
            "name": commodity_name,
            "category": category,
            "moisture_content_pct": moisture,
            "fat_content_pct": fat_content,
            "ph": ph_level,
            "respiration_rate_ml_co2_per_kg_hr": respiration,
        },
        "requirements": {"desired_shelf_life_days": desired_shelf_life},
        "environment": {
            "storage_type": storage_type,
            "storage_temp_c": storage_temp_c,
            "relative_humidity_pct": relative_humidity_pct,
            "transport_mode": transport_mode,
            "transport_duration_hr": transport_duration_hr,
        },
    }


def fetch_recommendation(payload: dict[str, Any]) -> dict[str, Any]:
    response = requests.post(
        f"{API_BASE_URL}/recommend",
        json=payload,
        headers={"X-API-Key": API_KEY},
        timeout=(5, 30),
    )
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict):
        raise ValueError("The recommendation API returned an invalid response.")
    return result


def submit_feedback(payload: dict[str, Any]) -> dict[str, Any]:
    response = requests.post(
        f"{API_BASE_URL}/feedback",
        json=payload,
        headers={"X-API-Key": API_KEY},
        timeout=(5, 30),
    )
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict):
        raise ValueError("The feedback API returned an invalid response.")
    return result


def fetch_open_recommendations() -> list[dict[str, Any]]:
    """Return saved recommendations that have no outcome yet, newest first."""
    # shortcut: looks at the newest 500 only, add paging when a pilot outlives them
    response = requests.get(
        f"{API_BASE_URL}/recommendations",
        params={"limit": 500},
        headers={"X-API-Key": API_KEY},
        timeout=(5, 30),
    )
    response.raise_for_status()
    return [record for record in response.json() if record["feedback"] is None]


def generate_qr(payload: dict[str, Any]) -> bytes:
    code = qrcode.QRCode(version=1, box_size=5, border=2)
    code.add_data(json.dumps(payload, ensure_ascii=False))
    code.make(fit=True)
    image = code.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def generate_ollama_report(
    payload: dict[str, Any],
    recommendation_response: dict[str, Any],
    language: str,
) -> str:
    context = json.dumps(MATERIALS, ensure_ascii=False)
    request_context = json.dumps(payload, ensure_ascii=False)
    response_context = json.dumps(recommendation_response, ensure_ascii=False)
    prompt = (
        "You are a food packaging decision-support assistant. Explain the supplied rule-based "
        "recommendation for a non-technical user. Do not claim certification, regulatory approval, "
        "or laboratory validation. Use the requested language. "
        f"Language: {language}. Material context: {context}. "
        f"User request: {request_context}. API result: {response_context}."
    )
    chunks: list[str] = []
    with requests.post(
        OLLAMA_URL,
        json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": True},
        stream=True,
        timeout=(15, 300),
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(chunk, dict) and isinstance(chunk.get("response"), str):
                chunks.append(chunk["response"])
    return "".join(chunks)


def _recommendation_rows(recommendations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for recommendation in recommendations:
        specs = recommendation["specs"]
        sustainability = recommendation["sustainability"]
        rows.append(
            {
                "material": recommendation["material"],
                "fit_score": f"{float(recommendation['confidence']):.0%}",
                "OTR": specs["otr_cc_m2_day"],
                "WVTR": specs["wvtr_g_m2_day"],
                "thickness_um": specs["thickness_micron"],
                "predicted_days": recommendation["predicted_shelf_life_days"],
                "recyclable": sustainability["recyclable"],
                "biodegradable": sustainability["biodegradable"],
            }
        )
    return rows


def _qr_payload(
    request_payload: dict[str, Any],
    recommendation_response: dict[str, Any],
) -> dict[str, Any]:
    return {
        "project": "intelligent-food-packaging",
        "request": request_payload,
        "recommendation_ids": [
            item["recommendation_id"]
            for item in recommendation_response.get("recommendations", [])
        ],
        "model_version": recommendation_response.get("model_version"),
        "notice": recommendation_response.get("disclaimer"),
    }


def render_results(
    request_payload: dict[str, Any],
    recommendation_response: dict[str, Any],
    language: str,
) -> None:
    recommendations = recommendation_response.get("recommendations", [])
    if not recommendations:
        st.warning("No packaging recommendation was returned for this input.")
        return

    for warning in recommendation_response.get("warnings", []):
        st.warning(warning)

    left, right = st.columns([2.5, 1])
    with left:
        st.subheader("Ranked recommendation matrix")
        st.dataframe(
            _recommendation_rows(recommendations),
            use_container_width=True,
            hide_index=True,
        )
        for index, recommendation in enumerate(recommendations, start=1):
            st.markdown(f"#### {index}. {recommendation['material']}")
            shortest, longest = recommendation["predicted_shelf_life_range_days"]
            st.write(
                f"Fit score: {float(recommendation['confidence']):.0%} | "
                f"Predicted shelf life: {recommendation['predicted_shelf_life_days']} days "
                f"(range {shortest}-{longest})"
            )
            st.json(recommendation["specs"])
            st.info(recommendation["explanation"])
            shelf_life_source = recommendation.get("shelf_life_source")
            st.caption(f"Shelf-life data: {shelf_life_source or 'unsourced category estimate'}")
            for source in recommendation.get("sources", []):
                st.caption(f"Barrier data: {source}")

    with right:
        st.subheader("Traceability QR")
        qr_image = generate_qr(_qr_payload(request_payload, recommendation_response))
        st.image(qr_image, caption="Recommendation and input traceability payload")
        st.download_button(
            label="Download traceability QR",
            data=qr_image,
            file_name=f"{request_payload['commodity']['name']}_packaging_qr.png",
            mime="image/png",
        )

    st.subheader("Optional AI explanation")
    if st.button("Generate Ollama narrative", key="generate_ollama"):
        try:
            report = generate_ollama_report(request_payload, recommendation_response, language)
            st.markdown(report or "The local model returned no text.")
        except requests.RequestException as error:
            st.error(f"Ollama is unavailable: {error}")
        except ValueError as error:
            st.error(f"Ollama returned invalid data: {error}")

    st.subheader("Record pilot outcome")
    render_feedback_form(
        "feedback_form",
        {
            item["recommendation_id"]: f"{item['material']} ({item['recommendation_id'][:8]})"
            for item in recommendations
        },
    )


def render_saved_feedback() -> None:
    if not st.toggle("Record an outcome for an earlier recommendation"):
        return
    try:
        records = fetch_open_recommendations()
    except (requests.RequestException, ValueError) as error:
        st.error(f"Saved recommendations are unavailable: {error}")
        return
    if not records:
        st.info("No saved recommendation is waiting for an outcome.")
        return
    labels = {}
    for record in records:
        item = record["recommendation"]
        labels[item["recommendation_id"]] = (
            f"{record['created_at'][:10]} {record['request']['commodity']['name']}: "
            f"{item['material']} ({item['recommendation_id'][:8]})"
        )
    render_feedback_form("saved_feedback_form", labels)


def render_feedback_form(key: str, labels: dict[str, str]) -> None:
    with st.form(key):
        recommendation_id = st.selectbox(
            "Recommendation",
            options=list(labels),
            format_func=lambda value: labels[value],
        )
        actual_shelf_life = st.number_input(
            "Observed shelf life (days)",
            min_value=0,
            max_value=3650,
            value=None,
            step=1,
            placeholder="Leave blank if not measured",
        )
        outcome = st.selectbox("Outcome", ["successful", "partial", "unsuccessful"])
        notes = st.text_area("Notes", max_chars=2000)
        submitted = st.form_submit_button("Save feedback", type="primary")
    if submitted:
        try:
            result = submit_feedback(
                {
                    "recommendation_id": recommendation_id,
                    "actual_shelf_life_days": actual_shelf_life,
                    "outcome_rating": outcome,
                    "notes": notes or None,
                }
            )
        except requests.RequestException as error:
            st.error(f"Feedback could not be saved: {error}")
        else:
            st.success(f"Feedback recorded as {result['feedback_id']}.")


def signed_in() -> bool:
    password = os.getenv("FOOD_PACKAGING_UI_PASSWORD")
    if not password or st.session_state.get("signed_in"):
        return True
    with st.form("sign_in"):
        entered = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        if hmac.compare_digest(entered.encode(), password.encode()):
            st.session_state["signed_in"] = True
            st.rerun()
        time.sleep(1)
        st.error("Incorrect password.")
    return False


def main() -> None:
    st.set_page_config(page_title="MoFPI Smart Packaging Engine", layout="wide")
    st.title("Intelligent Food Packaging Recommendation System")
    st.caption(
        "Rules-based recommendation with optional local Ollama explanation and traceability QR"
    )
    if not signed_in():
        return

    # Outside the form so the defaults update before the user submits.
    reference_name = st.selectbox(
        "Prefill from reference commodity",
        [CUSTOM_COMMODITY, *(record["name"] for record in COMMODITY_REFERENCE)],
    )
    defaults = next(
        (record for record in COMMODITY_REFERENCE if record["name"] == reference_name),
        CUSTOM_DEFAULTS,
    )
    storage_label = st.selectbox("Storage condition", list(STORAGE_OPTIONS))
    storage_type, default_storage_temp = STORAGE_OPTIONS[storage_label]

    with st.form("packaging_input_form"):
        first, second, third = st.columns(3)
        with first:
            st.subheader("Commodity")
            commodity_name = st.text_input(
                "Food commodity",
                value=defaults["name"],
                key=f"name_{reference_name}",
                placeholder="e.g., Guava, paneer, rice",
            )
            category_label = st.selectbox(
                "Category",
                list(CATEGORY_OPTIONS),
                index=list(CATEGORY_OPTIONS.values()).index(defaults["category"]),
                key=f"category_{reference_name}",
            )
            desired_shelf_life = int(
                st.number_input("Target shelf life (days)", min_value=1, max_value=3650, value=14)
            )
            language = st.selectbox("Explanation language", ["English", "Hindi", "Marathi"])
        with second:
            st.subheader("Physical properties")
            moisture = float(
                st.slider(
                    "Moisture content (%)",
                    0.0,
                    100.0,
                    float(defaults["moisture_content_pct"]),
                    step=0.1,
                    key=f"moisture_{reference_name}",
                )
            )
            fat_content = float(
                st.slider(
                    "Oil/fat content (%)",
                    0.0,
                    100.0,
                    float(defaults["fat_content_pct"]),
                    step=0.1,
                    key=f"fat_{reference_name}",
                )
            )
            ph_level = float(
                st.number_input(
                    "pH",
                    min_value=0.0,
                    max_value=14.0,
                    value=float(
                        CUSTOM_DEFAULTS["ph"] if defaults["ph"] is None else defaults["ph"]
                    ),
                    step=0.1,
                    key=f"ph_{reference_name}",
                )
            )
            if defaults["ph"] is None:
                st.caption("No reference pH for this commodity; the default is shown.")
            respiration_options = dict(RESPIRATION_OPTIONS)
            reference_rate = float(defaults["respiration_rate_ml_co2_per_kg_hr"])
            if reference_rate > 0:
                label = f"Reference value ({reference_rate:g} mL CO2/kg-h)"
                respiration_options = {label: reference_rate, **RESPIRATION_OPTIONS}
            respiration_label = st.selectbox(
                "Respiration rate",
                list(respiration_options),
                key=f"respiration_{reference_name}",
            )
        with third:
            st.subheader("Environment and logistics")
            storage_temp_c = float(
                st.number_input(
                    "Storage temperature (C)",
                    min_value=-60.0,
                    max_value=60.0,
                    value=default_storage_temp,
                    step=0.5,
                    key=f"storage_temp_{storage_type}",
                )
            )
            relative_humidity = float(st.slider("Relative humidity (%)", 0.0, 100.0, 85.0))
            transport_label = st.selectbox("Transport mode", list(TRANSPORT_OPTIONS))
            transport_duration_hr = float(
                st.number_input(
                    "Transport duration (hours)",
                    min_value=0.0,
                    max_value=8760.0,
                    value=24.0,
                )
            )
        submitted = st.form_submit_button("Generate packaging specification", type="primary")

    if submitted:
        if not commodity_name.strip():
            st.warning("Enter a commodity name before generating a recommendation.")
        else:
            payload = build_request_payload(
                commodity_name=commodity_name.strip(),
                category=CATEGORY_OPTIONS[category_label],
                desired_shelf_life=desired_shelf_life,
                moisture=moisture,
                fat_content=fat_content,
                ph_level=ph_level,
                respiration=respiration_options[respiration_label],
                storage_type=storage_type,
                storage_temp_c=storage_temp_c,
                relative_humidity_pct=relative_humidity,
                transport_mode=TRANSPORT_OPTIONS[transport_label],
                transport_duration_hr=transport_duration_hr,
            )
            try:
                recommendation_response = fetch_recommendation(payload)
            except (requests.RequestException, ValueError) as error:
                st.error(f"Recommendation API unavailable: {error}")
            else:
                st.session_state["recommendation_request"] = payload
                st.session_state["recommendation_response"] = recommendation_response
                st.session_state["report_language"] = language

    request_payload = st.session_state.get("recommendation_request")
    recommendation_response = st.session_state.get("recommendation_response")
    if isinstance(request_payload, dict) and isinstance(recommendation_response, dict):
        render_results(
            request_payload,
            recommendation_response,
            str(st.session_state.get("report_language", "English")),
        )
    render_saved_feedback()


if __name__ == "__main__":
    main()
