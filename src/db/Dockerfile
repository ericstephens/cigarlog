# Migration image: runs `alembic upgrade head` against DATABASE_URL.
# Run as a one-off ECS task (see src/infra/ecs.tf, family "<app>-migrate")
# with the schema-owner credentials, before deploying a new API version.
FROM python:3.12-slim

WORKDIR /db

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY models/ ./models/

RUN useradd --no-create-home --shell /bin/false migrator
USER migrator

CMD ["alembic", "upgrade", "head"]
