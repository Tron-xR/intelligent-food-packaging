# Intelligent Food Packaging Recommendation

Recommends food packaging materials and specifications from a food's properties, target shelf life, storage conditions and transport. Every result shows its reasoning, warnings and data sources.

Created and maintained by [Tron-xR](https://github.com/Tron-xR).

> **Decision support only.** The rules and several material values have not been expert-reviewed. Have a qualified packaging or food-safety professional check any result before commercial use.

## Features

- Ranks up to three packaging materials with OTR, WVTR and thickness ranges, a fit score and alternatives.
- Estimates shelf life with a day range, and suggests a gas mix for fresh produce where suitable.
- Warns about missed shelf-life targets, unsafe temperatures, chilling injury and contradictory inputs.
- Prefills the form from 63 reference commodities.
- Creates traceability QR codes, saves recommendations and records pilot outcomes.
- Optionally explains results in English, Hindi or Marathi through a local Ollama model.

## Quick start

Requires Python 3.11 or newer. On Windows, use `py` instead of `python` if needed.

```bash
python -m pip install -e ".[dev,ui]"
python -m uvicorn app.main:app --reload
```

In a second terminal:

```bash
python -m streamlit run app.py
```

If Streamlit asks for an email on first run, press Enter to skip it.

- App: `http://localhost:8501`
- API documentation: `http://127.0.0.1:8000/docs`

### Docker

```bash
docker compose build api
docker compose up -d
```

This runs the API and app and keeps the database in a named volume. Both ports are bound to localhost because the API has no authentication. Add it before exposing the service.

## API

| Endpoint | Purpose |
|---|---|
| `GET /health` | Service status |
| `POST /recommend` | Get and save recommendations |
| `POST /feedback` | Record one outcome per recommendation |
| `GET /recommendations` | Read history; supports `limit`, `offset` and `with_feedback=true` |

Example body for `POST /recommend`:

```json
{
  "commodity": {
    "name": "Tomato",
    "category": "fresh_produce",
    "moisture_content_pct": 94.5,
    "fat_content_pct": 0.2,
    "ph": 4.6,
    "respiration_rate_ml_co2_per_kg_hr": 7.9
  },
  "requirements": {"desired_shelf_life_days": 7},
  "environment": {
    "storage_type": "chilled",
    "storage_temp_c": 8,
    "relative_humidity_pct": 90,
    "transport_mode": "refrigerated_truck",
    "transport_duration_hr": 24
  }
}
```

The response field `confidence` is a rule-fit score, not a probability.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `FOOD_PACKAGING_DB` | `app/data/recommendations.sqlite3` | SQLite path |
| `FOOD_PACKAGING_API_URL` | `http://127.0.0.1:8000` | API address used by the app |
| `OLLAMA_URL` | `http://127.0.0.1:11434/api/generate` | Ollama endpoint |
| `OLLAMA_MODEL` | `qwen3-coder` | Ollama model |

## Project layout

```text
app/
  data/               Commodity, material and source data
  engine.py           Rules, ranking, estimates and explanations
  knowledge_base.py   Data loading and lookup
  main.py             API endpoints
  schemas.py          Request and response models
  store.py            SQLite storage
app.py                Streamlit app
tests/                Automated tests
```

Design documents are indexed in [00_README.md](00_README.md).

## Checks

```bash
python -m pytest -q
python -m ruff check .
python -m mypy app
```

## Data and limits

Records in `app/data/` cite their sources through `sources.json`.

- **Composition and respiration:** USDA FoodData Central and USDA Agriculture Handbook 66. Respiration is converted from mg to mL CO2, mostly at 10 °C.
- **Shelf life:** FAO storage tables for produce and USDA FoodKeeper for most other foods. Warmer storage shortens it using Handbook 66 Q10 values; colder storage never extends it. FoodKeeper describes home storage, so meat and fish figures are short.
- **Missing or contradictory data:** the engine uses an unsourced category estimate, and `shelf_life_source` is `null`.
- **Gas mixes:** midpoints of published storage ranges. `"map_recipe": null` means none is advised or the evidence is inconclusive. Produce without the field uses a generic, unsourced rule.
- **Chilling injury:** `lowest_safe_temp_c` is the lower end of the Handbook 66 limit.
- **Barrier values:** OTR is at about 23 °C and WVTR at 38 °C/90% RH. See each material's `barrier_basis` for test conditions and scaling.
- **Still unsourced:** micro-perforated LDPE and paper laminate barrier values, the ready-to-eat meal composition, all rule thresholds, and material thickness ranges, cost tiers and compatibility flags.

## Roadmap

1. Expert review of the data and rules, with agreed test cases in CI.
2. Supplier data for the unverified materials.
3. Pilot outcomes, then a calibrated shelf-life and ranking model.
4. Authentication and a feedback dashboard.
