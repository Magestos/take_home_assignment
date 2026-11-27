FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 POETRY_VIRTUALENVS_CREATE=false
RUN pip install --no-cache-dir 'poetry>=2,<3'
COPY pyproject.toml ./
COPY alembic.ini ./
COPY migrations ./migrations
COPY ledger ./ledger
RUN useradd --system --no-create-home ledger

FROM base AS verify
RUN poetry install --no-interaction --no-ansi --with lint
COPY tests ./tests
USER ledger
CMD ["pytest", "-p", "no:cacheprovider"]

FROM base AS runtime
RUN poetry install --no-interaction --no-ansi --only main
USER ledger
CMD ["uvicorn", "ledger.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
