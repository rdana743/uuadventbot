# Telegram Advent mini-app

Адаптивный mini-app и админ-панель для адвент-календаря Universal University. Сервер написан на Python 3 и стандартной библиотеке; данные лежат в SQLite (`advent.sqlite3`).

## Запуск локально

```bash
python3 server.py
```

## Развёртывание на huma.marketing

В `deploy/` лежат systemd unit приложения, фрагмент конфигурации nginx и скрипт обновления из `main`. API размещается на сервере HUMA; mini-app открывается внутри Telegram с того же сервера. Панель аналитики доступна по адресу `https://huma.marketing/admin/advent/`.

Однократная настройка сервера от `root`:

```bash
apt-get update && apt-get install -y git python3
useradd --system --no-create-home --shell /usr/sbin/nologin uuadventbot || true
install -d -o root -g root -m 755 /opt/uuadventbot
install -d -o uuadventbot -g uuadventbot -m 750 /var/lib/uuadventbot
git clone https://github.com/rdana743/uuadventbot.git /opt/uuadventbot
install -o root -g root -m 755 /opt/uuadventbot/deploy/deploy-uuadventbot /usr/local/bin/deploy-uuadventbot
install -o root -g root -m 644 /opt/uuadventbot/deploy/uuadventbot.service /etc/systemd/system/uuadventbot.service
```

Создайте `/etc/uuadventbot/uuadventbot.env` с правами `600` и владельцем `root`. Задайте в нём **новый** токен BotFather и уникальный длинный пароль админки:

```env
TELEGRAM_BOT_TOKEN=новый_токен_от_BotFather
ADVENT_ADMIN_KEY=уникальный_длинный_пароль
ADVENT_WEBHOOK_SECRET=случайный_секрет_для_setWebhook
```

Подключите содержимое `deploy/nginx-location.conf` внутрь HTTPS-блока `server` для `huma.marketing` в `/etc/nginx/sites-available/humo_landing`, затем выполните `nginx -t && systemctl reload nginx`. Для запуска и последующих обновлений:

```bash
systemctl daemon-reload
systemctl enable --now uuadventbot
/usr/local/bin/deploy-uuadventbot
```

Скрипт обновления проверяет, что рабочее дерево не содержит ручных изменений, делает fast-forward до `origin/main`, перезапускает только `uuadventbot` и проверяет локальный health endpoint.

Секреты не храните в Git, `.env.example`, командной истории или переписке. Если старый токен уже публиковался в чате, сначала отзовите его в BotFather.

Откройте `http://localhost:8000/` для mini-app и `http://localhost:8000/admin` для панели. Локальный ключ администратора по умолчанию — `local-advent-admin`.

Перед публикацией задайте переменные окружения:

```bash
export TELEGRAM_BOT_TOKEN="токен от BotFather"
export ADVENT_ADMIN_KEY="длинный-случайный-ключ"
export APP_ENV="production"
export DEMO_MODE="0"
export PORT="8000"
export APP_BASE_PATH="/advent"
python3 server.py
```

Сервер должен быть доступен Telegram по HTTPS. При размещении на `huma.marketing` настройте reverse proxy так, чтобы он сохранял префикс `/advent`; mini-app откроется по `https://huma.marketing/advent/`, админка — по `https://huma.marketing/admin/advent`. Для новой вкладки CRM добавьте ссылку на второй адрес с открытием в отдельной вкладке. Интерфейс админки сделан в стилистике HUMA CRM; исходников самого сайта HUMA в этом репозитории нет, поэтому его меню этим коммитом не меняется.

Mini-app сам читает `Telegram.WebApp.initData`; сервер проверяет его подпись токеном бота и использует Telegram ID для связывания прогресса. Не передавайте `initDataUnsafe` как доказательство авторизации. На сервере задайте `APP_BASE_PATH=/advent` (или другой путь, который будет проксироваться без удаления префикса).

## Подключение к Telegram-боту

1. Разверните сервер с HTTPS и задайте `TELEGRAM_BOT_TOKEN`, `ADVENT_ADMIN_KEY`, `DEMO_MODE=0`.
2. В BotFather укажите HTTPS URL приложения как Web App или используйте кнопку меню бота типа `web_app` с URL mini-app.
3. Кнопка может вести на корень сайта, например `https://example.ru/`. Админка доступна по `https://example.ru/admin`.
4. Стартовый параметр Telegram `/start` сохраняется в `start_param`. Для UTM-меток используйте Telegram-совместимый формат, например `s-vk_m-post_c-december` (источник / канал / кампания; для content и term — `ct-...` и `t-...`). Значения ограничены символами `A-Z`, `a-z`, `0-9`, `_`, `-`; разделяйте пары нижним подчёркиванием.

## Выгрузка аудитории

В разделе «Аудитория» нажмите «Выгрузить» и выберите Excel (.xlsx) или CSV. Пустая строка поиска выгружает всех участников. Поиск по имени, username, Telegram ID, телефону, источнику или кампании применяется ко всей базе. На экране видно до 1 000 совпадений, в файл попадают все совпадения на момент выгрузки.

Даты показаны по Москве. Первый вход берётся из `first_seen`, даже если участник пришёл до старта адвента. Для работы в Excel выбирайте XLSX, чтобы сохранить телефоны и длинные идентификаторы как текст. CSV использует UTF-8 с BOM и разделитель «точка с запятой».

Скачивать файлы могут пользователи с доступом к аудитории в панели. Журнал фиксирует автора, формат и число строк без поискового запроса. В файле есть персональные данные участников.

## Логика адвента

- Настройка по умолчанию: запуск 15 декабря 2026 года, 12 окошек, часовой пояс `Europe/Moscow`.
- Пользователь, пришедший до даты запуска, получает первое окошко в 00:00 даты запуска.
- Пользователь, пришедший во время кампании, получает первое окошко при первом входе. Следующее открывается после наступления следующей календарной даты в Москве; календарные сутки не требуют ждать полные 24 часа.
- Пропуск дней не сбрасывает прогресс. Защита от открытия будущих дней проверяется сервером.
- Изменить дату старта, длину календаря и тексты первого экрана можно в разделе «Настройки». Подарки редактируются в разделе «Подарки».

## Что показывает аналитика

- Воронка: запуск бота → просмотр календаря → открытие подарка → получение подарка.
- UTM / стартовые параметры, первые и последние входы пользователей.
- Открытия и получения каждого подарка, дневной приток пользователей.
- Рассылки всем пользователям, активным за 7 дней, получившим подарок или ещё не получившим подарки.

Пока `TELEGRAM_BOT_TOKEN` не задан, рассылка сохраняется как черновик. При заданном токене отправка идёт реальным пользователям Telegram; перед отправкой админ-панель просит подтверждение. Таблица рассылок показывает число успешных и неуспешных отправок.

## События аналитики

`bot_entry`, `session_start`, `calendar_view`, `gift_open`, `gift_claim`, `cta_click`. Одна запись пользователя привязана к Telegram ID. Для повседневной эксплуатации поставьте перед сервером HTTPS reverse proxy и делайте резервные копии файла `advent.sqlite3`.

Telegram отправляет /start на /advent/telegram. Зарегистрируйте через setWebhook этот HTTPS URL и secret_token из ADVENT_WEBHOOK_SECRET. Параметр старта и Telegram ID сохраняются в SQLite. Кнопка меню ведёт на /advent/.
