FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m linkly && mkdir logs && chown linkly logs
COPY alembic.ini .
COPY app app
USER linkly
EXPOSE 8000
CMD ["sh","-c","python -m app.migrate && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
