#!/usr/bin/env python3
"""Parse University of Tabriz term-program tables into JSON."""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

import pdfplumber
from bidi.algorithm import get_display


DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
ARABIC = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه"})
SPACE = re.compile(r"\s+")
TIME_RANGE = re.compile(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})")

FIELD_LABELS = {
    "ردیف": "row",
    "گروه": "group",
    "شمارهدرس": "course_number",
    "نامدرس": "course_name",
    "واحد": "units",
    "ظرفیت": "capacity",
    "مدرس": "teacher",
    "زمانامتحان": "exam",
    "جنس": "gender",
    "پیشنیاز": "prerequisite",
    "برنامههفتگی": "schedule",
}

DEGREE_PATTERNS = (
    (re.compile(r"(?:دکترا|دکتری|دکترای)"), "دکترا"),
    (re.compile(r"کارشناسی\s*ارشد"), "کارشناسی ارشد"),
    (re.compile(r"کارشناسی"), "کارشناسی"),
)


def visual_to_logical(value: str | None) -> str:
    """Convert the PDF's visually ordered Persian glyphs to normal Unicode."""
    if not value:
        return ""
    lines = []
    for line in value.splitlines():
        # Keep lam-alef presentation forms intact until after bidi reordering.
        # Normalizing first turns «ﻻ» into «لا» and reverses it to «ال».
        line = unicodedata.normalize("NFKC", get_display(line))
        line = line.translate(ARABIC).translate(DIGITS)
        line = SPACE.sub(" ", line).strip()
        if line:
            lines.append(line)
    text = " ".join(lines).replace("ـ", "")
    return "مشترک" if text == "مشتر" else text


def degree_from_text(value: str | None) -> str:
    """Return the canonical academic degree mentioned in logical-order text."""
    text = unicodedata.normalize("NFKC", value or "").translate(ARABIC)
    text = text.replace("\u200c", " ").replace("ـ", "")
    matches = []
    for priority, (pattern, degree) in enumerate(DEGREE_PATTERNS):
        match = pattern.search(text)
        if match:
            matches.append((match.start(), priority, degree))
    return min(matches)[2] if matches else ""


def infer_degree(pdf: Any, source_name: str = "") -> str:
    """Infer degree from the file title/metadata, then from its opening pages."""
    candidates = [source_name]
    metadata = pdf.metadata or {}
    candidates.extend(str(metadata.get(key, "")) for key in ("Title", "Subject", "Keywords"))
    for candidate in candidates:
        degree = degree_from_text(candidate)
        if degree:
            return degree

    for page in pdf.pages[:3]:
        degree = degree_from_text(visual_to_logical(page.extract_text() or "")[:2000])
        if degree:
            return degree
    return ""


def numeric_text(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKC", value).translate(DIGITS)
    return SPACE.sub(" ", value).strip().strip(":")


def number(value: str | None) -> int | float | None:
    match = re.search(r"-?\d+(?:[.٫]\d+)?", numeric_text(value))
    if not match:
        return None
    parsed = float(match.group().replace("٫", "."))
    return int(parsed) if parsed.is_integer() else parsed


def compact_label(value: str | None) -> str:
    return visual_to_logical(value).replace(" ", "").replace(":", "")


def column_map(rows: list[list[str | None]]) -> dict[str, int] | None:
    columns: dict[str, int] = {}
    for row in rows[:6]:
        for index, cell in enumerate(row):
            label = compact_label(cell)
            field = FIELD_LABELS.get(label)
            if field:
                columns[field] = index
    required = set(FIELD_LABELS.values())
    return columns if required <= columns.keys() else None


def header_text(page: Any, left: float, right: float) -> str:
    # The report template uses a landscape page and a stable proportional header.
    box = (page.width * left, page.height * 0.09, page.width * right, page.height * 0.14)
    return visual_to_logical(page.crop(box, strict=False).extract_text() or "")


def page_metadata(page: Any) -> tuple[str, str, str]:
    faculty = header_text(page, 0.65, 0.915)
    semester_text = header_text(page, 0.51, 0.66)
    degree = header_text(page, 0.35, 0.50)

    semester_match = re.search(r"\d+", semester_text)
    semester = semester_match.group() if semester_match else ""
    degree = re.sub(r"^مقطع\s*:?\s*", "", degree).lstrip("* ")
    return faculty, semester, degree


def fix_time_ranges(text: str) -> str:
    def chronological(match: re.Match[str]) -> str:
        first, second = match.groups()
        first_minutes = int(first.split(":")[0]) * 60 + int(first.split(":")[1])
        second_minutes = int(second.split(":")[0]) * 60 + int(second.split(":")[1])
        return f"{second}-{first}" if first_minutes > second_minutes else match.group()

    text = TIME_RANGE.sub(chronological, text)
    return re.sub(r"(\d+)برق", r"برق \1", text)


def parse_page(page: Any, academic_degree: str = "") -> list[dict[str, Any]]:
    table = page.find_table()
    if table is None:
        return []

    rows = table.extract()
    columns = column_map(rows)
    if columns is None:
        return []

    faculty, semester, header_degree = page_metadata(page)
    degree = academic_degree or degree_from_text(header_degree)
    records = []
    for row in rows:
        if len(row) <= max(columns.values()):
            continue

        row_number = number(row[columns["row"]])
        course_number = numeric_text(row[columns["course_number"]])
        if not isinstance(row_number, int) or not course_number:
            continue

        exam_cells = row[columns["exam"] : columns["schedule"]]
        exam_parts = [numeric_text(cell) for cell in exam_cells if numeric_text(cell)]
        exam_parts.sort(key=lambda item: "/" not in item)

        coordinated = any("*" in (cell or "") for cell in row)
        schedule = visual_to_logical(row[columns["schedule"]]).replace("*", "").strip()

        records.append(
            {
                "ردیف": row_number,
                "گروه": numeric_text(row[columns["group"]]),
                "شماره درس": course_number,
                "نام درس": visual_to_logical(row[columns["course_name"]]),
                "واحد": number(row[columns["units"]]),
                "ظرفیت": number(row[columns["capacity"]]),
                "مدرس": visual_to_logical(row[columns["teacher"]]),
                "زمان امتحان": " ".join(exam_parts),
                "جنس": visual_to_logical(row[columns["gender"]]),
                "پیشنیاز": visual_to_logical(row[columns["prerequisite"]]),
                "برنامه هفتگی": fix_time_ranges(schedule),
                "دانشکده": faculty,
                "نیمسال تحصیلی": semester,
                "مقطع": degree,
                "با هماهنگی دانشکده": coordinated,
                "شماره صفحه": page.page_number,
            }
        )
    return records


def parse_pdf(path: str | Path, source_name: str = "") -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with pdfplumber.open(path) as pdf:
        degree = infer_degree(pdf, source_name or Path(path).name)
        for page in pdf.pages:
            records.extend(parse_page(page, degree))
    return records


def parse_pdfs(paths: list[str | Path]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in paths:
        records.extend(parse_pdf(path))
    return records


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Parse University of Tabriz term-program PDF tables into JSON."
    )
    parser.add_argument("pdf", type=Path, nargs="+", help="one or more input PDFs")
    parser.add_argument("-o", "--output", type=Path, help="output JSON path")
    args = parser.parse_args()

    missing = [path for path in args.pdf if not path.is_file()]
    if missing:
        parser.error(f"PDF not found: {missing[0]}")

    default_output = args.pdf[0].with_suffix(".json") if len(args.pdf) == 1 else Path("tabriz-courses.json")
    output = args.output or default_output
    records = parse_pdfs(args.pdf)
    if not records:
        print("No matching Tabriz term-program table was found.", file=sys.stderr)
        return 1

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        json.dump(records, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(f"Wrote {len(records)} records to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
