FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY src/ingestion/inspect_slopp.py src/ingestion/inspect_slopp.py
ENTRYPOINT ["python", "-B", "-m", "src.ingestion.inspect_slopp"]
