import csv
import io
from typing import Any


def extract_tables_from_csv(data: bytes, *, max_rows: int = 500) -> list[dict[str, Any]]:
    """Extract normalized table structure from CSV bytes without inventing cells."""
    text = data.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows = []
    for idx, row in enumerate(reader):
        if idx > max_rows:
            break
        rows.append(row)
    if not rows:
        return []
    return [
        {
            "table_index": 0,
            "sheet_name": "csv",
            "headers": rows[0],
            "rows": rows[1:],
            "row_count": max(0, len(rows) - 1),
            "column_count": len(rows[0]),
        }
    ]


def extract_tables_from_xlsx(data: bytes, *, max_rows_per_sheet: int = 500) -> list[dict[str, Any]]:
    """Extract structured tables from XLSX sheets using already-installed openpyxl."""
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    tables: list[dict[str, Any]] = []
    try:
        for s_idx, sheet_name in enumerate(wb.sheetnames):
            ws = wb[sheet_name]
            rows: list[list[Any]] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                if r_idx > max_rows_per_sheet:
                    break
                rows.append(["" if v is None else v for v in row])
            if not rows:
                continue
            tables.append(
                {
                    "table_index": s_idx,
                    "sheet_name": sheet_name,
                    "headers": [str(h) for h in rows[0]],
                    "rows": rows[1:],
                    "row_count": max(0, len(rows) - 1),
                    "column_count": len(rows[0]),
                }
            )
    finally:
        wb.close()
    return tables


def extract_tables_from_docx(data: bytes) -> list[dict[str, Any]]:
    """Extract structured tables from DOCX files using already-installed python-docx."""
    from docx import Document

    doc = Document(io.BytesIO(data))
    tables: list[dict[str, Any]] = []
    for t_idx, table in enumerate(doc.tables):
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if not rows:
            continue
        tables.append(
            {
                "table_index": t_idx,
                "sheet_name": None,
                "headers": rows[0],
                "rows": rows[1:],
                "row_count": max(0, len(rows) - 1),
                "column_count": len(rows[0]),
            }
        )
    return tables
