import unittest

from parse_tabriz_term import degree_from_text, fix_time_ranges, number, visual_to_logical
from schedule_renderer import degree_style, extract_sessions, render_schedule
from serve import safe_stem


class ParserHelpersTest(unittest.TestCase):
    def test_persian_visual_order_and_common_pdf_truncation(self):
        self.assertEqual(visual_to_logical("ﺮﺘﺸﻣ"), "مشترک")
        self.assertEqual(visual_to_logical("ﻰﺟﺭﺎﺧ ﻥﺎﺑﺯ"), "زبان خارجی")
        self.assertEqual(visual_to_logical("ﻥﻻﮐ"), "کلان")

    def test_degree_names_are_canonical(self):
        self.assertEqual(degree_from_text("برنامه مقطع کارشناسی"), "کارشناسی")
        self.assertEqual(degree_from_text("برنامه کارشناسی ارشد"), "کارشناسی ارشد")
        self.assertEqual(degree_from_text("دوره دکتری تخصصی"), "دکترا")
        self.assertEqual(
            degree_from_text("عنوان: کارشناسی؛ توضیحی درباره کارشناسی ارشد"), "کارشناسی"
        )

    def test_persian_number(self):
        self.assertEqual(number("۳"), 3)

    def test_schedule_time_range_is_chronological(self):
        self.assertEqual(
            fix_time_ranges("18:00-16:00 256برق"), "16:00-18:00 برق 256"
        )

    def test_download_name_cannot_escape_the_output(self):
        self.assertEqual(safe_stem("../../term report.pdf"), "term-report")

    def test_teacher_schedule_days_and_artifacts(self):
        records = [
            {
                "مدرس": "زرگری-سیاوش",
                "برنامه هفتگی": "(ش 8:00-10:00) هر هفته برق 257(ی 10:00-12:00) هفته های زوج برق 260",
                "نام درس": "سیستم های نهفته",
                "شماره درس": "513425",
                "گروه": "2",
                "نیمسال تحصیلی": "14042",
                "دانشکده": "مهندسی برق و کامپیوتر",
                "مقطع": "کارشناسی",
            }
        ]
        teacher, sessions = extract_sessions(records, "زرگری")
        self.assertEqual(teacher, "زرگری-سیاوش")
        self.assertEqual([item["day_name"] for item in sessions], ["شنبه", "یکشنبه"])
        png, _, _ = render_schedule(records, teacher, "png")
        pdf, _, _ = render_schedule(records, teacher, "pdf")
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_mixed_degrees_stay_in_one_colored_schedule(self):
        records = []
        for day, degree, course_number in (
            ("ش", "کارشناسی", "100"),
            ("ی", "کارشناسی ارشد", "200"),
            ("د", "دکتری", "300"),
        ):
            records.append(
                {
                    "مدرس": "استاد نمونه",
                    "برنامه هفتگی": f"({day} 8:00-10:00) هر هفته",
                    "نام درس": f"درس {course_number}",
                    "شماره درس": course_number,
                    "گروه": "1",
                    "نیمسال تحصیلی": "14042",
                    "دانشکده": "دانشکده نمونه",
                    "مقطع": degree,
                }
            )
        _, sessions = extract_sessions(records, "استاد نمونه")
        self.assertEqual({item["degree"] for item in sessions}, {"کارشناسی", "کارشناسی ارشد", "دکترا"})
        fills = {degree_style(item["degree"])["fill"] for item in sessions}
        self.assertEqual(len(fills), 3)
        png, _, count = render_schedule(records, "استاد نمونه", "png")
        self.assertEqual(count, 3)
        self.assertTrue(png.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
