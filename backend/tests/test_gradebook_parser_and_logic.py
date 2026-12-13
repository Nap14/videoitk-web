from __future__ import annotations

from datetime import date, datetime, time
from types import SimpleNamespace

import pytest
from gradebook_fixtures import COL_02_12, COL_07_12, COL_30_11, CUSTOM_GREEN, build_sheet

from app.services.google_sheets_service import (
    CellUpdate,
    GradebookError,
    TopicUpdate,
    build_autofill_preview,
    build_update_requests,
    confident_tab,
    extract_spreadsheet_id,
    is_green_background,
    lesson_debts,
    parse_gradebook_tab,
    resolve_label_dates,
    rgb_hex,
    suggest_tabs_for_course,
    typical_grade,
)
from app.services.lms_service import extract_lesson_topic
from app.services.schedule_matcher import safe_zoneinfo

TODAY = date(2026, 12, 11)
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=safe_zoneinfo("Europe/Kyiv"))


def _tab(**kw):  # type: ignore[no-untyped-def]
    return parse_gradebook_tab(build_sheet(**kw), today=TODAY)


# --- parsing ---------------------------------------------------------------------------------

def test_parses_rows_merges_and_month_separator() -> None:
    tab = _tab()
    assert (tab.topic_row, tab.date_row, tab.header_row, tab.first_student_row) == (1, 2, 3, 5)
    assert [(lc.class_col, lc.extra_col, lc.date_label, lc.date_iso) for lc in tab.lessons] == [
        (COL_30_11, COL_30_11 + 1, "30.11", "2026-11-30"),
        (COL_02_12, COL_02_12 + 1, "02.12", "2026-12-02"),
        (COL_07_12, COL_07_12 + 1, "07.12", "2026-12-07"),
    ]
    assert [lc.topic for lc in tab.lessons] == ["Бонус стрибка та невразливості", "", "Двері та ключі"]


def test_reads_students_until_the_first_empty_name() -> None:
    tab = _tab()
    assert [s.name for s in tab.students] == ["Іваненко Петро", "Петренко Анна"]
    s1, s2 = tab.students
    assert s1.row_idx == 5 and s1.total_score == "9,00"
    c = s1.cells[COL_30_11]
    assert (c.attended, c.class_grade, c.extra_grade) == (True, 5, 4)
    c = s1.cells[COL_02_12]
    assert (c.attended, c.class_grade) == (True, None)
    assert s1.cells[COL_07_12].attended is False  # white is not green
    c = s2.cells[COL_02_12]
    assert (c.attended, c.class_grade, c.extra_grade) == (False, None, 3)


def test_green_detection_and_the_teachers_shade_is_kept() -> None:
    assert is_green_background({"red": 0.4157, "green": 0.6588, "blue": 0.3098})
    assert not is_green_background({"red": 1, "green": 1, "blue": 1})
    assert not is_green_background({"red": 0.9, "green": 0.9, "blue": 0.2})  # yellow
    assert not is_green_background(None)
    assert rgb_hex(_tab().green) == "#6aa84f"
    assert _tab(green=CUSTOM_GREEN).green == pytest.approx(CUSTOM_GREEN)


def test_non_standard_value_is_read_only_raw() -> None:
    sheet = build_sheet()
    sheet["data"][0]["rowData"][5]["values"][COL_07_12] = {"formattedValue": "н", "effectiveValue": {"stringValue": "н"}}
    tab = parse_gradebook_tab(sheet, today=TODAY)
    c = tab.students[0].cells[COL_07_12]
    assert c.class_grade is None and c.class_raw == "н"


def test_year_rolls_over_from_december_to_january() -> None:
    got = resolve_label_dates(["01.09", "30.12", "05.01", "xx", "20.05"], date(2026, 12, 11))
    assert got == [date(2026, 9, 1), date(2026, 12, 30), date(2027, 1, 5), None, date(2027, 5, 20)]
    # In spring, a sheet starting in September belongs to the previous calendar year
    assert resolve_label_dates(["15.09"], date(2027, 3, 1)) == [date(2026, 9, 15)]


def test_a_repeated_date_is_not_a_new_year() -> None:
    # Seen in a real tab: "29.12" and "30.12" written twice at the end
    got = resolve_label_dates(["29.12", "30.12", "29.12", "30.12"], date(2026, 12, 11))
    assert {d.year for d in got if d} == {2026}


def test_a_summer_course_from_june_is_this_years() -> None:
    assert resolve_label_dates(["01.06", "08.06", "07.12"], date(2026, 12, 11))[0] == date(2026, 6, 1)


def test_semester_banners_fix_the_year() -> None:
    labels = ["08.09", "24.12", "12.01", "10.06", "07.09", "30.12"]
    sems = [("осінь", 2025), None, ("весна", 2026), None, ("осінь", 2026), None]
    got = resolve_label_dates(labels, date(2026, 12, 11), sems)
    assert got == [
        date(2025, 9, 8), date(2025, 12, 24), date(2026, 1, 12), date(2026, 6, 10), date(2026, 9, 7), date(2026, 12, 30)
    ]


def test_lessons_before_the_first_banner_end_before_it() -> None:
    # "Грудень..Червень" with no banner, then "ОСІНЬ 2026": the first part is Dec 2025 - Jun 2026
    labels = ["02.12", "13.01", "30.06", "01.09", "08.12"]
    got = resolve_label_dates(labels, date(2026, 12, 11), [None, None, None, ("осінь", 2026), None])
    assert got[0] == date(2025, 12, 2) and got[2] == date(2026, 6, 30) and got[4] == date(2026, 12, 8)


def test_filled_lessons_stay_in_the_past() -> None:
    # A tab with no banner running Oct 2025 - Dec 2026, filled in up to last week
    labels = ["27.10", "20.12", "10.01", "15.08", "12.09", "05.12", "26.12"]
    filled = [True, True, True, True, True, True, False]
    got = resolve_label_dates(labels, date(2026, 12, 11), filled=filled)
    assert got[0] == date(2025, 10, 27) and got[5] == date(2026, 12, 5) and got[6] == date(2026, 12, 26)


def test_semester_banner_in_the_sheet_is_used() -> None:
    sheet = build_sheet()
    sheet["data"][0]["rowData"][0]["values"][COL_30_11] = {"formattedValue": "ОСІНЬ 2025"}
    tab = parse_gradebook_tab(sheet, today=TODAY)
    assert [lc.date_iso for lc in tab.lessons] == ["2025-11-30", "2025-12-02", "2025-12-07"]


# --- writing ---------------------------------------------------------------------------------

def test_update_requests_use_narrow_field_masks_and_never_touch_columns_a_to_c() -> None:
    tab = _tab(green=CUSTOM_GREEN)
    reqs = build_update_requests(
        tab,
        [TopicUpdate(class_col=COL_02_12, date_label="02.12", topic="  Робота зі скриптами ")],
        [
            CellUpdate(row_idx=5, class_col=COL_02_12, date_label="02.12", student_name="Іваненко Петро", class_grade=4),
            CellUpdate(row_idx=6, class_col=COL_07_12, date_label="07.12", student_name="Петренко Анна", attended=True, class_grade=5),
            CellUpdate(row_idx=6, class_col=COL_02_12, date_label="02.12", student_name="Петренко Анна", extra_grade=None),
        ],
    )
    fields = [r["updateCells"]["fields"] for r in reqs]
    assert set(fields) <= {"userEnteredValue", "userEnteredFormat.backgroundColor"}
    assert all(r["updateCells"]["start"]["columnIndex"] >= 3 for r in reqs)
    assert all(r["updateCells"]["start"]["sheetId"] == 77 for r in reqs)

    topic = reqs[0]["updateCells"]
    assert topic["start"] == {"sheetId": 77, "rowIndex": 1, "columnIndex": COL_02_12}
    assert topic["rows"][0]["values"][0] == {"userEnteredValue": {"stringValue": "Робота зі скриптами"}}

    grade = reqs[1]["updateCells"]
    assert grade["rows"][0]["values"][0] == {"userEnteredValue": {"numberValue": 4.0}}

    bg = reqs[2]["updateCells"]
    assert bg["fields"] == "userEnteredFormat.backgroundColor"
    assert bg["rows"][0]["values"][0]["userEnteredFormat"]["backgroundColor"] == pytest.approx(CUSTOM_GREEN)

    cleared = reqs[4]["updateCells"]
    assert cleared["start"]["columnIndex"] == COL_02_12 + 1  # extra column
    assert cleared["rows"][0]["values"][0] == {}


def test_absent_mark_paints_white() -> None:
    reqs = build_update_requests(
        _tab(), [], [CellUpdate(row_idx=5, class_col=COL_02_12, date_label="02.12", student_name="Іваненко Петро", attended=False)]
    )
    assert reqs[0]["updateCells"]["rows"][0]["values"][0]["userEnteredFormat"]["backgroundColor"] == {
        "red": 1.0,
        "green": 1.0,
        "blue": 1.0,
    }


@pytest.mark.parametrize(
    "update",
    [
        CellUpdate(row_idx=5, class_col=COL_02_12, date_label="02.12", student_name="Хтось Інший", class_grade=4),
        CellUpdate(row_idx=7, class_col=COL_02_12, date_label="02.12", student_name="", class_grade=4),
        CellUpdate(row_idx=4, class_col=COL_02_12, date_label="02.12", student_name="", class_grade=4),  # the "№" header row
        CellUpdate(row_idx=5, class_col=1, date_label="02.12", student_name="Іваненко Петро", class_grade=4),  # column B
        CellUpdate(row_idx=5, class_col=5, date_label="02.12", student_name="Іваненко Петро", class_grade=4),  # separator
    ],
)
def test_stale_or_forbidden_targets_are_rejected(update: CellUpdate) -> None:
    with pytest.raises(GradebookError):
        build_update_requests(_tab(), [], [update])


def test_topic_for_a_moved_column_is_rejected_and_grades_are_validated() -> None:
    with pytest.raises(GradebookError) as e:
        build_update_requests(_tab(), [TopicUpdate(class_col=COL_02_12, date_label="03.12", topic="x")], [])
    assert e.value.status_code == 409
    with pytest.raises(GradebookError):
        build_update_requests(
            _tab(), [], [CellUpdate(row_idx=5, class_col=COL_02_12, date_label="02.12", student_name="Іваненко Петро", class_grade=6)]
        )


# --- debts -----------------------------------------------------------------------------------

def test_debts() -> None:
    debts = {d["date_label"]: d for d in lesson_debts(_tab(), [], set(), now_school=NOW)}
    assert "30.11" not in debts  # topic, green and grades are all there
    assert debts["02.12"]["kinds"] == ["missing_topic", "missing_grades"]
    assert debts["02.12"]["missing_grades"] == 1  # the homework-only student is not a debt
    assert debts["07.12"]["kinds"] == ["unmarked"]

    ignored = {d["date_label"] for d in lesson_debts(_tab(), [], {"2026-12-07"}, now_school=NOW)}
    assert ignored == {"02.12"}
    # the same day cancelled a year earlier does not hide this year's lesson
    assert len(lesson_debts(_tab(), [], {"2025-12-07"}, now_school=NOW)) == 2


def test_unticked_checkboxes_do_not_count_as_filled_lessons() -> None:
    sheet = build_sheet()
    rows = sheet["data"][0]["rowData"]
    rows[0]["values"][COL_30_11] = {}  # no semester banner
    for r in (5, 6):
        rows[r]["values"][COL_07_12] = {"formattedValue": "FALSE", "effectiveValue": {"boolValue": False}}
    # 07.12 is more than a week ahead: read as "filled", it would push the whole tab to 2025
    tab = parse_gradebook_tab(sheet, today=date(2026, 11, 25))
    assert [lc.date_iso for lc in tab.lessons] == ["2026-11-30", "2026-12-02", "2026-12-07"]


def test_todays_lesson_is_a_debt_only_after_it_ended() -> None:
    sheet = build_sheet()
    sheet["data"][0]["rowData"][2]["values"][COL_07_12] = {"formattedValue": "11.12"}
    slot = SimpleNamespace(day_of_week="Friday", start_time=time(18, 0), duration_minutes=50)
    tab = parse_gradebook_tab(sheet, today=TODAY)
    before = {d["date_label"] for d in lesson_debts(tab, [slot], set(), now_school=NOW)}
    after = {d["date_label"] for d in lesson_debts(tab, [slot], set(), now_school=NOW.replace(hour=19))}
    assert "11.12" not in before and "11.12" in after


def test_old_lessons_are_outside_the_window() -> None:
    later = NOW.replace(year=2027, month=1, day=10)
    assert {d["date_label"] for d in lesson_debts(_tab(), [], set(), now_school=later)} == set()


# --- autofill --------------------------------------------------------------------------------

def test_typical_grade_from_the_students_average() -> None:
    s1, s2 = _tab().students
    assert typical_grade(s1) == 5  # (5 + 4) / 2 = 4.5 -> 5
    assert typical_grade(s2) == 4  # (4 + 3) / 2 = 3.5 -> 4
    s2.cells.clear()
    assert typical_grade(s2, default_grade=5) == 5  # no history yet


def test_autofill_only_green_cells_by_default() -> None:
    props = build_autofill_preview(_tab(), ["2026-12-02", "07.12"], today=TODAY)
    assert props == [
        {
            "row_idx": 5,
            "class_col": COL_02_12,
            "student_name": "Іваненко Петро",
            "date_label": "02.12",
            "source": "autofill",
            "comment": None,
            "class_grade": 5,
        }
    ]


def test_autofill_marks_everyone_present_on_an_unmarked_lesson() -> None:
    props = build_autofill_preview(
        _tab(), ["2026-12-07"], mark_all_present_if_unmarked=True, fill_extra=True, today=TODAY
    )
    assert [(p["row_idx"], p.get("attended"), p.get("class_grade"), p.get("extra_grade")) for p in props] == [
        (5, True, 5, 5),
        (6, True, 4, 4),
    ]
    # 02.12 already has marks: nobody is marked present there, the absent student stays absent
    props = build_autofill_preview(_tab(), ["2026-12-02"], mark_all_present_if_unmarked=True, today=TODAY)
    assert [p["row_idx"] for p in props] == [5]


def test_autofill_skips_future_lessons() -> None:
    assert build_autofill_preview(_tab(), ["2026-12-07"], mark_all_present_if_unmarked=True, today=date(2026, 12, 5)) == []


# --- misc ------------------------------------------------------------------------------------

def test_extract_spreadsheet_id() -> None:
    sid = "1AbCdEfGhIjKlMnOpQrStUvWxYz_0123456789-xy"
    assert extract_spreadsheet_id(f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid=0") == sid
    assert extract_spreadsheet_id(sid) == sid
    with pytest.raises(GradebookError):
        extract_spreadsheet_id("https://example.com/not-a-sheet")


@pytest.mark.parametrize(
    "raw, topic",
    [
        ("30.11.26 Бонус стрибка та невразливості", "Бонус стрибка та невразливості"),
        ("30.11.26. Робота зі скриптами", "Робота зі скриптами"),
        ("У10. 25.11.26 Двері та ключі", "У10. Двері та ключі"),
        ("02.12.2026 — Анімації", "Анімації"),
        ("Game Space 2.0 вступ", "Game Space 2.0 вступ"),
    ],
)
def test_extract_lesson_topic(raw: str, topic: str) -> None:
    assert extract_lesson_topic(raw) == topic


def test_tab_suggestion_for_a_slot() -> None:
    tabs = [
        "Навігація",
        "Unity Pro пн+ср 20:00",
        "Roblox Studio 1.0 пн+ср о 18:00",
        "Коваль Олег Game Space 1.0 пн 17:00",
    ]
    unity = [
        SimpleNamespace(day_of_week="Monday", start_time=time(20, 0)),
        SimpleNamespace(day_of_week="Wednesday", start_time=time(20, 0)),
    ]
    scored = suggest_tabs_for_course("UnityPro", unity, tabs)
    assert "Навігація" not in [t for t, _ in scored]
    assert confident_tab(scored) == "Unity Pro пн+ср 20:00"

    roblox = [SimpleNamespace(day_of_week="Monday", start_time=time(18, 0))]
    assert confident_tab(suggest_tabs_for_course("Roblox Studio", roblox, tabs)) == "Roblox Studio 1.0 пн+ср о 18:00"

    solo = [SimpleNamespace(day_of_week="Monday", start_time=time(17, 0))]
    assert confident_tab(suggest_tabs_for_course("Коваль GameSpace", solo, tabs)) == "Коваль Олег Game Space 1.0 пн 17:00"
