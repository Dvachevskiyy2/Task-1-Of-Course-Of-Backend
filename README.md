# Компьютерный клуб

API на Django. Данные хранятся в памяти и сбрасываются при перезапуске.

Запуск:

```bash
uv run --locked python manage.py runserver
```

Юнит-тесты:

```bash
uv run --locked python -m unittest -v
```

Для проверки API запустите сервер и в отдельном терминале выполните `bash requests.sh`. Скрипт рассчитан на свежий запуск сервера.
