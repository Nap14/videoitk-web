from __future__ import annotations

import json
import logging
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import requests

logger = logging.getLogger("videoitk.calendar_parser")

DAY_SHORT_UK: Dict[str, str] = {
    "Monday": "пн",
    "Tuesday": "вт",
    "Wednesday": "ср",
    "Thursday": "чт",
    "Friday": "пт",
    "Saturday": "сб",
    "Sunday": "нд",
}
DAYS_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Common Ukrainian & international first names used to distinguish "Тарас Мельник" -> surname "Мельник"
# vs "Коваленко Марк" -> surname "Коваленко".
COMMON_FIRST_NAMES = {
    "марк", "роман", "матвій", "георгій", "вікторія", "кіра", "нікіта", "микита", "назар",
    "володимир", "коля", "микола", "стас", "станіслав", "олександр", "саша", "максим", "артем",
    "данило", "даніїл", "давид", "іван", "дмитро", "тимофій", "богдан", "ілля", "денис", "єгор",
    "андрій", "михайло", "кирило", "гліб", "владислав", "влад", "захар", "макар", "лев", "платон",
    "олексій", "павло", "петро", "сергій", "юрій", "тараc", "тарас", "олег", "ігор", "вадим",
    "віталій", "євген", "євгеній", "костянтин", "святослав", "ярослав", "ростислав", "мирослав",
    "арсен", "арсеній", "лука", "орест", "деміян", "дем'ян", "степан", "федір",
    "софія", "анна", "ганна", "марія", "вероніка", "єва", "поліна", "аліса", "анастасія", "настя",
    "дарина", "дар'я", "даря", "злата", "мілана", "соломія", "катерина", "олена", "юлія", "ірина",
    "діана", "аріна", "каріна", "валерія", "маргарита", "христина", "ангеліна", "евеліна",
    "олександра", "віолетта", "уляна", "ярослава", "богдана", "тетяна", "наталія", "ольга",
}

NON_LESSON_HINTS = {
    "обід", "lunch", "стоматолог", "лікар", "зустріч", "мітинг", "meeting", "call",
    "англійська", "english", "вихідний", "відпустка",
}


class SubjectSpec:
    def __init__(
        self,
        pattern: str,
        canonical_ind: str,
        canonical_group: str,
        thumb_hints: Sequence[str],
        color: str,
        keywords: Sequence[str],
    ) -> None:
        self.regex = re.compile(pattern, re.IGNORECASE)
        self.canonical_ind = canonical_ind
        self.canonical_group = canonical_group
        self.thumb_hints = [h.lower() for h in thumb_hints]
        self.color = color
        self.keywords = [k.lower() for k in keywords]


# Ordered from most specific multi-word subjects to general ones
SUBJECT_SPECS: List[SubjectSpec] = [
    SubjectSpec(
        r"\bgame\s*space(?:\s*\d+(?:\.\d+)?)?\b|\bgs\b",
        canonical_ind="GameSpace",
        canonical_group="GameSpace",
        thumb_hints=["gs", "gamespace", "game_space"],
        color="#009f9f",
        keywords=["gamespace", "game space", "game", "gs", "геймспейс"],
    ),
    SubjectSpec(
        r"\broblox(?:\s*studio)?(?:\s*\d+(?:\.\d+)?)?\b|\bроблокс\b",
        canonical_ind="Roblox",
        canonical_group="Roblox",
        thumb_hints=["roblox"],
        color="#f1c40f",
        keywords=["roblox", "роблокс"],
    ),
    SubjectSpec(
        r"\bweb\s*pro(?:\s*\d+(?:\.\d+)?)?\b|\bвеб\s*про\b",
        canonical_ind="WebPro",
        canonical_group="WebPro",
        thumb_hints=["webpro", "web"],
        color="#49c943",
        keywords=["webpro", "web pro", "web", "веб"],
    ),
    SubjectSpec(
        r"\bjavascript\b|\bjs\b",
        canonical_ind="JS",
        canonical_group="JS",
        thumb_hints=["js", "javascript"],
        color="#f1c40f",
        keywords=["javascript", "js", "джаваскрипт"],
    ),
    SubjectSpec(
        r"\bunity\s*[-/]\s*c#|\bunity\s+c#",
        canonical_ind="Unity-C#",
        canonical_group="Unity-C#",
        thumb_hints=["unity"],
        color="#40c5cc",
        keywords=["unity", "c#", "юніті"],
    ),
    SubjectSpec(
        r"\bunity\s*pro(?:\s*\d+(?:\.\d+)?)?\b",
        canonical_ind="UnityPro",
        canonical_group="UnityPro",
        thumb_hints=["unity"],
        color="#40c5cc",
        keywords=["unitypro", "unity pro", "unity", "юніті"],
    ),
    SubjectSpec(
        r"\bunity(?:\s*\d+(?:\.\d+)?)?\b|\bюніті\b",
        canonical_ind="Unity",
        canonical_group="Unity",
        thumb_hints=["unity"],
        color="#40c5cc",
        keywords=["unity", "юніті"],
    ),
    SubjectSpec(
        r"\bpython\s*pro(?:\s*\d+(?:\.\d+)?)?\b",
        canonical_ind="Python",
        canonical_group="Python Pro",
        thumb_hints=["python"],
        color="#2f93dd",
        keywords=["python pro", "python", "пайтон", "пітон"],
    ),
    SubjectSpec(
        r"\bpython(?:\s*\d+(?:\.\d+)?)?\b|\bпайтон\b|\bпітон\b",
        canonical_ind="Python",
        canonical_group="Python",
        thumb_hints=["python"],
        color="#2f93dd",
        keywords=["python", "пайтон", "пітон"],
    ),
    SubjectSpec(
        r"\bblender(?:\s*pro)?(?:\s*\d+(?:\.\d+)?)?\b|\bблендер\b",
        canonical_ind="Blender",
        canonical_group="Blender",
        thumb_hints=["blender"],
        color="#eb8621",
        keywords=["blender", "блендер", "3d"],
    ),
    SubjectSpec(
        r"\bpc\s*power\b",
        canonical_ind="PCPower",
        canonical_group="PCPower",
        thumb_hints=["pcpower", "pc"],
        color="#8b5cf6",
        keywords=["pcpower", "pc power"],
    ),
    SubjectSpec(
        r"\bscratch(?:\s*\d+(?:\.\d+)?)?\b|\bскретч\b",
        canonical_ind="Scratch",
        canonical_group="Scratch",
        thumb_hints=["scratch"],
        color="#eb8621",
        keywords=["scratch", "скретч"],
    ),
    SubjectSpec(
        r"\bminecraft(?:\s*\d+(?:\.\d+)?)?\b|\bмайнкрафт\b",
        canonical_ind="Minecraft",
        canonical_group="Minecraft",
        thumb_hints=["minecraft"],
        color="#10b981",
        keywords=["minecraft", "майнкрафт"],
    ),
    SubjectSpec(
        r"\bweb(?:\s*dev)?(?:\s*\d+(?:\.\d+)?)?\b|\bhtml\b",
        canonical_ind="Web",
        canonical_group="Web",
        thumb_hints=["webpro", "web"],
        color="#49c943",
        keywords=["web", "html", "css", "веб"],
    ),
]


def normalize_alias_key(raw_title: str) -> str:
    cleaned = re.sub(r"\s+", " ", (raw_title or "").strip().lower())
    return cleaned[:255]


def extract_teacher_surname(user_name: str, existing_course_names: Iterable[str] = ()) -> str:
    """
    Infers the teacher's canonical surname as used in YouTube titles (e.g. 'Шевченко' from
    existing slots '.../Шевченко' or from user profile 'Шевченко О.' / 'Олена Шевченко').
    """
    trailing_counts: Counter[str] = Counter()
    for cname in existing_course_names:
        parts = [p.strip() for p in (cname or "").split("/") if p.strip()]
        if len(parts) >= 2:
            last = parts[-1]
            if not re.search(r"\d", last) and len(last) >= 3:
                trailing_counts[last] += 1
    if trailing_counts:
        return trailing_counts.most_common(1)[0][0]

    tokens = [
        t.strip(".,()")
        for t in re.split(r"\s+", (user_name or "").strip())
        if t.strip(".,()")
    ]
    # Filter out initials like "А" or "О.В"
    words = [w for w in tokens if len(w) > 2 and not re.match(r"^[А-ЯІЇЄҐA-Z](\.[А-ЯІЇЄҐA-Z])?$", w)]
    if not words:
        return tokens[0] if tokens else ""
    if len(words) == 1:
        return words[0]

    for w in words:
        if w.lower() not in COMMON_FIRST_NAMES:
            return w
    return words[-1]


def format_days_short(days: Iterable[str]) -> str:
    ordered = sorted(set(d for d in days if d in DAYS_ORDER), key=lambda d: DAYS_ORDER.index(d))
    return "-".join(DAY_SHORT_UK[d] for d in ordered)


def pick_thumbnail_id(
    subject: Optional[SubjectSpec],
    raw_title: str,
    thumbnails: Sequence[Dict[str, Any]],
) -> Optional[int]:
    if not thumbnails:
        return None
    by_stem: List[Tuple[str, int]] = [
        (Path(str(t.get("name", ""))).stem.lower(), int(t["id"])) for t in thumbnails if t.get("id")
    ]
    if subject:
        for hint in subject.thumb_hints:
            for stem, tid in by_stem:
                if stem == hint or hint in stem or stem in hint:
                    return tid

    low_title = (raw_title or "").lower()
    for stem, tid in by_stem:
        if len(stem) >= 2 and stem in low_title:
            return tid
    return None


def _detect_subject(text: str) -> Tuple[Optional[SubjectSpec], str]:
    """Returns (SubjectSpec, text_without_subject)."""
    for spec in SUBJECT_SPECS:
        m = spec.regex.search(text)
        if m:
            rem = (text[: m.start()] + " " + text[m.end() :]).strip()
            return spec, rem
    return None, text


def _pick_student_surname(
    name_words: List[str],
    known_surnames: Iterable[str],
    lms_courses: Sequence[Dict[str, Any]],
) -> str:
    if not name_words:
        return ""
    if len(name_words) == 1:
        return name_words[0]

    known_low = {s.lower(): s for s in known_surnames if s}
    for w in name_words:
        if w.lower() in known_low:
            return w

    # Check if one of the words appears in SendPulse LMS courses while isn't a common first name
    lms_blob = " ".join(str(c.get("name", "")).lower() for c in lms_courses)
    non_first = [w for w in name_words if w.lower() not in COMMON_FIRST_NAMES]
    if len(non_first) == 1:
        return non_first[0]
    for w in non_first:
        if len(w) >= 3 and w.lower() in lms_blob:
            return w
    if non_first:
        return non_first[0]
    return name_words[0]


def match_lms_course(
    raw_title: str,
    is_individual: bool,
    student_surname: str,
    student_words: Sequence[str],
    subject: Optional[SubjectSpec],
    days_of_week: Sequence[str],
    teacher_surname: str,
    lms_courses: Sequence[Dict[str, Any]],
) -> Tuple[str, Optional[str], float]:
    """
    Fuzzy-matches a calendar event against SendPulse LMS courses.
    Returns (lms_course_id, lms_course_name, confidence_0_to_1).
    """
    if not lms_courses:
        return "", None, 0.0

    days_short = format_days_short(days_of_week)
    best_id = ""
    best_name: Optional[str] = None
    best_score = 0.0
    runner_up = 0.0

    surname_low = student_surname.lower().strip()
    other_student_words = [w.lower() for w in student_words if w.lower() != surname_low and len(w) >= 3]
    teacher_low = teacher_surname.lower().strip()
    raw_tokens = {
        w.lower()
        for w in re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9#]+", raw_title)
        if len(w) >= 3 and w.lower() not in {"інд", "ind", "pro", "studio"}
    }

    for course in lms_courses:
        cid = str(course.get("id") or "").strip()
        cname = str(course.get("name") or "").strip()
        if not cid or not cname:
            continue
        clow = cname.lower()
        score = 0.0

        course_looks_ind = bool(re.search(r"\bінд\.?\b|\bind\.?\b", clow))
        if is_individual:
            if surname_low and len(surname_low) >= 3:
                if re.search(rf"\b{re.escape(surname_low)}\b", clow) or surname_low in clow:
                    score += 55.0
                else:
                    # Individual lesson without matching student surname in LMS course is very unlikely
                    score -= 25.0
            for ow in other_student_words:
                if ow in clow:
                    score += 14.0
            if course_looks_ind:
                score += 8.0
        else:
            if course_looks_ind:
                score -= 30.0
            if days_short and days_short in clow.replace(".", ""):
                score += 20.0
            for d in days_of_week:
                d_uk = DAY_SHORT_UK.get(d, "")
                if d_uk and re.search(rf"\b{re.escape(d_uk)}\b", clow.replace(".", " ")):
                    score += 7.0

        if subject:
            if any(kw in clow for kw in subject.keywords):
                score += 32.0
            else:
                # Penalize if LMS course explicitly mentions a DIFFERENT subject
                for other_spec in SUBJECT_SPECS:
                    if other_spec is not subject and any(okw in clow for okw in other_spec.keywords):
                        score -= 20.0
                        break

        if "pro" in raw_title.lower() and "pro" in clow:
            score += 6.0
        if "1.0" in raw_title.lower() and "1.0" in clow:
            score += 6.0

        if teacher_low and len(teacher_low) >= 3 and teacher_low in clow:
            score += 10.0

        # General token overlap fallback
        course_tokens = {
            w.lower()
            for w in re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9#]+", clow)
            if len(w) >= 3
        }
        overlap = len(raw_tokens & course_tokens)
        score += overlap * 5.0

        if score > best_score:
            runner_up = best_score
            best_score = score
            best_id = cid
            best_name = cname
        elif score > runner_up:
            runner_up = score

    # Require reasonable confidence so we don't attach a wrong LMS course ID silently
    min_threshold = 50.0 if is_individual else 32.0
    if best_score < min_threshold:
        return "", None, 0.0

    margin = best_score - runner_up
    confidence = min(0.96, max(0.45, (best_score / 95.0) * (0.85 if margin < 10 else 1.0)))
    return best_id, best_name, round(confidence, 2)


def is_event_from_school_admin(
    creator_email: str,
    organizer_email: str,
    school_admin_email: str,
) -> Optional[bool]:
    """
    Returns:
      - None if `school_admin_email` is not configured in school settings
      - True if event's creator or organizer matches `school_admin_email`
      - False if `school_admin_email` IS configured and event has a different creator/organizer
    """
    admin = (school_admin_email or "").strip().lower()
    if not admin:
        return None
    c_low = (creator_email or "").strip().lower()
    o_low = (organizer_email or "").strip().lower()
    if not c_low and not o_low:
        return None
    return c_low == admin or o_low == admin


def parse_calendar_event_heuristic(
    raw_title: str,
    days_of_week: Sequence[str],
    teacher_surname: str,
    thumbnails: Sequence[Dict[str, Any]] = (),
    lms_courses: Sequence[Dict[str, Any]] = (),
    known_surnames: Iterable[str] = (),
    creator_email: str = "",
    organizer_email: str = "",
    school_admin_email: str = "",
) -> Dict[str, Any]:
    """
    Deterministic Level-2 parser tailored for school lesson naming conventions:
      - 'інд.Коваленко Марк Game Space' -> 'Коваленко/GameSpace/Шевченко'
      - 'інд.Тарас Мельник Blender' -> 'Мельник/Blender/Шевченко'
      - 'Roblox Studio 1.0' (Mon, Wed) -> 'Roblox/пн-ср/Шевченко'
      - 'Python Pro' (Sat) -> 'Python Pro/Шевченко'
    """
    title = (raw_title or "").strip()
    low = title.lower()

    admin_check = is_event_from_school_admin(creator_email, organizer_email, school_admin_email)
    if admin_check is True:
        looks_non_lesson = False
    elif admin_check is False:
        # School admin email is configured, and this event was created by someone else
        # (e.g. teacher's personal tutoring or private event)
        looks_non_lesson = True
    else:
        looks_non_lesson = (
            any(h in low for h in NON_LESSON_HINTS)
            and not re.search(r"(?:^|\s)інд(?:\.|\s)", low)
        )

    ind_match = re.match(r"^\s*(?:інд|ind)\.?\s*(.*)$", title, flags=re.IGNORECASE)
    is_individual = ind_match is not None
    working = ind_match.group(1).strip() if ind_match else title

    # Also catch 'інд.' if placed at the end or middle
    if not is_individual and re.search(r"(?:^|\s)(?:інд|ind)(?:\.|\s|$)", working, flags=re.IGNORECASE):
        is_individual = True
        working = re.sub(r"(?:^|\s)(?:інд|ind)\.?(?=\s|$)", " ", working, flags=re.IGNORECASE).strip()

    subject, remainder = _detect_subject(working)

    # Strip leftover version numbers / punctuation from student name remainder
    remainder_clean = re.sub(r"\b(?:pro|studio|\d+(?:\.\d+)?)\b", " ", remainder, flags=re.IGNORECASE)
    name_words = [
        w for w in re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ'’-]+", remainder_clean) if len(w) >= 2
    ]
    if teacher_surname:
        name_words = [w for w in name_words if w.lower() != teacher_surname.lower()]

    student_surname = ""
    if is_individual:
        student_surname = _pick_student_surname(name_words, known_surnames, lms_courses)

    days_unique = sorted(set(d for d in days_of_week if d in DAYS_ORDER), key=lambda d: DAYS_ORDER.index(d))
    days_short = format_days_short(days_unique)

    # Build canonical YouTube course_name
    parts: List[str] = []
    if is_individual:
        subj_label = subject.canonical_ind if subject else (name_words[-1] if len(name_words) > 1 else "Курс")
        if student_surname:
            parts.append(student_surname)
        parts.append(subj_label)
    else:
        if subject:
            # Multi-day group uses compact subject ('Roblox/пн-ср/Шевченко', 'UnityPro/пн-ср/Шевченко')
            # Single-day group preserves 'Python Pro/Шевченко' or 'Unity-C#/Шевченко'
            subj_label = subject.canonical_ind if len(days_unique) >= 2 else subject.canonical_group
            parts.append(subj_label)
        else:
            cleaned_group = re.sub(r"\s+", " ", title).strip(" -_/")
            parts.append(cleaned_group or "Група")
        if len(days_unique) >= 2 and days_short:
            parts.append(days_short)

    if teacher_surname:
        parts.append(teacher_surname)

    course_name = "/".join(p for p in parts if p)
    thumb_id = pick_thumbnail_id(subject, title, thumbnails)
    color = subject.color if subject else "#3b82f6"

    lms_id, lms_name, lms_conf = match_lms_course(
        raw_title=title,
        is_individual=is_individual,
        student_surname=student_surname,
        student_words=name_words,
        subject=subject,
        days_of_week=days_unique,
        teacher_surname=teacher_surname,
        lms_courses=lms_courses,
    )

    return {
        "is_lesson": not looks_non_lesson,
        "is_individual": is_individual,
        "student_surname": student_surname,
        "subject": subject.canonical_ind if subject else None,
        "course_name": course_name,
        "lms_course_id": lms_id,
        "lms_course_name": lms_name,
        "lms_confidence": lms_conf,
        "thumbnail_id": thumb_id,
        "color": color,
        "match_method": "heuristic",
    }


def enrich_events_with_gemini(
    api_key: str,
    events_to_resolve: List[Dict[str, Any]],
    teacher_name: str,
    teacher_surname: str,
    existing_courses: Sequence[Dict[str, Any]],
    lms_courses: Sequence[Dict[str, Any]],
    thumbnails: Sequence[Dict[str, Any]],
    school_admin_email: str = "",
) -> Dict[str, Dict[str, Any]]:
    """
    Level-3 Gemini AI batch parser (`gemini-2.5-flash`).
    Takes unknown calendar events + SendPulse LMS courses + teacher's existing course examples,
    and returns a dict keyed by `alias_key` with refined `{is_lesson, course_name, lms_course_id, thumbnail_id}`.
    """
    cleaned_key = (api_key or "").strip()
    if not cleaned_key or not events_to_resolve:
        return {}

    rules = [
        "Індивідуальні уроки (починаються з 'інд.'): формат '<ПрізвищеУчня>/<Напрямок>/<ПрізвищеВикладача>', наприклад 'інд.Коваленко Марк Game Space' -> 'Коваленко/GameSpace/Шевченко', 'інд.Тарас Мельник Blender' -> 'Мельник/Blender/Шевченко' (завжди прізвище учня, а не ім'я; якщо в цієї ж родини/прізвища є дві різні дитини в розкладі, можна 'БондаренкоМарія/WebPro/Шевченко').",
        "Групові уроки 2+ рази на тиждень: формат '<Напрямок>/<дні>/<ПрізвищеВикладача>', наприклад 'Roblox Studio 1.0' у Monday+Wednesday -> 'Roblox/пн-ср/Шевченко', 'Unity Pro' -> 'UnityPro/пн-ср/Шевченко'.",
        "Групові уроки 1 раз на тиждень (наприклад субота): формат '<Напрямок>/<ПрізвищеВикладача>', наприклад 'Python Pro/Шевченко', 'Unity-C#/Шевченко'.",
        "Напрямки скорочуються: Game Space -> GameSpace, JavaScript -> JS, Web Pro -> WebPro, Roblox Studio 1.0 -> Roblox, Unity Pro -> UnityPro.",
        "Підбери lms_course_id ТІЛЬКИ зі списку lms_courses, якщо є впевнений збіг за прізвищем учня/групою та напрямком; якщо збігу немає — поверни порожній рядок ''.",
        "Підбери thumbnail_id зі списку thumbnails за напрямком курсу (або null).",
    ]
    if school_admin_email:
        rules.append(
            f"Головна адмінська пошта школи: '{school_admin_email}'. Якщо creator_email або organizer_email події НЕ збігається з '{school_admin_email}', це особиста подія викладача — обов'язково постав is_lesson=false."
        )
    else:
        rules.append(
            "Якщо подія явно особиста і не є уроком школи (напр. 'Англійська', 'Обід', 'Лікар', 'Зустріч'), постав is_lesson=false."
        )

    prompt_payload = {
        "teacher": {
            "full_name": teacher_name,
            "surname_for_youtube": teacher_surname,
        },
        "school_admin_email": school_admin_email,
        "naming_rules": rules,
        "existing_teacher_courses_examples": [
            {
                "course_name": c.get("course_name"),
                "lms_course_id": c.get("lms_course_id"),
            }
            for c in list(existing_courses)[:30]
        ],
        "thumbnails": [{"id": t.get("id"), "name": t.get("name")} for t in thumbnails],
        "lms_courses": [{"id": c.get("id"), "name": c.get("name")} for c in list(lms_courses)[:250]],
        "calendar_events": [
            {
                "alias_key": e["alias_key"],
                "raw_title": e["raw_title"],
                "days_of_week": e.get("days_of_week", []),
                "duration_minutes": e.get("duration_minutes", 50),
                "creator_email": e.get("creator_email", ""),
                "heuristic_suggestion": {
                    "course_name": e.get("course_name", ""),
                    "lms_course_id": e.get("lms_course_id", ""),
                    "thumbnail_id": e.get("thumbnail_id"),
                },
            }
            for e in events_to_resolve[:50]
        ],
    }

    system_instruction = (
        "Ти — асистент автоматизації онлайн-школи програмування. Поверни ВИКЛЮЧНО JSON-масив об'єктів "
        "для кожного елемента з calendar_events із полями: "
        '{"alias_key": string, "is_lesson": boolean, "course_name": string, '
        '"lms_course_id": string, "thumbnail_id": number | null}.'
    )

    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [
            {
                "role": "user",
                "parts": [{"text": json.dumps(prompt_payload, ensure_ascii=False)}],
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    try:
        res = requests.post(
            url,
            headers={"x-goog-api-key": cleaned_key, "Content-Type": "application/json"},
            json=body,
            timeout=25,
        )
        if res.status_code != 200:
            logger.warning("Gemini API returned %s: %s", res.status_code, res.text[:250])
            return {}
        data = res.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return {}
        parts = candidates[0].get("content", {}).get("parts") or []
        raw_text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not raw_text:
            return {}
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict):
            parsed = parsed.get("items") or parsed.get("events") or parsed.get("results") or []
        if not isinstance(parsed, list):
            return {}

        valid_lms_ids = {str(c.get("id")) for c in lms_courses if c.get("id")}
        valid_thumb_ids = {int(t["id"]) for t in thumbnails if t.get("id") is not None}

        out: Dict[str, Dict[str, Any]] = {}
        for item in parsed:
            if not isinstance(item, dict):
                continue
            akey = str(item.get("alias_key") or "").strip()
            if not akey:
                continue
            lms_cid = str(item.get("lms_course_id") or "").strip()
            if valid_lms_ids and lms_cid and lms_cid not in valid_lms_ids:
                lms_cid = ""
            raw_tid = item.get("thumbnail_id")
            tid: Optional[int] = None
            if isinstance(raw_tid, int) and raw_tid in valid_thumb_ids:
                tid = raw_tid
            out[akey] = {
                "is_lesson": bool(item.get("is_lesson", True)),
                "course_name": str(item.get("course_name") or "").strip(),
                "lms_course_id": lms_cid,
                "thumbnail_id": tid,
            }
        return out
    except Exception:
        logger.exception("Gemini AI calendar enrichment failed; falling back to local heuristic")
        return {}
