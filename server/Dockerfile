FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY foodlogger ./foodlogger
ENV FOODLOGGER_HOST=0.0.0.0
ENV FOODLOGGER_PORT=8787
ENV FOODLOGGER_DATA_DIR=/data
ENV STT_PROVIDER=local
ENV STT_MODEL=small
EXPOSE 8787
VOLUME ["/data"]
CMD ["python", "-m", "foodlogger", "serve"]
