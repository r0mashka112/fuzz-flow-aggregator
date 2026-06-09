# Fuzz Flow — Aggregator

Сервис агрегации данных для системы распределённого фаззинга. Опрашивает MinIO, собирает метрики и краши от воркеров, отправляет в Backend.

## Зона ответственности

Агрегатор не запускает фаззеры и не управляет воркерами. Задачи:

- периодический опрос MinIO на наличие новых данных
- чтение метрик сессий и воркеров из объектного хранилища
- дедупликация крашей по SHA256-хэшу
- синхронизация данных с Backend через REST API

## Поток данных

MinIO → Aggregator → Backend API

1. Воркеры пишут результаты в MinIO (метрики, статусы, краши)
2. Агрегатор сканирует MinIO по расписанию
3. Обрабатывает и нормализует данные
4. Отправляет в Backend

## Структура данных в MinIO

Агрегатор ожидает следующую структуру объектов в бакете:

```
projects/{project_id}/sessions/session_{session_id}/
├── session.json              # статус и метаданные сессии
├── metrics.json              # суммарные метрики фаззинга
├── workers/
    └── worker_{id}/
        ├── stats.json        # статистика выполнения
        ├── status.json       # статус воркера
        └── crashes/
            └── crash_{id}/
                ├── metadata.json   # тип краша
                ├── sanitizer.log   # вывод санитайзера
                └── input.bin       # входные данные
```

## Технологии

- Python 3.14+
- aiohttp (асинхронные HTTP-запросы к Backend)
- minio (клиент для объектного хранилища)
- pydantic-settings (конфигурация через переменные окружения)
- Poetry

## Конфигурация

Настройки загружаются из `.env` или переменных окружения. Пример файла: `.env.example`.

| Переменная         | По умолчанию            | Описание                            |
|--------------------|-------------------------|-------------------------------------|
| `MINIO_ENDPOINT`   | `localhost:9000`        | Адрес MinIO                         |
| `MINIO_ACCESS_KEY` | `minioadmin`            | Ключ доступа MinIO                  |
| `MINIO_SECRET_KEY` | `minioadmin`            | Секретный ключ MinIO                |
| `MINIO_BUCKET`     | `fuzz-results`          | Бакет с результатами                |
| `MINIO_SECURE`     | `false`                 | Использовать HTTPS для MinIO        |
| `BACKEND_URL`      | `http://localhost:8000` | Базовый URL Backend API             |
| `BACKEND_API_KEY`  | —                       | API-ключ для аутентификации (опц.)  |
| `POLL_INTERVAL`    | `1`                     | Интервал опроса MinIO (секунды)     |
| `LOG_LEVEL`        | `INFO`                  | Уровень логирования                 |

## Установка и запуск

```bash
poetry install
poetry run python -m app.main
```

Или через Make:

```bash
make install
make run
```

## Разработка

```bash
make lint     # ruff check
make format   # ruff format
```
