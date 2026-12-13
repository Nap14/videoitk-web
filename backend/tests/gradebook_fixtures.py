"""
A gradebook tab as the Sheets API returns it (includeGridData=True), laid out like the real sheets:
row 1 title + semester banner, row 2 "Теми", row 3 "Дати", rows 4-5 header ("ПІБ учня" / "class" /
"extra" merged over both rows, "№" alone in row 5), students from row 6.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

GREEN = {"red": 0.4157, "green": 0.6588, "blue": 0.3098}  # #6aa84f
# A teacher's own shade, to check that new marks copy it
CUSTOM_GREEN = {"red": 0.71, "green": 0.84, "blue": 0.66}
WHITE = {"red": 1, "green": 1, "blue": 1}

# Columns: A №, B Загальний бал, C ПІБ, D/E 30.11, F month separator, G/H 02.12, I/J 07.12
COL_30_11, COL_02_12, COL_07_12 = 3, 6, 8


def _txt(v: str, bg: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    c: Dict[str, Any] = {"formattedValue": v, "effectiveValue": {"stringValue": v}}
    if bg:
        c["effectiveFormat"] = {"backgroundColor": bg}
    return c


def _num(n: float, bg: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    c: Dict[str, Any] = {"formattedValue": f"{n:.2f}".replace(".", ","), "effectiveValue": {"numberValue": n}}
    if bg:
        c["effectiveFormat"] = {"backgroundColor": bg}
    return c


def _bg_only(bg: Dict[str, float]) -> Dict[str, Any]:
    return {"effectiveFormat": {"backgroundColor": bg}}


def build_sheet(green: Dict[str, float] = GREEN, title: str = "Unity Pro пн+ср 20:00") -> Dict[str, Any]:
    cells: Dict[Tuple[int, int], Dict[str, Any]] = {
        # row 1: title and the semester banner
        (0, 1): _txt("Загальний бал"),
        (0, 2): _txt("Unity 2.0"),
        (0, COL_30_11): _txt("ОСІНЬ 2026"),
        # row 2: topics (merged over the lesson's 2 columns)
        (1, 2): _txt("Теми"),
        (1, COL_30_11): _txt("Бонус стрибка та невразливості"),
        (1, COL_07_12): _txt("Двері та ключі"),
        # row 3: dates (merged over the lesson's 2 columns)
        (2, 2): _txt("Дати"),
        (2, COL_30_11): _txt("30.11"),
        (2, COL_02_12): _txt("02.12"),
        (2, COL_07_12): _txt("07.12"),
        # rows 4-5: headers merged over two rows (the text is in row 4), "№" alone in row 5
        (3, 2): _txt("ПІБ учня"),
        (3, 3): _txt("class"),
        (3, 4): _txt("extra"),
        (3, 6): _txt("class"),
        (3, 7): _txt("extra"),
        (3, 8): _txt("class"),
        (3, 9): _txt("extra"),
        (4, 0): _txt("№"),
        # student 1: present + graded on 30.11, present WITHOUT a grade on 02.12
        (5, 0): _num(1),
        (5, 1): _num(9),
        (5, 2): _txt("Іваненко Петро"),
        (5, COL_30_11): _num(5, green),
        (5, COL_30_11 + 1): _num(4),
        (5, COL_02_12): _bg_only(green),
        (5, COL_07_12): _bg_only(WHITE),
        # student 2: present on 30.11, absent on 02.12 but did the homework (extra without green)
        (6, 0): _num(2),
        (6, 1): _num(7),
        (6, 2): _txt("Петренко Анна"),
        (6, COL_30_11): _num(4, green),
        (6, COL_02_12 + 1): _num(3),
        # an empty reserve row, then archive notes: not students
        (7, 0): _num(3),
        (7, 1): _num(0),
        (9, 2): _txt("Учні 2025"),
        (10, 2): _txt("Старий Учень"),
    }
    n_rows = max(r for r, _ in cells) + 1
    n_cols = max(c for _, c in cells) + 1
    rows: List[Dict[str, Any]] = []
    for r in range(n_rows):
        vals = [cells.get((r, c), {}) for c in range(n_cols)]
        rows.append({"values": vals})
    merges = [
        {"sheetId": 77, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex": c, "endColumnIndex": c + 2}
        for c in (COL_30_11, COL_02_12, COL_07_12)
    ] + [
        {"sheetId": 77, "startRowIndex": 2, "endRowIndex": 3, "startColumnIndex": c, "endColumnIndex": c + 2}
        for c in (COL_30_11, COL_02_12, COL_07_12)
    ] + [
        {"sheetId": 77, "startRowIndex": 3, "endRowIndex": 5, "startColumnIndex": c, "endColumnIndex": c + 1}
        for c in (2, 3, 4, 6, 7, 8, 9)
    ] + [
        {"sheetId": 77, "startRowIndex": 0, "endRowIndex": 4, "startColumnIndex": 0, "endColumnIndex": 1},
        {"sheetId": 77, "startRowIndex": 0, "endRowIndex": 5, "startColumnIndex": 1, "endColumnIndex": 2},
    ]
    return {
        "properties": {"sheetId": 77, "title": title},
        "merges": merges,
        "data": [{"rowData": rows}],
    }
