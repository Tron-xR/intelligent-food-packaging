# Intelligent Food Packaging Recommendation

A decision-support service for selecting food packaging materials and specifications from commodity properties, shelf-life goals, storage conditions, and transport requirements.

The initial implementation is a transparent rules-based MVP. It ranks material families, returns OTR/WVTR/thickness bands, estimates shelf life, proposes a controlled-atmosphere gas mix for respiring produce when applicable, tags sustainability attributes, and explains every result. It is deliberately designed so a learned ranking or shelf-life model can be added without replacing the API contract.

## Current capabilities

- Validates the documented commodity, requirements, and environment payload.
- Applies category, respiration, moisture, fat, pH, storage, shelf-life, humidity, and transport rules.
- Filters an editable JSON packaging-material knowledge base by storage compatibility and barrier fit.
- Returns up to three ranked recommendations with alternatives, a fit score, specifications, sustainability tags, and a rule trace.
- Estimates a shelf-life point and range using an explainable heuristic.
- Returns warnings for contradictory inputs and reduced-confidence nearest matches.
- Persists each recommendation and accepts one outcome record per recommendation through `POST /feedback`.
- Exposes `/health`, `POST /recommend`, `POST /feedback`, and `GET /recommendations` through FastAPI.
- Provides a Streamlit client that submits the validated payload to the API, displays the ranked matrix, generates traceability QR codes, records feedback, and can optionally use a local Ollama model for an explanation.
- Includes API, engine, boundary, persistence, and regression tests plus GitHub Actions CI.

## Quick start

Requires Python 3.11 or newer.

```bash
python -m venv .venv
python -m pip install -e ".[dev,ui]"
python -m uvicorn app.main:app --reload
```

On Windows, replace `python` with `py` when needed.

The API is available at `http://127.0.0.1:8000`, with interactive documentation at `http://127.0.0.1:8000/docs`.

Run the Streamlit client in a second terminal:

```bash
python -m streamlit run app.py
```

The UI reads `FOOD_PACKAGING_API_URL` when it needs a different API address. Its optional Ollama integration reads `OLLAMA_URL` and `OLLAMA_MODEL`; the rules-based API remains usable when Ollama is offline.

Or run both with Docker. The SQLite database is kept in a named volume:

```bash
docker compose build api
docker compose up -d
```

The UI is then at `http://127.0.0.1:8501`. Both ports are bound to localhost because the API has no authentication; add it before exposing the service.

The API field `confidence` is a rule-fit score, not a calibrated probability. The UI labels it "Fit score".

## Example request

```bash
curl -X POST http://127.0.0.1:8000/recommend \
  -H "Content-Type: application/json" \
  -d '{
    "commodity": {
      "name": "Tomato",
      "category": "fresh_produce",
      "moisture_content_pct": 94.5,
      "fat_content_pct": 0.2,
      "ph": 4.3,
      "respiration_rate_ml_co2_per_kg_hr": 15
    },
    "requirements": {"desired_shelf_life_days": 14},
    "environment": {
      "storage_type": "chilled",
      "storage_temp_c": 8,
      "relative_humidity_pct": 90,
      "transport_mode": "refrigerated_truck",
      "transport_duration_hr": 24
    }
  }'
```

Every returned recommendation includes a `recommendation_id`. Submit a later outcome with:

```bash
curl -X POST http://127.0.0.1:8000/feedback \
  -H "Content-Type: application/json" \
  -d '{
    "recommendation_id": "replace-with-a-returned-id",
    "actual_shelf_life_days": 13,
    "outcome_rating": "successful",
    "notes": "Pilot result recorded by the packaging team."
  }'
```

Read history, newest first, with `GET /recommendations` (`limit` up to 500, `offset`). Add `with_feedback=true` to export only recommendations that have a recorded outcome:

```bash
curl "http://127.0.0.1:8000/recommendations?with_feedback=true&limit=500"
```

The default store is `app/data/recommendations.sqlite3`. Set `FOOD_PACKAGING_DB` to use a different SQLite path; tests use an in-memory database.

## Project layout

```text
app/
  data/                 Editable material and commodity reference data
  engine.py             Rules, matching, ranking, explanations, estimates
  knowledge_base.py     JSON loading and reference lookup
  store.py              SQLite recommendation and feedback persistence
  main.py               FastAPI application and endpoints
  schemas.py            Request and response contracts
app.py                  Streamlit client for the recommendation API
tests/                  API and engine tests
 00_README.md            Original design-document index
 01–07_*.md              Architecture, data flow, agent, data, roadmap, evaluation docs
```

## Verify the project

```bash
python -m pytest -q
python -m ruff check .
python -m mypy app
```

## Data and safety

Reference data lives in `app/data/`. Each commodity and material lists its sources, which resolve through `sources.json`:

- Commodity moisture and fat come from USDA FoodData Central. Respiration comes from USDA Agriculture Handbook 66, converted from mg to mL CO2, mostly at 10 °C.
- Gas-mix recipes are midpoints of published controlled-atmosphere storage ranges. `"map_recipe": null` means no recipe is recommended or the evidence is inconclusive. Produce without the field uses a generic, unsourced rule.
- Shelf life comes from FAO storage tables for fresh produce and USDA FoodKeeper for most other foods. Warmer storage shortens it using the Q10 values in USDA Agriculture Handbook 66; colder storage never extends it. FoodKeeper describes home storage after purchase, so meat and fish figures are short.
- Foods without a `shelf_life` record, and inputs that contradict the reference, use an unsourced category estimate. The response field `shelf_life_source` is then `null`.
- `lowest_safe_temp_c` is the lower end of the chilling-injury limit in USDA Agriculture Handbook 66. Unfrozen storage below it adds a warning.
- OTR is at about 23 °C and WVTR at 38 °C/90% RH. Each material's `barrier_basis` gives the test conditions and any scaling.
- Micro-perforated LDPE, paper laminate, the ready-to-eat meal composition, and all rule thresholds are still unsourced estimates. So are material thickness ranges, cost tiers and compatibility flags.

The material ranges and rule thresholds are an engineering starting point for product development, not validated commercial specifications. Before using a recommendation for procurement, shelf-life claims, or food-safety decisions, have a qualified packaging or food-safety professional review the material data, process conditions, testing methods, and applicable regulations. Do not expose this service as a certified replacement for expert or regulatory review.

## Next development slices

1. Have an expert review the reference data and source the remaining estimates.
2. Add an expert-agreed golden set of recommendations and run it in CI.
3. Add a calibrated shelf-life model trained on literature and pilot outcomes.
4. Add a material-ranking model as a re-ranking layer over the hard rule filters.
5. Add authenticated recommendation history and feedback analytics to the web dashboard.
