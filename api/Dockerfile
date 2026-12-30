FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt requirements-mlflow.txt requirements-api.txt ./
RUN python -m pip install --no-cache-dir -r requirements-api.txt
COPY src src
COPY api api
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
