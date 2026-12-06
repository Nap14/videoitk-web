# Деплой VideoITK на alwaysdata (безкоштовно, без картки)

Результат: `https://<акаунт>.alwaysdata.net` з HTTPS, дані зберігаються на диску,
щоденний бекап.

Як це влаштовано на безкоштовному тарифі (1 ГБ диска, 256 МБ RAM): **один процес
FastAPI/Uvicorn** віддає і `/api`, і зібраний фронтенд; база SQLite. HTTPS дає сам
alwaysdata. Docker тут не використовується.

| Що | Де на сервері |
|---|---|
| Код (з GitHub) | `~/videoitk/app` |
| Налаштування | `~/videoitk/app/.env` |
| Дані (база, обкладинки, ключі) | `~/videoitk/data` |
| Бекапи | `~/videoitk/backups` |

Пам'ять: застосунок займає ~110 МБ. Диск: ~250 МБ Python-залежності + дані.

> Назви пунктів панелі alwaysdata нижче можуть трохи відрізнятися. Якщо щось не
> збігається, надішліть скріншот.

---

## Крок 1. Реєстрація

1. <https://www.alwaysdata.com/en/register/>: зареєструйтесь (можна через Google).
2. Тариф **Free** (0 €), тип **Individual**, а не Company. Картка не потрібна.
   Якщо форма показує суму (наприклад, «6€ / 1 month»), це платний тариф: поверніться і виберіть Free.
3. Ім'я акаунта (**account**) стане адресою сайту: `account.alwaysdata.net`.
   Далі в інструкції замість `ACCOUNT` підставляйте своє.

## Крок 2. SSH-доступ

1. Панель → **Remote access → SSH** → відкрийте користувача `ACCOUNT` → увімкніть
   **password login** (вхід за паролем) і задайте пароль.
2. Перевірте на Mac:
   ```bash
   ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net
   exit
   ```
3. (Рекомендовано) Вхід без пароля:
   ```bash
   ssh-copy-id ACCOUNT@ssh-ACCOUNT.alwaysdata.net
   ```

Якщо сервер скаже, що потрібен Python 3.12+: панель → **Environment → Python** →
версія **3.12** (або новіша).

## Крок 3. Google OAuth (у проєкті школи)

Google Cloud Console школи → *APIs & Services*:

1. **Credentials → Create credentials → OAuth client ID → Web application**:
   - *Authorized JavaScript origins*: `https://ACCOUNT.alwaysdata.net`
   - *Authorized redirect URIs*: `https://ACCOUNT.alwaysdata.net/api/youtube/oauth/callback`
   - Збережіть **Client ID** і **Client secret**.
2. **OAuth consent screen / Audience → Publish app (In production)**.
   У режимі *Testing* токени YouTube живуть лише 7 днів.

Наявні підключення YouTube продовжать працювати.

## Крок 4. Перший деплой (з Mac)

Код на сервер береться з GitHub, тому спершу запуште всі коміти:

```bash
cd ~/videoITK/videoitk-web
git push
bash deploy/alwaysdata/deploy.sh ACCOUNT
```

Скрипт робить таке:
1. збирає фронтенд на Mac;
2. клонує репозиторій на сервер і ставить Python-залежності (перший раз 2–5 хв);
3. створює `.env`;
4. завантажує фронтенд.

Потім впишіть Google Client ID/Secret у `.env` на сервері:

```bash
ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net
nano ~/videoitk/app/.env      # GOOGLE_CLIENT_ID=...  GOOGLE_CLIENT_SECRET=...
                              # зберегти: Ctrl+O, Enter; вийти: Ctrl+X
exit
```

## Крок 5. Сайт у панелі

Панель → **Web → Sites**. Відредагуйте наявний сайт `ACCOUNT.alwaysdata.net` або створіть
новий (**Add a site**):

| Поле | Значення |
|---|---|
| Addresses | `ACCOUNT.alwaysdata.net` |
| Type | **User program** |
| Command | `/home/ACCOUNT/videoitk/app/backend/.venv/bin/uvicorn app.main:app --host $IP --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips='*'` |
| Working directory | `/home/ACCOUNT/videoitk/app/backend` |
| SSL (вкладка) | ✅ **Force HTTPS** |

Збережіть. Відкрийте `https://ACCOUNT.alwaysdata.net/api/health`: має бути `{"status":"ok",...}`.

## Крок 6. Перенести ваші дані з Mac

Переносяться користувачі, обкладинки, розклад, історія, YouTube і токени LMS.

1. На Mac **зупиніть `start_local.sh`** (Ctrl+C), щоб база була в цілісному стані.
2. Запакуйте й завантажте:
   ```bash
   cd ~/videoITK/videoitk-web
   COPYFILE_DISABLE=1 tar -czf /tmp/videoitk-data.tar.gz -C backend/data .
   scp /tmp/videoitk-data.tar.gz ACCOUNT@ssh-ACCOUNT.alwaysdata.net:
   ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net 'bash ~/videoitk/app/deploy/alwaysdata/restore.sh ~/videoitk-data.tar.gz && rm ~/videoitk-data.tar.gz'
   rm /tmp/videoitk-data.tar.gz
   ```
3. Після переносу працюйте **лише на сайті**: локальна база більше не синхронізується.

> **Без переносу**: створіть себе суперадміном:
> `ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net 'cd ~/videoitk/app/backend && .venv/bin/python -m app.cli create-user --email ваша@пошта --name "Ім'"'"'я" --role superadmin'`

## Крок 7. Перевірка і безпека

Відкрийте `https://ACCOUNT.alwaysdata.net` і перевірте:
- вхід;
- YouTube «підключено»;
- обкладинки;
- розклад;
- вибір папки Zoom.

Потім:
1. **Збережіть ключ шифрування** в менеджері паролів:
   ```bash
   ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net 'cat ~/videoitk/data/secrets/.encryption_key'
   ```
2. **Букмарклет LMS**: перетягніть закладку заново з Налаштувань на сайті.

## Крок 8. Щоденний бекап

Панель → **Advanced → Scheduled tasks → Add**:
- Type: **Command**
- Command: `bash /home/ACCOUNT/videoitk/app/deploy/gcp/backup.sh`
- Періодичність: щодня, напр. о 03:30

Скрипт робить цілісний знімок бази й архівує дані та `.env` у `~/videoitk/backups`,
зберігаючи останні 7 днів. Окремо alwaysdata сам тримає бекапи за 3 дні.

Раз на тиждень-два забирайте копію на Mac (на випадок втрати акаунта):
```bash
mkdir -p ~/VideoITK-backups
scp 'ACCOUNT@ssh-ACCOUNT.alwaysdata.net:videoitk/backups/*' ~/VideoITK-backups/
```

---

## Оновлення

Після змін у коді:
```bash
git push
bash deploy/alwaysdata/deploy.sh ACCOUNT
```

## Корисне

| Що | Команда |
|---|---|
| Зайти на сервер | `ssh ACCOUNT@ssh-ACCOUNT.alwaysdata.net` |
| Перезапустити застосунок | `bash ~/videoitk/app/deploy/alwaysdata/restart.sh` (або панель → Sites → ⟳) |
| Логи | панель → **Logs**, або на сервері `ls ~/admin/logs/sites/` |
| Створити викладача | `cd ~/videoitk/app/backend && .venv/bin/python -m app.cli create-user --email … --name "…"` |
| Список користувачів | `cd ~/videoitk/app/backend && .venv/bin/python -m app.cli list-users` |
| Відновити з бекапу | `bash ~/videoitk/app/deploy/alwaysdata/restore.sh ~/videoitk/backups/videoitk-….tar.gz` |

`restore.sh` не видаляє поточні дані, а переносить їх у `~/videoitk/data.before-restore.<дата>`.

## Якщо щось не так

- **502 / сайт не відкривається.** Перевірте *Command* і *Working directory* у кроці 5, логи
  сайту, і що `deploy.sh` пройшов без помилок.
- **Перше відкриття довге.** Після ~30 хв без відвідувачів alwaysdata зупиняє застосунок,
  а наступний запит запускає його знову (кілька секунд). Це нормально.
- **«redirect_uri_mismatch».** У Google Console адреса має точно збігатися:
  `https://ACCOUNT.alwaysdata.net/api/youtube/oauth/callback`.
- **«FRONTEND_DIST: немає index.html».** Фронтенд не завантажився; запустіть `deploy.sh` ще раз.
- **Закінчується диск** (1 ГБ): `du -sh ~/videoitk/*`. Зменште `BACKUP_KEEP_DAYS` у `.env`.

## Обмеження безкоштовного тарифу

- 1 ГБ диска, 256 МБ RAM, ¼ CPU. Для ~10 викладачів цього вистачає, бо відео йдуть
  з браузера напряму в YouTube, а не через сервер.
- Тариф позначено «for personal needs». Якщо школа почне активно користуватися,
  розгляньте платний тариф або VPS: є готовий варіант для Docker (`deploy/gcp/`).
