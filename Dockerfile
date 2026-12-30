FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY app ./app
COPY app.py ./

RUN python -m pip install --no-cache-dir ".[ui]"

ENV FOOD_PACKAGING_DB=/data/recommendations.sqlite3
VOLUME /data

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
