"""Build a Persian teacher timetable as PNG or PDF."""

from __future__ import annotations

import io
import re
import unicodedata
from pathlib import Path
from typing import Any

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont


DAYS = [
    ("ش", "شنبه"),
    ("ی", "یکشنبه"),
    ("د", "دوشنبه"),
    ("س", "سه‌شنبه"),
    ("چ", "چهارشنبه"),
    ("پ", "پنجشنبه"),
    ("ج", "جمعه"),
]
DAY_NAMES = dict(DAYS)
SESSION = re.compile(r"\(([شیدسچپج])\s*(\d{1,2}:\d{2})-(\d{1,2}:\d{2})\)")
INCOMPLETE_SESSION = re.compile(r"\([شیدسچپج]\s*\d{1,2}:\d{2}-\s*$")
NAME_SEPARATORS = re.compile(r"[\s\-ـ‌_]+")
ARABIC = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه"})
DEGREE_STYLES = {
    "کارشناسی": {"fill": "#DCEBFA", "border": "#7EA8D5", "accent": "#1F5D99"},
    "کارشناسی ارشد": {"fill": "#FBE4D3", "border": "#D88E52", "accent": "#A7541C"},
    "دکترا": {"fill": "#DCEFE2", "border": "#77AD87", "accent": "#267340"},
    "نامشخص": {"fill": "#E8ECEB", "border": "#AAB8B5", "accent": "#55766F"},
}

REGULAR_FONTS = [
    "/System/Library/Fonts/Supplemental/Tahoma.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/GeezaPro.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/tahoma.ttf",
]
BOLD_FONTS = [
    "/System/Library/Fonts/Supplemental/Tahoma Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/GeezaPro.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/tahomabd.ttf",
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for candidate in BOLD_FONTS if bold else REGULAR_FONTS:
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    raise RuntimeError("No Persian-capable font was found on this system.")


def normalized_name(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").translate(ARABIC).casefold()
    return NAME_SEPARATORS.sub("", value)


def canonical_degree(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").translate(ARABIC).replace("\u200c", " ")
    if "دکترا" in value or "دکتری" in value or "دکترای" in value:
        return "دکترا"
    if re.search(r"کارشناسی\s*ارشد", value):
        return "کارشناسی ارشد"
    if "کارشناسی" in value:
        return "کارشناسی"
    return "نامشخص"


def degree_style(value: str) -> dict[str, str]:
    return DEGREE_STYLES[canonical_degree(value)]


def resolve_teacher(records: list[dict[str, Any]], query: str) -> str:
    query_key = normalized_name(query)
    if not query_key:
        raise ValueError("نام استاد را وارد کنید.")

    names = sorted({str(row.get("مدرس", "")).strip() for row in records if row.get("مدرس")})
    exact = [name for name in names if normalized_name(name) == query_key]
    if exact:
        return exact[0]

    matches = [name for name in names if query_key in normalized_name(name)]
    if not matches:
        raise ValueError("استادی با این نام در داده‌های PDF پیدا نشد.")
    if len(matches) > 1:
        choices = "، ".join(matches[:5])
        raise ValueError(f"نام دقیق‌تر را انتخاب کنید. موارد مشابه: {choices}")
    return matches[0]


def extract_sessions(records: list[dict[str, Any]], teacher_query: str) -> tuple[str, list[dict[str, Any]]]:
    teacher = resolve_teacher(records, teacher_query)
    teacher_key = normalized_name(teacher)
    sessions: list[dict[str, Any]] = []
    seen = set()

    for row in records:
        if normalized_name(str(row.get("مدرس", ""))) != teacher_key:
            continue
        schedule = str(row.get("برنامه هفتگی", ""))
        matches = list(SESSION.finditer(schedule))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(schedule)
            details = INCOMPLETE_SESSION.sub("", schedule[match.end() : end]).strip(" -،")
            item = {
                "day": match.group(1),
                "day_name": DAY_NAMES[match.group(1)],
                "start": match.group(2),
                "end": match.group(3),
                "course": str(row.get("نام درس", "")),
                "course_number": str(row.get("شماره درس", "")),
                "group": str(row.get("گروه", "")),
                "details": details,
                "semester": str(row.get("نیمسال تحصیلی", "")),
                "faculty": str(row.get("دانشکده", "")),
                "degree": canonical_degree(str(row.get("مقطع", ""))),
            }
            key = tuple(
                item[field]
                for field in ("day", "start", "end", "course_number", "group", "details", "degree")
            )
            if key not in seen:
                seen.add(key)
                sessions.append(item)

    if not sessions:
        raise ValueError("برای این استاد برنامه هفتگی قابل استخراج وجود ندارد.")
    sessions.sort(key=lambda item: (minutes(item["start"]), minutes(item["end"]), list(DAY_NAMES).index(item["day"])))
    return teacher, sessions


def minutes(value: str) -> int:
    hour, minute = map(int, value.split(":"))
    return hour * 60 + minute


def display(value: str) -> str:
    return get_display(arabic_reshaper.reshape(str(value)))


def text_width(draw: ImageDraw.ImageDraw, value: str, text_font: ImageFont.FreeTypeFont) -> float:
    box = draw.textbbox((0, 0), display(value), font=text_font)
    return box[2] - box[0]


def wrap_rtl(
    draw: ImageDraw.ImageDraw, value: str, text_font: ImageFont.FreeTypeFont, max_width: int
) -> list[str]:
    words = str(value).split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if text_width(draw, candidate, text_font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def draw_rtl(
    draw: ImageDraw.ImageDraw,
    x_right: int,
    y: int,
    value: str,
    text_font: ImageFont.FreeTypeFont,
    fill: str,
) -> None:
    shaped = display(value)
    box = draw.textbbox((0, 0), shaped, font=text_font)
    draw.text((x_right - (box[2] - box[0]), y), shaped, font=text_font, fill=fill)


def draw_centered(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    y: int,
    value: str,
    text_font: ImageFont.FreeTypeFont,
    fill: str,
) -> None:
    shaped = display(value)
    box = draw.textbbox((0, 0), shaped, font=text_font)
    draw.text((center_x - (box[2] - box[0]) / 2, y), shaped, font=text_font, fill=fill)


def session_layout(
    draw: ImageDraw.ImageDraw,
    item: dict[str, Any],
    course_font: ImageFont.FreeTypeFont,
    detail_font: ImageFont.FreeTypeFont,
    meta_font: ImageFont.FreeTypeFont,
    width: int,
) -> tuple[list[str], list[str], str, str, int]:
    course_lines = wrap_rtl(draw, item["course"], course_font, width)
    detail_lines = wrap_rtl(draw, item["details"], detail_font, width) if item["details"] else []
    meta = f'{item["course_number"]}  ·  گروه {item["group"]}'
    height = 24 + len(course_lines) * 34 + len(detail_lines) * 27 + 50
    return course_lines, detail_lines, meta, item["degree"], max(height, 125)


def build_image(records: list[dict[str, Any]], teacher_query: str) -> tuple[Image.Image, str, int]:
    teacher, sessions = extract_sessions(records, teacher_query)
    groups: dict[tuple[str, str], dict[str, list[dict[str, Any]]]] = {}
    for item in sessions:
        groups.setdefault((item["start"], item["end"]), {}).setdefault(item["day"], []).append(item)

    width, margin, time_width = 1900, 64, 148
    day_width = (width - 2 * margin - time_width) // 7
    title_top, table_top, header_height = 56, 220, 74
    course_font, detail_font, meta_font, degree_font = font(25, True), font(19), font(17), font(16, True)
    scratch = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    row_heights: dict[tuple[str, str], int] = {}
    layouts: dict[tuple[str, str, str, int], tuple[list[str], list[str], str, str, int]] = {}
    for time_key, days in groups.items():
        greatest = 0
        for day, entries in days.items():
            total = 18
            for index, item in enumerate(entries):
                layout = session_layout(scratch, item, course_font, detail_font, meta_font, day_width - 32)
                layouts[time_key + (day, index)] = layout
                total += layout[4] + 10
            greatest = max(greatest, total)
        row_heights[time_key] = max(142, greatest)

    height = table_top + header_height + sum(row_heights.values()) + 80
    image = Image.new("RGB", (width, height), "#E8F1EF")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 196), fill="#123C36")
    draw.rectangle((0, 196, width, 201), fill="#F19A5B")

    title_font, name_font, small_font = font(29), font(46, True), font(19)
    draw_rtl(draw, width - margin, title_top, "برنامه هفتگی استاد", title_font, "#CFE5DF")
    draw_rtl(draw, width - margin, title_top + 49, teacher, name_font, "#FFFFFF")
    semester = next((item["semester"] for item in sessions if item["semester"]), "")
    faculty = next((item["faculty"] for item in sessions if item["faculty"]), "دانشگاه تبریز")
    draw_rtl(draw, width - margin, title_top + 112, f"نیمسال {semester}  ·  {faculty}", small_font, "#CFE5DF")
    draw.text((margin, title_top + 25), "TABRIZ TERM PARSER", font=font(18, True), fill="#F19A5B")
    draw.text((margin, title_top + 61), f"{len(sessions)} WEEKLY SESSIONS", font=font(15), fill="#CFE5DF")
    legend_x = margin
    for degree_name in ("کارشناسی", "کارشناسی ارشد", "دکترا"):
        style = DEGREE_STYLES[degree_name]
        label_width = int(text_width(draw, degree_name, degree_font))
        draw.rounded_rectangle(
            (legend_x, title_top + 108, legend_x + label_width + 34, title_top + 143),
            9,
            fill=style["fill"],
            outline=style["border"],
            width=2,
        )
        draw_rtl(
            draw,
            legend_x + label_width + 24,
            title_top + 116,
            degree_name,
            degree_font,
            style["accent"],
        )
        legend_x += label_width + 46

    columns = list(reversed(DAYS))
    x = margin
    draw.rounded_rectangle((x, table_top, x + time_width, table_top + header_height), 12, fill="#197A6D")
    draw_centered(draw, x + time_width // 2, table_top + 20, "ساعت", font(23, True), "#FFFFFF")
    x += time_width
    for _, day_name in columns:
        draw.rectangle((x, table_top, x + day_width, table_top + header_height), fill="#123C36")
        draw_centered(draw, x + day_width // 2, table_top + 20, day_name, font(22, True), "#FFFFFF")
        x += day_width

    y = table_top + header_height
    for row_index, (time_key, days) in enumerate(groups.items()):
        row_height = row_heights[time_key]
        row_fill = "#F9FCFB" if row_index % 2 == 0 else "#F0F7F5"
        draw.rectangle((margin, y, width - margin, y + row_height), fill=row_fill)
        draw.line((margin, y + row_height, width - margin, y + row_height), fill="#B8CEC8", width=2)
        draw_centered(draw, margin + time_width // 2, y + row_height // 2 - 20, time_key[0], font(22, True), "#123C36")
        draw_centered(draw, margin + time_width // 2, y + row_height // 2 + 14, time_key[1], font(18), "#197A6D")
        draw.line((margin + time_width, y, margin + time_width, y + row_height), fill="#B8CEC8", width=2)

        x = margin + time_width
        for day, _ in columns:
            draw.line((x + day_width, y, x + day_width, y + row_height), fill="#C9D9D5", width=1)
            cursor_y = y + 12
            for index, item in enumerate(days.get(day, [])):
                course_lines, detail_lines, meta, degree, card_height = layouts[time_key + (day, index)]
                style = DEGREE_STYLES[degree]
                draw.rounded_rectangle(
                    (x + 8, cursor_y, x + day_width - 8, cursor_y + card_height),
                    11,
                    fill=style["fill"],
                    outline=style["border"],
                    width=2,
                )
                text_y = cursor_y + 10
                for line in course_lines:
                    draw_rtl(draw, x + day_width - 18, text_y, line, course_font, "#082C28")
                    text_y += 34
                for line in detail_lines:
                    draw_rtl(draw, x + day_width - 18, text_y, line, detail_font, "#315C56")
                    text_y += 27
                draw_rtl(
                    draw,
                    x + day_width - 18,
                    cursor_y + card_height - 51,
                    degree,
                    degree_font,
                    style["accent"],
                )
                draw_rtl(
                    draw,
                    x + day_width - 18,
                    cursor_y + card_height - 28,
                    meta,
                    meta_font,
                    style["accent"],
                )
                cursor_y += card_height + 10
            x += day_width
        y += row_height

    draw.text((margin, height - 45), "Generated locally · PDF / PNG", font=font(15), fill="#55766F")
    draw_rtl(draw, width - margin, height - 48, "دانشگاه تبریز", font(17, True), "#55766F")
    return image, teacher, len(sessions)


def render_schedule(
    records: list[dict[str, Any]], teacher_query: str, output_format: str
) -> tuple[bytes, str, int]:
    image, teacher, session_count = build_image(records, teacher_query)
    buffer = io.BytesIO()
    if output_format == "png":
        image.save(buffer, "PNG", optimize=True)
    elif output_format == "pdf":
        image.save(buffer, "PDF", resolution=150.0, title=f"Teacher schedule - {teacher}")
    else:
        raise ValueError("فرمت خروجی باید png یا pdf باشد.")
    return buffer.getvalue(), teacher, session_count
