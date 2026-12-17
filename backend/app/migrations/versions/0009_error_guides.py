"""Guides for teachers: what to do about an error. Starts with the known ones; the superadmin edits them later.

Revision ID: 0009_error_guides
Revises: 0008_invite_max_uses
Create Date: 2026-12-17
"""
from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0009_error_guides"
down_revision = "0008_invite_max_uses"
branch_labels = None
depends_on = None

RESYNC = "Відкрийте «Історію» і натисніть «Досинхронізувати LMS». Відео завантажувати ще раз не треба."

# (title, phrases, steps)
GUIDES = [
    (
        "У курсі LMS немає уроку з цією датою",
        ["не знайдено в курсі"],
        [
            "Відкрийте цей курс у SendPulse і знайдіть урок.",
            "Додайте в назву уроку його дату в такому вигляді: 16.12.26. Якщо уроку ще немає, створіть його.",
            RESYNC,
            "Якщо до групи прив'язано не той курс, виправте його в «Розкладі». Потім в «Історії» збережіть «YouTube CSV» "
            "і завантажте цей файл на сторінці «Завантаження» в режимі «LMS із CSV».",
        ],
    ),
    (
        "Урок зараз відкритий у SendPulse",
        ["SendPulse (409)"],
        [
            "Закрийте всі вкладки SendPulse з цим курсом або уроком. Якщо урок редагує хтось інший, попросіть і його.",
            RESYNC,
        ],
    ),
    (
        "Токен LMS застарів або його немає",
        ["Токен LMS стух", "Відсутній LMS токен", "Токен SendPulse недійсний"],
        ["Натисніть індикатор LMS у шапці сайту і вставте новий токен.", RESYNC],
    ),
    (
        "До групи не прив'язано курс LMS",
        ["Не вказано LMS Course ID"],
        [
            "У «Розкладі» відкрийте урок цієї групи, виберіть курс у LMS і збережіть.",
            "В «Історії» збережіть «YouTube CSV».",
            "На сторінці «Завантаження» виберіть режим «LMS із CSV» і завантажте цей файл.",
        ],
    ),
    (
        "SendPulse тимчасово не відповідає",
        ["SendPulse (50", "login.sendpulse.com"],
        ["Зачекайте 5–10 хвилин.", RESYNC],
    ),
    (
        "Файла вже немає на диску",
        ["Файл відео недоступний", "Локальний .mp4 файл недоступний"],
        [
            "Перевірте «Історію»: якщо відео там є, воно вже на YouTube. Після завантаження сайт міг видалити папку з диска.",
            "Якщо в «Історії» його немає, виберіть папку Zoom ще раз і повторіть завантаження.",
        ],
    ),
    (
        "Завантаження обірвалося",
        ["Failed to fetch", "Завантаження перервано після", "Завантаження почалося, але не завершилося"],
        [
            "Перевірте інтернет. Вимкніть VPN або блокувальник реклами, якщо вони є.",
            "Оновіть сторінку, виберіть папку Zoom ще раз і натисніть «Завантажити».",
            "Не закривайте вкладку і не давайте комп'ютеру заснути до кінця завантаження.",
        ],
    ),
    (
        "Сесія завантаження закінчилася",
        ["Сесія завантаження YouTube закінчилась"],
        ["Натисніть «Завантажити» біля цього відео ще раз."],
    ),
    (
        "YouTube не підключено",
        ["YouTube не підключено"],
        ["Відкрийте «Налаштування» і підключіть YouTube-канал.", "Поверніться на «Завантаження» і повторіть."],
    ),
    (
        "Вичерпано ліміт YouTube",
        ["uploadLimitExceeded", "exceeded the number of videos", "quotaExceeded", "exceeded your"],
        ["YouTube обмежує кількість завантажень. Спробуйте завтра.", "Не видаляйте відео з диска до того часу."],
    ),
    (
        "Відео є, але обкладинка або плейлист не додалися",
        ["помилка обкладинки", "помилка плейлиста"],
        ["Відео вже на YouTube, завантажувати ще раз не треба.", "Додайте обкладинку або плейлист вручну в YouTube Studio."],
    ),
    (
        "Сайт не знає, чи є відео в уроці",
        ["Детальна інформація відсутня"],
        [
            "Відкрийте цей урок у SendPulse: можливо, відео там уже є.",
            "Якщо його немає, додайте в урок посилання на YouTube вручну.",
        ],
    ),
    (
        "Це не помилка",
        ["Режим Тільки YouTube"],
        ["Відео завантажували в режимі «Тільки YouTube», тому в LMS його не додавали."],
    ),
]


def upgrade() -> None:
    if "error_guides" in sa.inspect(op.get_bind()).get_table_names():
        return
    table = op.create_table(
        "error_guides",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("phrases", sa.Text(), nullable=False),
        sa.Column("steps", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_error_guides_id", "error_guides", ["id"])
    now = datetime.now(timezone.utc)
    op.bulk_insert(
        table,
        [{"title": t, "phrases": "\n".join(p), "steps": "\n".join(s), "updated_at": now} for t, p, s in GUIDES],
    )


def downgrade() -> None:
    op.drop_index("ix_error_guides_id", table_name="error_guides")
    op.drop_table("error_guides")
