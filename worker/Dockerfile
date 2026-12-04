FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY worker/tasks.py ./worker/
COPY shared/ shared/
COPY preprocessor.py .
COPY chunking.py .
COPY llm_adapter.py .
COPY quality/ quality/


CMD ["celery", "-A", "worker.tasks", "worker", "--loglevel=info"]