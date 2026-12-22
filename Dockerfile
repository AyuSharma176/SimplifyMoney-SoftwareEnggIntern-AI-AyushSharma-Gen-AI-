FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GOLD_HOST=0.0.0.0
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt \
    && useradd -m aurum && mkdir data && chown aurum data
COPY . .
USER aurum
EXPOSE 8000
CMD ["python", "run.py"]
