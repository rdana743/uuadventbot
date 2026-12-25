"""One filter for the panel and its authenticated CSV and Excel downloads."""
import csv
import io
import re
from datetime import datetime, timezone
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")
DISPLAY_LIMIT = 1000
MIME_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
SELECT = """
    SELECT u.id, u.telegram_id, u.first_name, u.username, u.started_on, u.first_seen,
           u.last_seen, u.source, u.medium, u.campaign, u.content, u.term, u.start_param,
           p.phone, p.agreed
    FROM users u LEFT JOIN funnel_people p ON p.uid=u.id
    ORDER BY u.id DESC
"""


def select_users(db, search="", *, export=False):
    if not isinstance(search, str) or len(search) > 100:
        raise ValueError("Введите до 100 символов для поиска")
    query = search.strip().casefold()
    if not query and not export:
        total = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        rows = db.execute(SELECT + " LIMIT ?", (DISPLAY_LIMIT,)).fetchall()
        return rows, total

    rows = []
    total = 0
    for row in db.execute(SELECT):
        if query:
            # SQLite's built-in lower() doesn't handle Cyrillic.
            fields = (row["first_name"], row["username"], row["telegram_id"],
                      row["phone"] or "", row["source"], row["campaign"])
            username_match = query.startswith("@") and len(query) > 1 and query[1:] in row["username"].casefold()
            if not username_match and query not in " ".join(fields).casefold():
                continue
        total += 1
        if export or total <= DISPLAY_LIMIT:
            rows.append(row)
    return rows, total


# Explicit allowlist, also used to set readable Excel column widths.
COLUMNS = (
    ("telegram_id", "Telegram ID", 23), ("first_name", "Имя", 30),
    ("username", "Username", 24), ("phone", "Телефон", 22),
    ("agreed", "Согласие (МСК)", 24), ("first_seen", "Первый вход (МСК)", 26),
    ("last_seen", "Последний вход (МСК)", 28), ("source", "Источник", 20),
    ("campaign", "Кампания", 24), ("medium", "UTM medium", 19),
    ("content", "UTM content", 24), ("term", "UTM term", 20),
    ("start_param", "Параметр запуска", 36),
)
HEADERS = [title for _, title, _ in COLUMNS]


def values(row):
    for key, _, _ in COLUMNS:
        value = row[key] or ""
        if value and key in ("agreed", "first_seen", "last_seen"):
            try:
                stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=timezone.utc)
                value = stamp.astimezone(MOSCOW).replace(tzinfo=None, microsecond=0)
            except ValueError:
                pass  # Keep the original text for a malformed legacy timestamp.
        yield value


def csv_value(value):
    if isinstance(value, datetime):
        return value.isoformat(" ")
    # Preserve international phone numbers, but never export executable formulas.
    if value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) and not re.fullmatch(r"\+[0-9]{7,15}", value):
        return "'" + value
    return value


def csv_file(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writerow(HEADERS)
    for row in rows:
        writer.writerow(map(csv_value, values(row)))
    return out.getvalue().encode("utf-8-sig")


# Minimal single-sheet OOXML package for the stdlib-only server. No formulas,
# external relationships or shared string table for participant-supplied values.
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
TYPES = "application/vnd.openxmlformats-officedocument.spreadsheetml"
PARTS = {
    "[Content_Types].xml": f"""<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
      <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
      <Default Extension="xml" ContentType="application/xml"/>
      <Override PartName="/xl/workbook.xml" ContentType="{TYPES}.sheet.main+xml"/>
      <Override PartName="/xl/styles.xml" ContentType="{TYPES}.styles+xml"/>
      <Override PartName="/xl/worksheets/sheet1.xml" ContentType="{TYPES}.worksheet+xml"/>
    </Types>""",
    "_rels/.rels": f"""<Relationships xmlns="{PACKAGE_REL}">
      <Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/>
    </Relationships>""",
    "xl/workbook.xml": f"""<workbook xmlns="{MAIN}" xmlns:r="{REL}">
      <sheets><sheet name="Аудитория" sheetId="1" r:id="rId1"/></sheets>
    </workbook>""",
    "xl/_rels/workbook.xml.rels": f"""<Relationships xmlns="{PACKAGE_REL}">
      <Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/>
      <Relationship Id="rId2" Type="{REL}/styles" Target="styles.xml"/>
    </Relationships>""",
    "xl/styles.xml": f"""<styleSheet xmlns="{MAIN}">
      <numFmts count="1"><numFmt numFmtId="164" formatCode="dd.mm.yyyy hh:mm:ss"/></numFmts>
      <fonts count="2">
        <font><sz val="11"/><name val="Calibri"/></font>
        <font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
      </fonts>
      <fills count="3">
        <fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
        <fill><patternFill patternType="solid"><fgColor rgb="FF163C34"/></patternFill></fill>
      </fills>
      <borders count="1"><border/></borders>
      <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
      <cellXfs count="3">
        <xf xfId="0" numFmtId="0" fontId="0" fillId="0" borderId="0"/>
        <xf xfId="0" numFmtId="0" fontId="1" fillId="2" borderId="0" applyFont="1" applyFill="1"/>
        <xf xfId="0" numFmtId="164" fontId="0" fillId="0" borderId="0" applyNumberFormat="1"/>
      </cellXfs>
      <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
    </styleSheet>""",
}
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def excel_row(number, fields):
    height = ' ht="23" customHeight="1"' if number == 1 else ""
    cells = [f'<row r="{number}"{height}>']
    for index, value in enumerate(fields):
        ref = f"{chr(65 + index)}{number}"
        if isinstance(value, datetime):
            serial = (value - datetime(1899, 12, 30)).total_seconds() / 86400
            cells.append(f'<c r="{ref}" s="2"><v>{serial}</v></c>')
        elif value:
            text = escape(INVALID_XML.sub("", value))
            text = re.sub(r"_(?=x[0-9a-fA-F]{4}_)", "_x005F_", text)
            style = 1 if number == 1 else 0
            cells.append(f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>')
    return ("".join(cells) + "</row>").encode()


def xlsx_file(rows):
    if len(rows) >= 1048576:
        raise ValueError("Слишком много строк для Excel. Выберите CSV.")
    end = f"{chr(64 + len(COLUMNS))}{len(rows)+1}"
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        for path, content in PARTS.items():
            archive.writestr(path, content)
        with archive.open("xl/worksheets/sheet1.xml", "w") as sheet:
            sheet.write(f"""<worksheet xmlns="{MAIN}"><dimension ref="A1:{end}"/>
                <sheetViews><sheetView workbookViewId="0">
                <pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>
                </sheetView></sheetViews><cols>""".encode())
            for i, (_, _, width) in enumerate(COLUMNS, 1):
                sheet.write(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'.encode())
            sheet.write(b"</cols><sheetData>")
            sheet.write(excel_row(1, HEADERS))
            for number, row in enumerate(rows, 2):
                sheet.write(excel_row(number, values(row)))
            sheet.write(f'</sheetData><autoFilter ref="A1:{end}"/></worksheet>'.encode())
    return out.getvalue()
