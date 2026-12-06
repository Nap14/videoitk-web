# Деплой VideoITK на Google Cloud (безкоштовна VM e2-micro)

Результат: `https://ваш-домен` працює 24/7, HTTPS-сертифікат оновлюється сам,
щодня робиться бекап (на сервері + у Cloud Storage).

Схема: **Caddy (HTTPS) → nginx (фронтенд) → FastAPI (бекенд) → SQLite**.
Усі дані лежать в одній папці на сервері: `/opt/videoitk/data`.
Postgres тут свідомо не використовується: на 1 ГБ RAM він зайвий, а SQLite для ~10
викладачів більш ніж достатньо. Перейти на Postgres можна пізніше.

Безкоштовні ліміти Google ([джерело](https://docs.cloud.google.com/free/docs/free-cloud-features)):
1 VM `e2-micro` в регіонах `us-west1` / `us-central1` / `us-east1`, 30 ГБ **standard**
диска, 1 ГБ вихідного трафіку на місяць, 5 ГБ у Cloud Storage (ті самі регіони).
Усе, що понад ліміти, оплачується, тому нижче є кроки, як цього уникнути.

Час: ~1 година вперше.

---

## Крок 1. Акаунт Google Cloud і захист від витрат

> **Два різні акаунти — це нормально.** Сервер (VM, bucket, білінг) може бути у
> **вашому особистому** Google-акаунті, а OAuth-клієнт для YouTube лишається в
> **проєкті школи**. Вони ніяк не пов'язані: OAuth-клієнту потрібна лише адреса сайту,
> а не те, де стоїть сервер. Білінг/картка у проєкті школи **не потрібні**: OAuth і
> YouTube Data API безкоштовні.

1. Зайдіть на <https://console.cloud.google.com> **особистим** акаунтом і створіть новий
   проєкт, напр. `videoitk-hosting`.
2. Підключіть білінг до цього проєкту (ваша картка). Google дасть $300 пробних кредитів на 90 днів.
3. ⚠️ **Одразу натисніть «Activate full account» / «Активувати повний акаунт»**
   (банер угорі або *Billing → Overview*). Якщо пробний період закінчиться без цього,
   Google **зупинить і через 30 днів видалить VM**. Free Tier при цьому лишається безкоштовним.
4. *Billing → Budgets & alerts → Create budget*: сума **$1**, сповіщення на 50/90/100 %.
   Так ви одразу дізнаєтесь, якщо щось почне коштувати гроші.

## Крок 2. Створити віртуальну машину

*Compute Engine → VM instances → Create instance* (якщо просить, увімкніть Compute Engine API).

| Поле | Значення |
|---|---|
| Name | `videoitk` |
| Region | **`us-east1` (South Carolina)**: найближчий до України з безкоштовних |
| Zone | будь-яка |
| Machine configuration | **E2** → тип **`e2-micro`** |
| Boot disk → Change | OS **Debian 12**, тип **Standard persistent disk** (не Balanced!), розмір **30 GB** |
| Snapshot schedule / Backup (якщо є) | **вимкнути**: знімки не безкоштовні, бекап робимо самі |
| Observability / Ops Agent (якщо є галочка) | **вимкнути**: з'їдає RAM |
| Firewall | ✅ Allow HTTP traffic, ✅ Allow HTTPS traffic |
| Security → Access scopes | **Set access for each API** → **Storage: Read Write** (для бекапів у Cloud Storage) |

Унизу праворуч має бути оцінка вартості з позначкою про free tier. Натисніть **Create**.

### Статична IP-адреса

*VPC network → IP addresses*. Знайдіть зовнішню адресу VM (тип *Ephemeral*) →
⋮ → **Promote to static IP address**. Тепер адреса не зміниться після перезапуску.

> Google в документації Free Tier прямо не пише, чи безкоштовна зовнішня IP для e2-micro.
> Через 2–3 дні загляньте в *Billing → Reports*. Бюджет на $1 теж попередить.

## Крок 3. Домен

**Варіант А: безкоштовний DuckDNS (5 хвилин)**
1. <https://www.duckdns.org>: увійдіть (наприклад, через Google).
2. Створіть піддомен, напр. `videoitk` → отримаєте `videoitk.duckdns.org`.
3. У поле *current ip* вставте статичну IP з кроку 2 → *update ip*.

**Варіант Б: піддомен школи.** Попросіть адміна сайту додати DNS-запис
`A  video.школа.ua → <ваша статична IP>`.

Перевірка (на Mac): `dig +short videoitk.duckdns.org` має показати вашу IP.

## Крок 4. Google OAuth для продакшну

Цей крок робиться **в акаунті/проєкті школи**, де вже є ваш YouTube OAuth
(не там, де VM). Картка там не потрібна.

1. **Credentials → Create credentials → OAuth client ID → Web application**
   (саме Web: ваш нинішній клієнт типу *Desktop/installed* не приймає https-адресу повернення).
   - *Authorized JavaScript origins*: `https://ваш-домен`
     (щоб відео йшли з браузера напряму в YouTube, а не через сервер).
   - *Authorized redirect URIs*: `https://ваш-домен/api/youtube/oauth/callback`
   - Збережіть **Client ID** і **Client secret**: вони знадобляться в кроці 6.
2. **OAuth consent screen** (або *Google Auth Platform → Audience*) → **Publish app / In production**.
   У режимі *Testing* токени YouTube живуть лише 7 днів. Без перевірки Google при вході
   покаже «додаток не перевірено» → *Advanced → Go to …*: це нормально для внутрішнього інструменту.
3. Переконайтесь, що в *Enabled APIs* є **YouTube Data API v3**.

Наявні підключення YouTube (ваше й спільне шкільне) продовжать працювати: вони
прив'язані до старого клієнта, а новий використовується лише для нових підключень.

## Крок 5. Bucket для бекапів (рекомендовано)

В **особистому** проєкті (там само, де VM). *Cloud Storage → Buckets → Create*:
- Name: унікальне, напр. `videoitk-backups-<щось-своє>`
- Location type: **Region** → **`us-east1`** (той самий, що VM; інакше не безкоштовно)
- Storage class: **Standard**; Public access: **Prevent** (залишити ввімкненим)
- Create

Потім у bucket → **Lifecycle → Add a rule → Delete object → Age 30 days**.
Так старі бекапи видалятимуться самі, і обсяг не перевищить 5 ГБ.

## Крок 6. Налаштувати сервер

*Compute Engine → VM instances* → кнопка **SSH** біля `videoitk` (відкриється термінал у браузері).

```bash
sudo apt-get update && sudo apt-get install -y git
sudo mkdir -p /opt/videoitk
sudo git clone https://github.com/Nap14/videoitk-web.git /opt/videoitk/app
sudo chown -R "$USER": /opt/videoitk/app
cd /opt/videoitk/app
sudo bash deploy/gcp/setup-server.sh
```

Скрипт робить таке: swap 2 ГБ, Docker, автоматичні оновлення безпеки, папки
`/opt/videoitk/data` і `/opt/videoitk/backups`, щоденний бекап о 03:30 UTC.

**Закрийте вікно SSH і відкрийте знову** (щоб Docker працював без `sudo`), потім:

```bash
cd /opt/videoitk/app
bash deploy/gcp/make-env.sh
```

Скрипт спитає домен, Client ID/Secret з кроку 4 і bucket з кроку 5 (`gs://назва-bucket`)
і створить файл `.env`. Ключі шифрування генеруються автоматично під час першого запуску.

## Крок 7. Перенести ваші локальні дані (щоб не починати з нуля)

Переносяться користувачі, обкладинки, розклад, історія, підключення YouTube і токени LMS.

**На Mac:**
1. Зупиніть `start_local.sh` (Ctrl+C).
2. Запакуйте дані:
   ```bash
   cd ~/videoITK/videoitk-web
   COPYFILE_DISABLE=1 tar -czf ~/Desktop/videoitk-data.tar.gz -C backend/data .
   ```

**У вікні SSH:** ⚙️ (або *Upload file* угорі праворуч) → виберіть `videoitk-data.tar.gz`,
файл з'явиться в домашній папці. Потім:

```bash
cd /opt/videoitk/app
sudo bash deploy/gcp/restore.sh ~/videoitk-data.tar.gz
rm ~/videoitk-data.tar.gz
```

Перший запуск збирає образи: на e2-micro це **5–15 хвилин**, це нормально.

Після переносу працюйте **лише на сервері**: локальна база більше не синхронізується.

> **Якщо не переносите дані**, просто запустіть
> `docker compose -f docker-compose.gcp.yml up -d --build` і створіть себе:
> `docker compose -f docker-compose.gcp.yml exec backend python -m app.cli create-user --email ваша@пошта --name "Ім'я" --role superadmin`

## Крок 8. Перевірка

```bash
docker compose -f docker-compose.gcp.yml ps        # усі сервіси Up, backend (healthy)
curl -s https://ваш-домен/api/health              # {"status":"ok",...}
```

Відкрийте `https://ваш-домен` і перевірте:
- вхід;
- YouTube «підключено»;
- обкладинки;
- розклад;
- вибір папки Zoom (працює тільки на HTTPS).

Потім:
1. **Збережіть ключ шифрування** в менеджері паролів:
   ```bash
   sudo cat /opt/videoitk/data/secrets/.encryption_key
   ```
   Без нього бекап не відновить токени YouTube/LMS.
2. **Перевірте бекап:**
   ```bash
   sudo /opt/videoitk/app/deploy/gcp/backup.sh
   ```
   Файл має з'явитися в `/opt/videoitk/backups` і в bucket.
3. **Букмарклет LMS**: перетягніть закладку заново з Налаштувань на робочому сайті
   (стара веде на localhost).

---

## Щоденна робота

| Що | Команда (у `/opt/videoitk/app`) |
|---|---|
| Оновити до останньої версії з GitHub | `bash deploy/gcp/update.sh` |
| Логи бекенду | `docker compose -f docker-compose.gcp.yml logs -f --tail=100 backend` |
| Перезапустити | `docker compose -f docker-compose.gcp.yml restart` |
| Створити викладача вручну | `docker compose -f docker-compose.gcp.yml exec backend python -m app.cli create-user --email … --name "…"` |
| Список користувачів | `docker compose -f docker-compose.gcp.yml exec backend python -m app.cli list-users` |
| Бекап зараз | `sudo deploy/gcp/backup.sh` |
| Відновити з бекапу | `sudo bash deploy/gcp/restore.sh /opt/videoitk/backups/videoitk-….tar.gz` |
| Відновити з bucket | `gcloud storage cp gs://bucket/videoitk-….tar.gz ~/` → restore.sh |
| Журнал бекапів | `cat /var/log/videoitk-backup.log` |

`restore.sh` не видаляє поточні дані, а переносить їх у `/opt/videoitk/data.before-restore.<дата>`.

## Якщо щось не так

- **Сайт не відкривається / помилка сертифіката.** Перевірте, що домен вказує на IP VM
  (`dig +short домен`) і що у VM увімкнені HTTP/HTTPS у Firewall. Логи:
  `docker compose -f docker-compose.gcp.yml logs caddy`.
- **«redirect_uri_mismatch» при підключенні YouTube.** У Google Console адреса має
  точно збігатися: `https://домен/api/youtube/oauth/callback`, без слеша в кінці.
- **Збірка падає або сервер «завис».** `free -h`: swap має бути 2 ГБ. Якщо ні, запустіть
  `setup-server.sh` ще раз.
- **Закінчується диск.** `df -h`; почистити старі образи: `docker system prune -af`.
- **Бекап не вантажиться в bucket** («403» у журналі). У VM не той Access scope.
  Зупиніть VM → *Edit* → *Access scopes* → Storage: Read Write → запустіть знову.

## Що безкоштовно, а що ні

- ✅ VM e2-micro, 30 ГБ standard диска, бекапи до 5 ГБ у bucket у тому ж US-регіоні.
- ✅ Відео в YouTube ідуть **з браузера напряму**, а не через сервер, тож трафік VM мінімальний.
  Якщо в Google Console не додати *JavaScript origin*, відео підуть через сервер-проксі,
  а це вихідний трафік понад безкоштовний 1 ГБ. Тому крок 4.1 обов'язковий.
- ❌ Balanced/SSD диск, знімки дисків, другий сервер, регіони поза списком.
