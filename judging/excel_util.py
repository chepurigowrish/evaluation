"""Pure-Python OOXML Excel (.xlsx) Workbook Generator.

Generates valid multi-sheet .xlsx files using stdlib zipfile + XML with
Google-blue styled header rows, auto-sized columns, and numeric cell types.
"""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape
from typing import Any, List, Sequence, Tuple


def _col_letter(idx_1_based: int) -> str:
    res = ""
    n = idx_1_based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def _clean_xml_text(val: Any) -> str:
    s = str(val if val is not None else "")
    # Strip ASCII control characters invalid in XML 1.0
    return "".join(ch for ch in s if ch in ("\t", "\n", "\r") or ord(ch) >= 32)


def _sheet_xml(headers: Sequence[str], rows: Sequence[Sequence[Any]], col_widths: Sequence[int]) -> str:
    lines: List[str] = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        "<cols>",
    ]
    for idx, w in enumerate(col_widths, start=1):
        lines.append(f'<col min="{idx}" max="{idx}" width="{w}" customWidth="1"/>')
    lines.append("</cols><sheetData>")

    # Header row (row 1, style s="1")
    lines.append('<row r="1" ht="24" customHeight="1">')
    for c_idx, h in enumerate(headers, start=1):
        ref = f"{_col_letter(c_idx)}1"
        txt = escape(_clean_xml_text(h))
        lines.append(f'<c r="{ref}" t="inlineStr" s="1"><is><t>{txt}</t></is></c>')
    lines.append("</row>")

    # Data rows
    for r_idx, row in enumerate(rows, start=2):
        lines.append(f'<row r="{r_idx}">')
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                lines.append(f'<c r="{ref}" s="2"><v>{val}</v></c>')
            elif val is None or val == "":
                lines.append(f'<c r="{ref}" t="inlineStr" s="2"><is><t></t></is></c>')
            else:
                txt = escape(_clean_xml_text(val))
                lines.append(f'<c r="{ref}" t="inlineStr" s="2"><is><t>{txt}</t></is></c>')
        lines.append("</row>")

    lines.append("</sheetData></worksheet>")
    return "".join(lines)


def build_xlsx(sheets: Sequence[Tuple[str, Sequence[str], Sequence[Sequence[Any]]]]) -> bytes:
    """Build an .xlsx file in memory from (sheet_name, headers, rows) tuples."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # [Content_Types].xml
        sheet_overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(sheets) + 1)
        )
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f"{sheet_overrides}</Types>",
        )

        # _rels/.rels
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )

        # xl/workbook.xml & xl/_rels/workbook.xml.rels
        sheet_elems = []
        rel_elems = []
        for i, (name, _, _) in enumerate(sheets, start=1):
            safe_name = escape(_clean_xml_text(name)[:31] or f"Sheet{i}")
            sheet_elems.append(f'<sheet name="{safe_name}" sheetId="{i}" r:id="rId{i}"/>')
            rel_elems.append(
                f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
            )
        rel_elems.append(
            f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        )

        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{"".join(sheet_elems)}</sheets></workbook>',
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(rel_elems)}</Relationships>',
        )

        # xl/styles.xml (s=0 default, s=1 Google Blue bold white header, s=2 clean bordered data)
        zf.writestr(
            "xl/styles.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2">'
            '<font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
            '</fonts>'
            '<fills count="3">'
            '<fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FF1A73E8"/><bgColor indexed="64"/></patternFill></fill>'
            '</fills>'
            '<borders count="2">'
            '<border><left/><right/><top/><bottom/><diagonal/></border>'
            '<border>'
            '<left style="thin"><color rgb="FFD1D5DB"/></left>'
            '<right style="thin"><color rgb="FFD1D5DB"/></right>'
            '<top style="thin"><color rgb="FFD1D5DB"/></top>'
            '<bottom style="thin"><color rgb="FFD1D5DB"/></bottom>'
            '<diagonal/>'
            '</border>'
            '</borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="3">'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"/></xf>'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="center"/></xf>'
            '</cellXfs>'
            '</styleSheet>',
        )

        # Worksheets
        for i, (_, headers, rows) in enumerate(sheets, start=1):
            widths = []
            for c_idx, h in enumerate(headers):
                max_len = len(str(h))
                for r in rows:
                    if c_idx < len(r) and r[c_idx] is not None:
                        max_len = max(max_len, len(str(r[c_idx])))
                widths.append(min(48, max(12, max_len + 4)))
            zf.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(headers, rows, widths))

    return buf.getvalue()
