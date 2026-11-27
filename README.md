# Задачи

Веб-приложение со списком дел: страница в браузере и JSON API. Один процесс Python и файл SQLite.

## Локальный запуск

Нужен Python 3.12 или новее.

Windows:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Linux и macOS:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Откройте http://127.0.0.1:8080

## Процесс

- Команда запуска: `python app.py` (сервер Waitress). При `DEV=1` вместо него поднимается сервер Flask с перезапуском после правки `app.py`
- Адрес `0.0.0.0`, порт из переменной `PORT` (по умолчанию `8080`)
- База: `DATABASE_PATH` или файл `data/tasks.db` рядом с `app.py`. Процессу нужна запись в этот файл
- Зависимости ставятся в окружение Python командой `pip install -r requirements.txt`. Это чистый Python, каталог проекта пакеты не хранит
- `requirements.txt` лежит в корне и меняется отдельно от кода, поэтому установку зависимостей можно кэшировать отдельно от исходников
- Шаблоны и файлы из `static/` читаются с диска на каждый запрос. При `DEV=1` процесс перечитывает `app.py` после сохранения
- Пути к шаблонам, стилям и базе считаются от `app.py`, текущий каталог может быть любым

Этого достаточно, чтобы собрать один образ: слой с зависимостями, слой с кодом, команда `python app.py`.

## Интерфейс

- добавить задачу, отметить готовой, удалить
- фильтры «Все», «Открытые», «Готовые»

## API

`GET /health` — `{"status": "ok"}`, заодно проверяет, что база открывается.

`GET /api/tasks`

`POST /api/tasks` с телом `{"title": "Купить молоко"}`

`POST /api/tasks/<id>/toggle`

`DELETE /api/tasks/<id>`
