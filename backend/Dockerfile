FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home --user-group --uid 10001 integratex
COPY --chown=integratex:integratex app ./app
COPY --chown=integratex:integratex migrations ./migrations
COPY --chown=integratex:integratex alembic.ini .
COPY --chown=integratex:integratex scripts ./scripts
USER integratex

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
