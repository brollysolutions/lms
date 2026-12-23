"""Read and write small CSV and Excel (.xlsx) tables for uploads and report exports."""
import csv
import io
from datetime import date, datetime
from decimal import Decimal

from django.http import HttpResponse
from rest_framework.exceptions import ValidationError

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
DATE_FORMATS = ['%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%d.%m.%Y', '%Y/%m/%d', '%d-%b-%Y', '%d %b %Y']
XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def parse_date(value):
    text = str(value).strip()
    if len(text) > 10 and text[4:5] == '-':  # ISO date-time such as 2026-12-23 10:30:00
        text = text[:10]
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    raise ValidationError('Use dates like 2026-12-23 or 23-12-2026.')


def _cell(value):
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _xlsx_rows(content):
    try:
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as error:  # openpyxl raises several unrelated types for corrupt files.
        raise ValidationError('Upload a valid .xlsx Excel workbook.') from error
    try:
        sheet = workbook.worksheets[0]
        return [[_cell(value) for value in row] for row in sheet.iter_rows(values_only=True)]
    finally:
        workbook.close()


def _csv_rows(content):
    try:
        return list(csv.reader(io.StringIO(content.decode('utf-8-sig'), newline=''), strict=True))
    except (UnicodeDecodeError, csv.Error) as error:
        raise ValidationError('Upload a valid UTF-8 CSV file.') from error


def read_table(upload, required, optional=(), max_rows=500):
    """Return [(row_number, {header: value})] from an uploaded .csv or .xlsx file.

    Headers are matched case-insensitively; spaces become underscores. Blank rows are skipped.
    """
    if not upload or not 0 < upload.size <= MAX_UPLOAD_BYTES:
        raise ValidationError('Upload a CSV or Excel (.xlsx) file up to 2 MB.')
    name = (upload.name or '').lower()
    content = upload.read()
    if name.endswith('.xlsx'):
        rows = _xlsx_rows(content)
    elif name.endswith('.csv'):
        rows = _csv_rows(content)
    else:
        raise ValidationError('Upload a .csv or .xlsx file.')
    rows = [row for row in rows if any(_cell(value) for value in row)]
    if not rows:
        raise ValidationError('The file is empty.')
    headers = [_cell(value).lower().replace(' ', '_') for value in rows[0]]
    while headers and not headers[-1]:
        headers.pop()
    allowed = set(required) | set(optional)
    missing = [header for header in required if header not in headers]
    unknown = [header for header in headers if header not in allowed]
    if missing or unknown or len(set(headers)) != len(headers):
        columns = ', '.join(required)
        extra = f" Optional columns: {', '.join(optional)}." if optional else ''
        raise ValidationError(f'Use the columns {columns}.{extra}')
    records = []
    for number, row in enumerate(rows[1:], start=2):
        values = [_cell(value) for value in row]
        if any(values[len(headers):]):
            raise ValidationError(f'Row {number} has more values than the header row.')
        values += [''] * (len(headers) - len(values))
        records.append((number, dict(zip(headers, values[:len(headers)]))))
        if len(records) > max_rows:
            raise ValidationError(f'Upload up to {max_rows} rows at a time.')
    if not records:
        raise ValidationError('The file contains no data rows.')
    return records


def _safe(value):
    # Prevent spreadsheet formula execution for user-controlled text.
    if isinstance(value, str) and value.startswith(('=', '+', '-', '@', '\t', '\r')):
        return "'" + value
    return value


def _plain(value):
    if isinstance(value, Decimal):
        return float(value)
    return _safe(value)


def table_response(filename, headers, rows, file_format='csv', title=None):
    """Return a downloadable CSV or XLSX response for a report table."""
    if file_format == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = (title or 'Report')[:31]
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill('solid', fgColor='FACC15')
        for row in rows:
            sheet.append([_plain(value) for value in row])
        for index, header in enumerate(headers, start=1):
            width = max([len(str(header))] + [len(str(row[index - 1])) for row in rows[:200]]) + 2
            sheet.column_dimensions[sheet.cell(1, index).column_letter].width = min(width, 48)
        sheet.freeze_panes = 'A2'
        buffer = io.BytesIO()
        workbook.save(buffer)
        response = HttpResponse(buffer.getvalue(), content_type=XLSX_TYPE)
        response['Content-Disposition'] = f'attachment; filename="{filename}.xlsx"'
        return response
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_plain(value) for value in row])
    response = HttpResponse('﻿' + buffer.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}.csv"'
    return response
