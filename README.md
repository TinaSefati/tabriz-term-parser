# University of Tabriz term-program parser for the Electrical and Computer Engineering Faculty

Extracts the course table from University of Tabriz term-program PDFs and writes
the requested Persian fields as a UTF-8 JSON array. It includes a CLI and a
small animated local web UI. Report pages are detected by their table headers,
so the first table page does not need to be page 21.

(To find PDFs check ece.tabrizu.ac.ir)


## Features

- Multi-file drag-and-drop PDF web UI with one automatic JSON download.
- Runs entirely on your machine; the PDF is not uploaded to an external service.
- Finds the report table wherever it starts in the PDF.
- Detects `کارشناسی`، `کارشناسی ارشد` or `دکترا` from each PDF title/opening pages
  and writes the canonical value to `مقطع` on every extracted row.
- Normalizes Persian RTL text, Persian/Arabic digits, lam-alef ligatures such as
  `لا`, and mixed timetable text.
- Writes the requested 16 fields, including the physical PDF page number and
  `با هماهنگی دانشکده` as a boolean.
- Builds one teacher timetable from the combined records of every selected PDF.
- Shows the timetable in the browser and downloads the same table as PNG or PDF.
- Colors bachelor sessions blue, master's sessions orange, and PhD sessions green.

## Screenshots

### Multi-PDF parsing and teacher schedule

![Tabriz Term Parser multi-PDF interface and teacher schedule](assets/screenshots/app-overview.png)

### Mixed-degree timetable

Bachelor courses are blue, master's courses are orange, and PhD courses are green.

![Mixed bachelor, master's, and PhD teacher timetable](assets/screenshots/mixed-degree-timetable.png)

## Install

```bash
python3 -m pip install -r requirements.txt
```

Python 3.9 or newer is recommended.

Timetable rendering uses a Persian-capable system font. The renderer checks the
standard Tahoma/Arial/Geeza paths on macOS and Windows and DejaVu Sans on Linux.

## Web UI

- **macOS:** double-click `run-ui.command` in Finder.
- **Any OS:** run `python3 serve.py`.

The browser opens at `http://127.0.0.1:8765`:

1. Select or drop one or more PDFs and click **Parse & download JSON**.
2. The app parses all files and downloads one combined `tabriz-courses.json`.
3. Enter or select a teacher from the names found across all PDFs.
4. Click **ساخت جدول برنامه**.
5. Preview the mixed-degree weekly table and download it as **PNG** or **PDF**.

Keep the terminal window open while the UI is running. Press `Ctrl-C` to stop
the local server. The PDF, parsed records, and generated schedule remain on the
same machine.

### Weekly schedule day codes

The timetable parser expands the single-letter codes used by the university:

| Code | Day |
|------|-----|
| `ش` | شنبه |
| `ی` | یکشنبه |
| `د` | دوشنبه |
| `س` | سه‌شنبه |
| `چ` | چهارشنبه |
| `پ` | پنجشنبه |
| `ج` | جمعه |

Every detected time range becomes a row in the generated timetable. Each
occupied cell includes the course name, course number, group, week pattern, and
room/location text available in `برنامه هفتگی`. Degree is also printed inside
each occupied cell, so the meaning is preserved in addition to its color:

| Degree | Table color |
|--------|-------------|
| `کارشناسی` | Blue |
| `کارشناسی ارشد` | Orange |
| `دکترا` | Green |

The HTML cannot perform Python PDF extraction when opened directly with a
`file://` URL. Use the launcher or `serve.py`; the page shows a reminder if it
is opened directly.

To use another port or prevent the browser from opening automatically:

```bash
python3 serve.py --port 9000
python3 serve.py --no-open
```

## CLI

```bash
python3 parse_tabriz_term.py input.pdf -o courses.json
python3 parse_tabriz_term.py bachelor.pdf master.pdf phd.pdf -o all-courses.json
```

With multiple inputs, all rows are appended to the same JSON array. If `-o` is
omitted, a single input uses its own filename and multiple inputs use
`tabriz-courses.json`.

`شماره صفحه` is the one-based physical PDF page number. Missing text is written
as an empty string, and missing numeric values are written as `null`. The
`مقطع` field is normalized to one of `کارشناسی`, `کارشناسی ارشد`, or `دکترا`.

## Project layout

```text
parse_tabriz_term.py  PDF table parser and CLI
schedule_renderer.py  day/time extraction and Persian PNG/PDF timetable renderer
serve.py              localhost-only web server
run-ui.command        macOS double-click launcher
ui/index.html         self-contained animated web UI
requirements.txt      Python dependencies
test_parser.py        small parser/server self-checks
```

## Test

```bash
python3 -m unittest -v
```
