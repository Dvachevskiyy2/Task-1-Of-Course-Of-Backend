# Компьютерный клуб

API на Django с PostgreSQL 18.

Запуск:

```bash
docker compose up -d --wait db
uv run --locked python manage.py runserver
```

Django применяет миграции при запуске. Для своей базы можно задать `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER` и `POSTGRES_PASSWORD`.

Юнит-тесты:

```bash
uv run --locked python -m unittest -v
```

Для проверки API на пустой базе запустите в отдельном терминале `bash requests.sh`.
