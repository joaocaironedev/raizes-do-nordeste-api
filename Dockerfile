FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Usuário sem privilégios de root dentro do container
RUN useradd --create-home api && chown -R api /app
USER api

EXPOSE 8000
# Aplica as migrations, carrega o seed (só se o banco estiver vazio) e sobe a API
CMD ["sh", "-c", "alembic upgrade head && python -m app.infrastructure.db.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2"]
