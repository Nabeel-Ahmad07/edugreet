"""A small PDF writer for report and record exports (text tables, A4 landscape, built-in Helvetica).

Kept dependency-free on purpose. Only Latin-1 text is supported; other characters are replaced.
"""

W, H = 842, 595  # A4 landscape, points
MARGIN = 36
ROW_H = 15


def _esc(text: str) -> str:
    t = str(text).encode("latin-1", "replace").decode("latin-1")
    return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _fit(text: str, width_pt: float, size: float) -> str:
    t = str(text if text is not None else "")
    max_chars = max(3, int(width_pt / (size * 0.5)))
    return t if len(t) <= max_chars else t[: max_chars - 1] + "~"


def table_pdf(title: str, subtitle: str, columns: list[str], rows: list[list], summary: list[str] | None = None) -> bytes:
    usable = W - 2 * MARGIN
    # column widths from content length, capped
    lens = [max([len(str(c))] + [len(str(r[i])) for r in rows[:200]]) for i, c in enumerate(columns)]
    lens = [min(max(n, 4), 40) for n in lens]
    total = sum(lens) or 1
    widths = [usable * n / total for n in lens]

    pages: list[list[str]] = []
    ops: list[str] = []

    def new_page(first: bool):
        nonlocal ops
        ops = []
        pages.append(ops)
        y = H - MARGIN
        if first:
            ops.append(f"BT /F2 16 Tf {MARGIN} {y - 14} Td ({_esc(title)}) Tj ET")
            y -= 30
            ops.append(f"BT /F1 9 Tf 0.4 0.4 0.4 rg {MARGIN} {y} Td ({_esc(subtitle)}) Tj ET")
            y -= 14
            for line in summary or []:
                ops.append(f"BT /F1 9 Tf 0 0 0 rg {MARGIN} {y} Td ({_esc(line)}) Tj ET")
                y -= 12
            y -= 8
        # header row
        ops.append(f"0.92 0.92 0.92 rg {MARGIN} {y - 4} {usable} {ROW_H} re f 0 0 0 rg")
        x = MARGIN + 3
        for c, w in zip(columns, widths):
            ops.append(f"BT /F2 8 Tf {x:.1f} {y} Td ({_esc(_fit(c, w - 4, 8))}) Tj ET")
            x += w
        return y - ROW_H

    y = new_page(True)
    for r in rows:
        if y < MARGIN + ROW_H:
            y = new_page(False)
        x = MARGIN + 3
        for v, w in zip(r, widths):
            ops.append(f"BT /F1 8 Tf {x:.1f} {y} Td ({_esc(_fit(v, w - 4, 8))}) Tj ET")
            x += w
        ops.append(f"0.85 0.85 0.85 RG 0.3 w {MARGIN} {y - 4} m {MARGIN + usable} {y - 4} l S")
        y -= ROW_H
    if not rows:
        ops.append(f"BT /F1 9 Tf {MARGIN} {y} Td (No rows.) Tj ET")

    for i, p in enumerate(pages):
        p.append(f"BT /F1 8 Tf 0.5 0.5 0.5 rg {W - MARGIN - 60} {MARGIN - 18} Td (Page {i + 1} of {len(pages)}) Tj ET")

    # assemble objects
    objs: list[bytes] = []
    n_pages = len(pages)
    page_ids = [5 + 2 * i for i in range(n_pages)]
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in page_ids)}] /Count {n_pages} >>".encode())
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    for i, p in enumerate(pages):
        stream = "\n".join(p).encode("latin-1", "replace")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Resources << /Font << /F1 3 0 R "
                    f"/F2 4 0 R >> >> /Contents {page_ids[i] + 1} 0 R >>".encode())
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def table_csv(columns: list[str], rows: list[list]) -> bytes:
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel opens Urdu/UTF-8 names correctly
