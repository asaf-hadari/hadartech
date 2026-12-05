FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY meeting_scribe ./meeting_scribe
ENV DATABASE_PATH=/data/meeting_scribe.db
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "meeting_scribe.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
