# Деплой VideoITK на alwaysdata: детальна інструкція

Результат: сайт `https://ACCOUNT.alwaysdata.net` з HTTPS, ваші дані перенесені з Mac,
щоденний бекап. Безкоштовний тариф, без картки.

**Скрізь нижче замість `ACCOUNT` підставляйте ім'я свого акаунта alwaysdata**
(наприклад, якщо акаунт `videoitk`, то сайт `https://videoitk.alwaysdata.net`,
SSH `videoitk@ssh-videoitk.alwaysdata.net`).

Час: ~1 година.

---

## Як це влаштовано

```
Браузер ──HTTPS──► alwaysdata ──► Uvicorn (FastAPI) ──► база
                                   ├─ /api/...  → бекенд
                                   └─ все інше  → зібраний фронтенд (frontend/dist)
```

- **Фронтенд + бекенд = один процес.** Фронтенд — це лише готові статичні файли, які
  бекенд віддає сам. Так не потрібні окремий домен для API, CORS і nginx.
- **База:** SQLite (файл, за замовчуванням) або PostgreSQL від alwaysdata (крок 6, за бажанням).
- **Дані на диску** (`~/videoitk/data`): обкладинки, ключі шифрування, зашифровані токени
  YouTube, файл SQLite.

| Що | Де на сервері |
|---|---|
| Код (з GitHub) | `~/videoitk/app` |
| Налаштування (секрети) | `~/videoitk/app/.env` |
| Дані | `~/videoitk/data` |
| Бекапи | `~/videoitk/backups` |

Ресурси: застосунок займає ~110 МБ RAM із 256 МБ; диск ~250 МБ (Python-бібліотеки) + дані.

---

## Крок 1. Реєстрація на alwaysdata

1. Відкрийте <https://www.alwaysdata.com/en/register/>, зареєструйтесь (email+пароль або Google).
2. При створенні акаунта:
   - **Plan: Free** (0 €). Якщо бачите суму, наприклад «6€ HT / 1 month», це платний
     тариф: поверніться й виберіть Free.
   - **Type: Individual** (не Company).
   - Ім'я, адреса, країна: ваші справжні дані (для безкоштовного тарифу без оплати).
   - **Account name** = майбутня адреса сайту. Коротко й латиницею, напр. `videoitk`.
3. Після входу ви в панелі <https://admin.alwaysdata.com>.

✅ Перевірка: у панелі зліва є розділи **Web**, **Databases**, **Remote access**, **Environment**.

## Крок 2. Увімкнути SSH

SSH потрібен, щоб скрипт із вашого Mac міг встановити застосунок на сервер.

1. Панель → **Remote access → SSH**.
2. Відкрийте користувача `ACCOUNT` (✏️) → увімкніть вхід за паролем
   (*password login*) і задайте пароль → Submit.
3. На Mac у терміналі:
   ```bash
   ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net
   ```
   Перший раз спитає «Are you sure you want to continue connecting?» → `yes`, потім пароль.
   Має з'явитися командний рядок сервера. Вийти: `exit`.
4. (Рекомендовано) щоб не вводити пароль щоразу:
   ```bash
   ls ~/.ssh/id_ed25519.pub || ssh-keygen -t ed25519      # Enter на всі питання
   ssh-copy-id ACCOUNT@ssh-ACCOUNT.alwaysdata.net
   ```

**Версія Python.** Панель → **Environment → Python** → виберіть **3.12** (або новішу) → Submit.

## Крок 3. Google OAuth-клієнт для сайту (у проєкті школи)

> **Немає доступу до Google Console школи (наприклад, просить 2FA)?** Цей крок можна
> поки **пропустити**, якщо ви переносите дані з Mac (крок 8). Тоді в `.env` впишіть
> `client_id` і `client_secret` з вашого нинішнього `client_secret.json` (поля всередині
> `"installed"` або `"web"`).
> - ✅ Працює: наявні підключення YouTube (ваше і спільне шкільне, яким користуються
>   викладачі), заливка відео й обкладинок, LMS.
> - ⚠️ Відео йтимуть через сервер (запасний режим), а не з браузера напряму. Це повільніше,
>   але працює.
> - ❌ Не працює кнопка «Підключити YouTube» на сайті для нових акаунтів
>   (Google відповість `redirect_uri_mismatch`). Коли отримаєте доступ (або адмін школи
>   зробить це за вас), виконайте цей крок і впишіть ключі в `.env`.

Тут ви отримаєте два значення для `.env`: **Client ID** і **Client secret**.

> **А як же `client_secret.json`?** Цей файл — просто обгортка над тими самими двома
> значеннями (`client_id` і `client_secret`). Застосунок бере їх **тільки з `.env`**
> (`GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET`); завантажити чи змінити їх через сайт не можна,
> і в базі даних вони не зберігаються. Важливо, щоб це був клієнт типу **Web application**:
> ваш нинішній `client_secret.json` типу *installed/Desktop* не дозволяє повернення на https-сайт.

1. <https://console.cloud.google.com> під акаунтом **школи** → виберіть проєкт, де вже є YouTube OAuth.
2. **APIs & Services → Credentials → + Create credentials → OAuth client ID**.
3. Application type: **Web application**. Name: `VideoITK web`.
4. **Authorized JavaScript origins → + Add URI**: `https://ACCOUNT.alwaysdata.net`
   (без слеша в кінці; потрібно, щоб відео йшли з браузера напряму в YouTube).
5. **Authorized redirect URIs → + Add URI**: `https://ACCOUNT.alwaysdata.net/api/youtube/oauth/callback`
6. **Create**. Скопіюйте **Client ID** (`…apps.googleusercontent.com`) і **Client secret**
   (`GOCSPX-…`) у нотатки/менеджер паролів. Можна також натиснути *Download JSON*.
7. **OAuth consent screen** (або *Google Auth Platform → Audience*) → **Publish app** →
   статус **In production**. У режимі *Testing* токени YouTube живуть лише 7 днів.
   Google покаже викладачам «додаток не перевірено» → *Advanced → Go to…*: це нормально.
8. **APIs & Services → Enabled APIs**: має бути **YouTube Data API v3**.

Наявні підключення YouTube (ваше й спільне шкільне) після переїзду продовжать працювати.

## Крок 4. Перший деплой (з Mac)

Сервер бере код із GitHub, тож спершу всі коміти мають бути запушені.

```bash
cd ~/videoITK/videoitk-web
git push
bash deploy/alwaysdata/deploy.sh ACCOUNT
```

Що робить скрипт (перший раз 3–7 хв):
1. збирає фронтенд **на Mac** (на сервері для цього замало пам'яті);
2. на сервері клонує репозиторій у `~/videoitk/app`;
3. створює Python-середовище й ставить бібліотеки;
4. створює `~/videoitk/app/.env` із базовими налаштуваннями;
5. завантажує зібраний фронтенд;
6. перезапускає застосунок.

✅ Наприкінці: `✅ Готово: https://ACCOUNT.alwaysdata.net` (сайт ще не працюватиме, поки не кроки 5 і 7).

## Крок 5. Заповнити `.env` (секрети)

```bash
ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net
nano ~/videoitk/app/.env
```

Що там є і що вписати:

| Змінна | Що вписати | Звідки |
|---|---|---|
| `DATA_DIR` | вже заповнено (`/home/ACCOUNT/videoitk/data`) | не міняти |
| `BACKUP_DIR`, `BACKUP_KEEP_DAYS` | вже заповнено (`…/backups`, `7`) | не міняти |
| `FRONTEND_DIST` | вже заповнено (`…/app/frontend/dist`) | не міняти |
| `PUBLIC_BASE_URL` | вже `https://ACCOUNT.alwaysdata.net` | змінити, лише якщо інший домен |
| `CORS_ORIGINS` | те саме, що `PUBLIC_BASE_URL` | — |
| `DATABASE_URL` | **порожньо** = SQLite. Для PostgreSQL див. крок 6 | — |
| `JWT_SECRET` | **порожньо** | згенерується сам у `data/secrets/.jwt_secret` |
| `SECRET_ENCRYPTION_KEY` | **порожньо** | згенерується сам у `data/secrets/.encryption_key`; при переносі даних (крок 8) візьметься ваш наявний ключ |
| `GOOGLE_CLIENT_ID` | `….apps.googleusercontent.com` | крок 3 |
| `GOOGLE_CLIENT_SECRET` | `GOCSPX-…` | крок 3 |
| `DEFAULT_TIMEZONE`, `SCHOOL_TIMEZONE` | `Europe/Kyiv` | не міняти |
| `DEFAULT_SCHOOL_ID` | ID школи в SendPulse або порожньо | за бажанням |

Чого в `.env` **немає і не треба**: токенів YouTube (вони з'являються після «Підключити YouTube»
і зберігаються зашифрованими), токенів SendPulse (кожен викладач вводить свій у
Налаштуваннях або закладкою).

Зберегти в nano: `Ctrl+O`, `Enter`; вийти: `Ctrl+X`. Потім `exit`.

> Файл `.env` має права 600 (читає лише ваш користувач) і не потрапляє в git.

## Крок 6 (за бажанням). PostgreSQL замість SQLite

Навіщо: до бази можна підключатися зі свого ПК (DBeaver, pgAdmin, WebStorm/DataGrip).
Postgres працює на окремому сервері alwaysdata (`postgresql-ACCOUNT…`), а не в процесі сайту,
тому 256 МБ пам'яті сайту він не займає; з боку застосунку додається лише драйвер (кілька МБ). Застосунок тримає ≤ 7 з'єднань (ліміт alwaysdata: 50 на користувача).
Дані займають сотні КБ, тож і квота диска тут не проблема.

**6.1. Створити базу (панель → Databases → PostgreSQL)**
1. **Users → Add a user**: `ACCOUNT_videoitk`, складний пароль (запишіть у менеджер паролів).
2. **Databases → Add a database**: `ACCOUNT_videoitk`, у правах дайте `ACCOUNT_videoitk` **full access**.
3. (Для ПК) ще один **Users → Add a user**: `ACCOUNT_reader` з правом **read-only** на ту саму базу.
   Підключайтеся з ПК під ним, а не під користувачем застосунку: випадковий запит із ПК тоді
   нічого не зіпсує, а пароль застосунку не лежить у налаштуваннях вашого клієнта.

**6.2. Перенести дані (один раз, коли ніхто не завантажує відео)**
```bash
bash deploy/alwaysdata/deploy.sh ACCOUNT          # свіжий код + бекап на Mac
ssh -t ACCOUNT@ssh-ACCOUNT.alwaysdata.net bash videoitk/app/deploy/alwaysdata/migrate-to-postgres.sh
```
Скрипт спитає пароль `ACCOUNT_videoitk` і далі:
1. копіює знімок SQLite у Postgres (спершу оновивши знімок до поточних міграцій) і пише в
   звіті, скільки рядків перенесено. Задовгі тексти помилок обрізаються, і це видно у звіті;
2. лише після успішної копії записує `DATABASE_URL` у `.env` (стара версія лишається в `.env.before-postgres`);
3. перейменовує `videoitk.db` у `videoitk.db.migrated-…` (запасна копія).

Одразу після цього: **панель → Web → Sites → Restart**. Перевірка: увійти на сайт і відкрити історію завантажень.

Відкат: команду для нього скрипт друкує наприкінці (повернути `videoitk.db` і `.env`, потім Restart).

**6.3. Підключення з ПК**

| Поле | Значення |
|---|---|
| Host | `postgresql-ACCOUNT.alwaysdata.net` |
| Port | `5432` |
| Database | `ACCOUNT_videoitk` |
| User / Password | `ACCOUNT_reader` / пароль із 6.1 |
| SSL | `require` |

Що в базі лишається зашифрованим і нечитабельним навіть для вас у клієнті: токени SendPulse та
ключ Gemini (ключ розшифрування лежить лише на сервері в `data/secrets`). Паролі користувачів зберігаються
як bcrypt-хеші. Токени YouTube взагалі зберігаються не в базі, а у файлах.

**Бекапи** після переїзду: `backup.sh` (і крок 2 у `deploy.sh`) кладе в архів `postgres.sql.gz`.
Деплой зупиниться, якщо дамп порожній. `restore.sh` відновлює файли, а базу автоматично не
перезаписує: він друкує команду для відновлення в порожню базу.

## Крок 7. Створити сайт у панелі

Панель → **Web → Sites**. Зазвичай там уже є сайт `ACCOUNT.alwaysdata.net`: відкрийте його (✏️).
Якщо немає, **Add a site**.

| Поле | Значення (скопіюйте, замінивши ACCOUNT) |
|---|---|
| Addresses | `ACCOUNT.alwaysdata.net` |
| Type | **User program** |
| Command | `/home/ACCOUNT/videoitk/app/backend/.venv/bin/uvicorn app.main:app --host $IP --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips='*'` |
| Working directory | `/home/ACCOUNT/videoitk/app/backend` |
| Environment | порожньо (усе береться з `.env`) |
| SSL (вкладка) | ✅ **Force HTTPS** |

**Submit.**

✅ Перевірка: відкрийте `https://ACCOUNT.alwaysdata.net/api/health` → `{"status":"ok","service":"videoitk-web"}`.
Перше відкриття може тривати 5–15 с: застосунок запускається.

## Крок 8. Перенести ваші дані з Mac

Переносяться користувачі, паролі, обкладинки, розклад, історія, підключення YouTube, токени LMS
і ключ шифрування.

1. На Mac **зупиніть `start_local.sh`** (Ctrl+C), щоб база не змінювалась під час копіювання.
2. Запакуйте й відправте на сервер:
   ```bash
   cd ~/videoITK/videoitk-web
   COPYFILE_DISABLE=1 tar --no-xattrs -czf /tmp/videoitk-data.tar.gz -C backend/data .
   scp /tmp/videoitk-data.tar.gz ACCOUNT@ssh-ACCOUNT.alwaysdata.net:
   rm /tmp/videoitk-data.tar.gz
   ```
3. Розпакуйте на сервері:
   ```bash
   ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net
   bash ~/videoitk/app/deploy/alwaysdata/restore.sh ~/videoitk-data.tar.gz
   rm ~/videoitk-data.tar.gz
   ```
4. **Лише якщо обрали PostgreSQL (крок 6)**: `bash ~/videoitk/app/deploy/alwaysdata/migrate-to-postgres.sh`
   (див. 6.2), потім Restart сайту в панелі.
5. `exit`.

Після переносу працюйте **лише на сайті**: локальна база більше не синхронізується.

> **Без переносу (з нуля):** створіть себе суперадміном на сервері:
> ```bash
> cd ~/videoitk/app/backend
> .venv/bin/python -m app.cli create-user --email ваша@пошта --name "Ваше Ім'я" --role superadmin
> ```

## Крок 9. Перевірка

Відкрийте `https://ACCOUNT.alwaysdata.net`:
- [ ] вхід вашим старим паролем;
- [ ] шапка: YouTube «підключено»;
- [ ] обкладинки показуються;
- [ ] розклад на місці (київський час);
- [ ] вибір папки Zoom працює (тільки на HTTPS);
- [ ] «Підключити YouTube» новим викладачем доходить до Google і повертає назад;
- [ ] тестова заливка короткого відео.

## Крок 10. Безпека і бекапи

1. **Збережіть ключ шифрування** в менеджері паролів (без нього бекап не відновить токени):
   ```bash
   ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net 'cat ~/videoitk/data/secrets/.encryption_key'
   ```
2. **Щоденний бекап:** панель → **Advanced → Scheduled tasks → Add a task**:
   - Type: **Execute the command**
   - Value: `bash /home/ACCOUNT/videoitk/app/deploy/gcp/backup.sh`
   - Frequency: щодня, 03:30

   Архів (`~/videoitk/backups/videoitk-ДАТА.tar.gz`) містить базу (знімок SQLite або дамп
   PostgreSQL), обкладинки, ключі та `.env`. Зберігаються останні 7 днів. Окремо alwaysdata
   тримає свої бекапи за 3 дні.
3. **Копія на Mac** раз на 1–2 тижні (на випадок втрати акаунта):
   ```bash
   mkdir -p ~/VideoITK-backups
   scp 'ACCOUNT@ssh-ACCOUNT.alwaysdata.net:videoitk/backups/*' ~/VideoITK-backups/
   ```
4. **Закладка LMS:** у Налаштуваннях на сайті перетягніть закладку заново (стара веде на localhost).
5. **Двофакторна автентифікація** в акаунті alwaysdata (панель → профіль), бо там усі дані.

---

## Оновлення до нової версії

```bash
cd ~/videoITK/videoitk-web
git push
bash deploy/alwaysdata/deploy.sh ACCOUNT
```

Перед оновленням `deploy.sh` завжди робить повний бекап даних сервера (БД, обкладинки,
секрети, `.env`) і зберігає його на Mac у `~/videoitk-backups/`. Якщо бекап не вдався,
деплой зупиняється. Відновлення: `scp` архів на сервер →
`bash ~/videoitk/app/deploy/alwaysdata/restore.sh <архів>`.

## Корисні команди (на сервері, після `ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net`)

| Що | Команда |
|---|---|
| Перезапустити застосунок | `bash ~/videoitk/app/deploy/alwaysdata/restart.sh` (або панель → Web → Sites → ⟳) |
| Логи запуску застосунку | `ls -t ~/admin/logs/sites/ \| head` → `tail -100 ~/admin/logs/sites/<файл>` |
| Логи HTTP-запитів | `~/admin/logs/http/` |
| Створити викладача | `cd ~/videoitk/app/backend && .venv/bin/python -m app.cli create-user --email … --name "…"` |
| Запрошення | `… python -m app.cli create-invite --email … --base-url https://ACCOUNT.alwaysdata.net` |
| Список користувачів | `cd ~/videoitk/app/backend && .venv/bin/python -m app.cli list-users` |
| Бекап зараз | `bash ~/videoitk/app/deploy/gcp/backup.sh` |
| Відновити з бекапу | `bash ~/videoitk/app/deploy/alwaysdata/restore.sh ~/videoitk/backups/videoitk-….tar.gz` |
| Скільки займає | `du -sh ~/videoitk/*` |

`restore.sh` не видаляє поточні дані, а переносить їх у `~/videoitk/data.before-restore.<дата>`.
(При PostgreSQL: дамп `postgres.sql.gz` з архіву відновлюється вручну через `psql`.)

## Якщо щось не так

| Симптом | Що перевірити |
|---|---|
| 502 / «Service unavailable» | *Command* і *Working directory* (крок 7); логи в `~/admin/logs/sites/`; чи `deploy.sh` пройшов без помилок |
| У лозі `FRONTEND_DIST: немає index.html` | фронтенд не завантажився → `deploy.sh` ще раз |
| У лозі `Потрібен Python 3.12+` | Environment → Python → 3.12, потім `deploy.sh` ще раз |
| У лозі помилка підключення до PostgreSQL | `DATABASE_URL` у `.env`: ім'я, пароль, хост `postgresql-ACCOUNT.alwaysdata.net` |
| `redirect_uri_mismatch` від Google | у Google Console точно `https://ACCOUNT.alwaysdata.net/api/youtube/oauth/callback` |
| Всі розлогінились, YouTube «не підключено» | змінився/загубився ключ у `data/secrets` → відновіть з бекапу |
| Перше відкриття довге | норма: після ~30 хв без відвідувачів застосунок засинає |
| Закінчується диск (1 ГБ) | `du -sh ~/videoitk/*`; зменште `BACKUP_KEEP_DAYS` у `.env` |

## Обмеження безкоштовного тарифу

- 1 ГБ диска, 256 МБ RAM, ¼ CPU. Для ~10 викладачів достатньо, бо відео йдуть з браузера
  напряму в YouTube, а не через сервер.
- Тариф позначено «for personal needs». Якщо школа активно користуватиметься, розгляньте
  платний тариф або VPS: є готовий Docker-варіант (`deploy/gcp/`).
