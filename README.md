# Backend платформы учебных материалов

MVP монолитного API для учителя. Python 3.12, FastAPI, асинхронный SQLAlchemy 2,
PostgreSQL 17, MinIO, Redis 7 и отдельный Celery worker. Демонстрационная
HTML-страница находится в `frontend/`; генерация работает через тестовый
адаптер или Cloud.ru.

Страница доступна через API по `http://localhost:8000/`. Форма входа позволяет
создать аккаунт; после регистрации пользователь входит автоматически.
Авторизация и иерархия классов, предметов и тем используют серверное API.
Документы редактора
сохраняются в состоянии темы на сервере. В серверных темах источники загружаются
в MinIO, а генерация шести типов материалов и чат ассистента вызывают API.
Команды на изменение готового артефакта проходят через ИИ-редактор и сохраняют
новую ревизию. Опубликованные страницы хранятся на сервере: публичная ссылка
открывается без входа, режим «Только для меня» требует входа владельца.
Экспорт PDF/DOCX формируется и скачивается в браузере.
Ручные правки артефактов сохраняются после паузы редактирования как новая
ревизия. Вместе с содержимым сохраняется состояние редактора, чтобы
оформление и дополнительные блоки восстанавливались при открытии.
Корзина страницы сохраняется в браузере. Локальные демонстрационные уроки
продолжают работать в браузере.

## Архитектура

- `backend/app/api` — HTTP-маршруты; `schemas` — запросы и ответы.
- `models` и `repositories` — таблицы и запросы PostgreSQL.
- `services` — авторизация, работа с материалами, артефактами и хранилищем.
- `tasks/generation.py` — Celery task; `services/generation.py` — интерфейс
  генератора и временный тестовый адаптер.
- PostgreSQL хранит пользователей, метаданные файлов, артефакты, историю и
  задания. Бинарные файлы лежат в приватном MinIO. Redis — брокер Celery.
- `class_folders` группируют предметы по классам; `projects` обозначают
  предметные рабочие пространства; `topic_folders` группируют материалы
  внутри предмета. При регистрации создаются «Без класса», предмет
  «Без названия» и тема «Общие материалы». Миграция
  `0004_learning_hierarchy` распределяет существующие данные по этим
  папкам, сохраняя их идентификаторы.

UUID применяются для основных идентификаторов, временные поля хранятся как
TIMESTAMPTZ. При удалении пользователя связанные записи удаляются каскадно.
Удаление материала, уже использованного в задании, возвращает 409. Удаление
артефакта удаляет его версии; ссылка из задания становится `null`.

## Настройка и запуск

1. Скопируйте `.env.example` в `.env` и задайте свои значения
   `POSTGRES_PASSWORD`, `MINIO_ROOT_PASSWORD` и длинный случайный
   `JWT_SECRET_KEY`. Файл `.env` исключён из Git.
2. Запустите сервисы: `docker compose up -d --build`.
3. Примените миграции **отдельной командой**:
   `docker compose run --rm backend alembic upgrade head`.
4. Проверьте `http://localhost:8000/health/live` и
   `http://localhost:8000/health/ready`. Swagger UI:
   `http://localhost:8000/docs`.

PostgreSQL и Redis доступны только во внутренней Docker network. API и MinIO
доступны на localhost; MinIO console — `http://localhost:9001`. Bucket
`source-materials` и bucket `artifacts` создаются приватными при запуске API.
Если браузер открывает API с другой машины, настройте
`MINIO_PUBLIC_ENDPOINT` на доступный ему адрес MinIO и опубликуйте этот адрес
через защищённый прокси. В локальной конфигурации временная ссылка ведёт на
`http://localhost:9000` и действует 15 минут.

Для изменения схемы: создайте следующую миграцию Alembic и примените её той
же отдельной командой. Запуск приложения не вызывает `create_all()` и не
запускает миграции из нескольких реплик.

## Проекты

`GET /api/classes` и `POST /api/classes` читают и создают папки классов.
`PATCH /api/classes/{id}` переименовывает, `DELETE` удаляет пустую папку,
кроме папки по умолчанию.

`POST /api/projects` создаёт предметное пространство с полем `name` и
необязательным `class_folder_id` (без него выбирается «Без класса»). Список и просмотр доступны
через `GET /api/projects` и `GET /api/projects/{id}`. Переименование —
`PATCH /api/projects/{id}`; тот же запрос может изменить `class_folder_id`.
Удаление — `DELETE /api/projects/{id}`. Проект
по умолчанию и непустой проект удалить нельзя (HTTP 409). Совместного доступа пока нет.

`GET/POST /api/projects/{project_id}/topics` читают и создают папки тем.
`PATCH/DELETE /api/projects/{project_id}/topics/{topic_id}` переименовывают
и удаляют пустую тему; тему по умолчанию удалить нельзя.

При создании материала (`multipart/form-data`), артефакта или задания можно
передать `project_id` и `topic_folder_id`; без них используются предмет и
тема по умолчанию. Списки
`/api/materials`, `/api/artifacts` и `/api/generations` принимают фильтр
`project_id`, а также `topic_folder_id` вместе с `project_id`. Материал или артефакт можно перенести через
`PATCH /api/materials/{id}/project` или `PATCH /api/artifacts/{id}/project`
с JSON `{"project_id":"UUID"}`. Материалы для одного задания генерации
должны находиться в выбранном проекте.
Внутри предмета их можно перенести через `PATCH /api/materials/{id}/topic`
или `PATCH /api/artifacts/{id}/topic` с JSON `{"topic_folder_id":"UUID"}`.

Черновик редактора темы доступен по
`GET /api/projects/{project_id}/topics/{topic_id}/workspace` и сохраняется
через `PUT` с JSON `{"revision":1,"state":{"documents":[]}}`. Номер
`revision` нужно брать из последнего ответа; при устаревшем номере API
возвращает 409. Черновик ограничен 5 МБ. Файлы источников в него не входят.

## Проверки и тесты

Тесты используют отдельную PostgreSQL БД. Создайте её один раз после запуска
PostgreSQL:

```bash
docker compose exec postgres sh -c 'createdb -U "$POSTGRES_USER" education_test'
docker compose run --rm --no-deps backend sh -c 'DATABASE_URL="${DATABASE_URL%/*}/education_test" alembic upgrade head'
docker compose run --rm --no-deps -e CELERY_QUEUE=generation_test backend sh -c 'DATABASE_URL="${DATABASE_URL%/*}/education_test" pytest -q'
```

Первый тест создания БД не нужен при повторном прогоне. Общий прогон
пропускает сквозной тест Celery, чтобы обычный worker не обрабатывал тестовые
задания. Сквозной тест запускается отдельной очередью и worker:

```bash
docker compose run -d --rm --name education-test-worker --no-deps -e CELERY_QUEUE=generation_e2e worker sh -c 'DATABASE_URL="${DATABASE_URL%/*}/education_test" celery -A app.celery_app:celery_app worker --loglevel=warning --concurrency=1'
docker compose run --rm --no-deps -e CELERY_QUEUE=generation_e2e -e E2E_CELERY=1 backend sh -c 'DATABASE_URL="${DATABASE_URL%/*}/education_test" pytest -q tests/test_celery_e2e.py'
docker stop education-test-worker
```

## Примеры API

Команды ниже рассчитаны на Unix shell; в PowerShell при необходимости
адаптируйте кавычки. Базовый адрес — `http://localhost:8000`.

```bash
curl -X POST http://localhost:8000/api/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"teacher@example.com","password":"long-password","name":"Teacher"}'

curl -X POST http://localhost:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"teacher@example.com","password":"long-password"}'

# Подставьте access_token из ответа login:
TOKEN='...'
curl -X POST http://localhost:8000/api/materials \
  -H "Authorization: Bearer $TOKEN" \
  -F 'title=Алгебра' -F 'file=@./notes.txt;type=text/plain'

curl -X POST http://localhost:8000/api/artifacts \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"title":"Тест","type":"quiz","content":{"questions":[{"question":"2 + 2?","options":["3","4"],"correct_index":1}]}}'

# Подставьте id и актуальный revision из ответа создания:
ARTIFACT_ID='...'
curl -X PUT "http://localhost:8000/api/artifacts/$ARTIFACT_ID" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"revision":1,"title":"Тест после правки","content":{"questions":[{"question":"3 + 3?","options":["5","6"],"correct_index":1}]}}'
```

## Инструкция для frontend

`POST /api/publications` с полями `project_id`, `topic_folder_id`,
`document_key`, `html`, `is_private` сохраняет HTML-страницу ученика и
возвращает токен ссылки. `GET /api/publications/{token}/file` выдаёт страницу;
для приватной страницы нужен JWT владельца. Смена режима доступа отзывает
старый токен. HTML выдаётся с CSP sandbox, чтобы код страницы ученика не
получал доступ к данным приложения.

`POST /api/projects/{project_id}/artifacts/{artifact_id}/edit` возвращает
проверенную ИИ-правку `artifact_update`; для её применения frontend отправляет
`PUT /api/artifacts/{artifact_id}`. Ревизия артефакта увеличивается.
Ручные правки используют тот же `PUT` с текущей ревизией. Поле
`content.editor_state` хранит снимок редактора; обязательные поля JSON v1
обновляются вместе с ним. При 409 редактор не перезаписывает чужую версию.

Передавайте JWT в заголовке `Authorization: Bearer <token>`. Приватные
маршруты возвращают 401 без токена и 404 для UUID чужого объекта. Списки
поддерживают `limit` (1–100, по умолчанию 20) и `offset` (от 0) и возвращают
`items`, `total`, `limit`, `offset`.

`GET /api/materials/{id}/download` возвращает `url` и `expires_in`; credentials
MinIO frontend не нужны. Для редактирования отправляйте полный JSON в
`PUT /api/artifacts/{id}` вместе с текущим `revision`. После HTTP 409
перечитайте артефакт и предложите пользователю разрешить конфликт. История:
`GET /api/artifacts/{id}/versions`; восстановление:
`POST /api/artifacts/{id}/restore` с `revision` и `version_number`.
Временный контракт JSON для `quiz`, `presentation`, `infographic`, `notes`,
`flashcards`, `crossword`, `lesson_plan`, `fill_in_the_blank` описан в
[`backend/ARTIFACT_SCHEMAS.md`](backend/ARTIFACT_SCHEMAS.md). Текущий
`schema_version` — 1. Неверный JSON возвращает 422.

Для генерации отправьте `POST /api/generations`:

```json
{"type":"quiz","source_material_ids":["UUID_материала"],"parameters":{}}
```

Затем опрашивайте `GET /api/generations/{id}` до статуса `completed` или
`failed`. При успехе `artifact_id` указывает на основной артефакт.
`result_artifact_ids` перечисляет все созданные артефакты. Для `lesson_plan`
это план урока и два дополнительных материала в порядке выбора ИИ; задача
переходит в `completed` только после создания всех трёх.

Для правки через ИИ вызовите `POST /api/projects/{project_id}/artifacts/{artifact_id}/edit`.
Поле `mode` принимает `edit`, `regenerate` или `harder`; два последних режима
требуют существенного изменения содержания. Ответ содержит `artifact_update`,
который клиент сохраняет через `PUT /api/artifacts/{artifact_id}`.

## Инструкция для AI-разработчика

Реализуйте `GenerationProvider.generate()` в
`backend/app/services/generation.py` и подмените `provider` в этом модуле на
реальный адаптер. Метод получает тип, названия исходных материалов и параметры;
сейчас извлечение текста из загруженных файлов **не реализовано**. Для
генерации по содержимому добавьте извлечение текста в отдельном этапе и
передачу `extracted_text` адаптеру. Возвращаемый JSON должен соответствовать
временному контракту v1; worker повторно проверяет его до сохранения.
Данные GigaChat и секреты задавайте через окружение. Текущий тестовый адаптер
не вызывает внешние API.

## Известные ограничения

- JSON v1 временный и предназначен для согласования с frontend.
- Файлы пока не проходят извлечение текста; тестовый генератор использует
  заголовки материалов.
- Если MinIO успешно удалил объект, а последующий commit PostgreSQL завершился
  ошибкой, метаданные могут временно указывать на отсутствующий файл.
- При падении worker после установки `processing` задание может потребовать
  повторной доставки или ручного восстановления; периодический поиск зависших
  заданий пока не реализован.
