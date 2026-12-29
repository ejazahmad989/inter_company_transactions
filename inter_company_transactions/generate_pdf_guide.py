#!/usr/bin/env python3
"""
Generate a clean, book-style PDF Handbook from USER_GUIDE.md.
Uses pure Python standard library (zero external dependencies) with:
- Styled cover banner and chapter headers
- Properly drawn Markdown tables (navy header, alternating rows, cell borders)
- Callout / Tip boxes for blockquotes (`> ...`)
- Inline markdown cleanup (bold/code/links) & safe Latin-1 typography
- Running header and footer with accurate page numbers
"""

import io
import os
import re
import sys
import textwrap
from pathlib import Path

PAGE_W = 612
PAGE_H = 792
MARGIN_L = 42
MARGIN_R = 42
CONTENT_W = PAGE_W - MARGIN_L - MARGIN_R  # 528 pt
BOTTOM_Y = 52
TOP_Y = 738


def _to_pdf_latin1(text: str) -> str:
    """Replace common Unicode punctuation with clean ASCII/Latin-1 equivalents and escape PDF parens."""
    replacements = {
        "\u2192": "->",
        "\u2194": "<->",
        "\u2190": "<-",
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u2026": "...",
        "\u00d7": "x",
        "\u2265": ">=",
        "\u2264": "<=",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    # Strip markdown links [label](url) -> label
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    # Strip inline bold/italic/code markers for clean printed look
    text = text.replace("**", "").replace("`", "")
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", text)
    # Encode strictly to latin-1 so Helvetica never emits garbled glyphs
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _strip_md_plain(text: str) -> str:
    """Strip inline markdown before wrapping so line widths stay accurate."""
    replacements = {
        "\u2192": "->",
        "\u2194": "<->",
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u2026": "...",
        "\u00d7": "x",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("**", "").replace("`", "")
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", text)
    return text.encode("latin-1", "replace").decode("latin-1")


def _esc_only(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _is_table_sep(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped.startswith("|") and re.match(r"^\|[\s:\-|]+\|?$", stripped))


def _split_table_row(line: str):
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [_strip_md_plain(c.strip()) for c in stripped.split("|")]


def create_pdf(output_path=None):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    md_path = os.path.join(script_dir, "USER_GUIDE.md")
    if not os.path.exists(md_path):
        md_path = os.path.join(script_dir, "..", "USER_GUIDE.md")

    raw_lines = Path(md_path).read_text(encoding="utf-8").splitlines()

    if not output_path:
        public_dir = os.path.join(script_dir, "public")
        os.makedirs(public_dir, exist_ok=True)
        output_path = os.path.join(public_dir, "Inter_Company_Transactions_User_Guide.pdf")

    pages = []
    cur_cmds = []
    cur_y = 668  # leave generous room for cover banner on page 1

    def push_page(reset_y=TOP_Y):
        nonlocal cur_cmds, cur_y
        if cur_cmds:
            pages.append(cur_cmds)
            cur_cmds = []
        cur_y = reset_y

    def ensure_space(needed_h):
        if cur_y - needed_h < BOTTOM_Y:
            push_page()

    in_code = False
    i = 0
    first_h1_skipped = False

    while i < len(raw_lines):
        line = raw_lines[i].rstrip()

        # Fenced code block
        if line.strip().startswith("```"):
            in_code = not in_code
            cur_y -= 4
            ensure_space(10)
            i += 1
            continue

        if in_code:
            code_txt = _strip_md_plain(line)
            for chunk in (textwrap.wrap(code_txt, width=92) or [""]):
                ensure_space(11)
                cur_cmds.append(("code", _esc_only(chunk), cur_y, 0))
                cur_y -= 11
            i += 1
            continue

        # Markdown table block
        if line.strip().startswith("|") and i + 1 < len(raw_lines) and _is_table_sep(raw_lines[i + 1]):
            header = _split_table_row(line)
            i += 2
            rows = []
            while i < len(raw_lines) and raw_lines[i].strip().startswith("|"):
                if not _is_table_sep(raw_lines[i]):
                    rows.append(_split_table_row(raw_lines[i]))
                i += 1
            num_cols = max(len(header), *(len(r) for r in rows)) if rows else len(header)
            if num_cols > 0:
                col_w = CONTENT_W / num_cols
                max_chars = max(10, int((col_w - 8) / 4.2))
                all_rows = [header] + rows
                # Compute wrapped height per row
                prepared = []
                for r_idx, row in enumerate(all_rows):
                    padded = row + [""] * (num_cols - len(row))
                    wrapped_cells = [textwrap.wrap(c, width=max_chars) or [""] for c in padded]
                    max_lines = max(len(wc) for wc in wrapped_cells)
                    row_h = max(16, max_lines * 9.5 + 7)
                    prepared.append((r_idx == 0, wrapped_cells, row_h))
                # Ensure at least header + 1 row fit together
                min_needed = prepared[0][2] + (prepared[1][2] if len(prepared) > 1 else 0) + 6
                ensure_space(min_needed)
                cur_y -= 3
                for is_hdr, wrapped_cells, row_h in prepared:
                    if cur_y - row_h < BOTTOM_Y:
                        push_page()
                        # Repeat header row on page break
                        h_cells, h_h = prepared[0][1], prepared[0][2]
                        cur_cmds.append(("table_row", (True, h_cells, h_h, col_w), cur_y, 0))
                        cur_y -= h_h
                    cur_cmds.append(("table_row", (is_hdr, wrapped_cells, row_h, col_w), cur_y, 0))
                    cur_y -= row_h
                cur_y -= 8
            continue

        # Blockquote / Callout Tip box
        if line.strip().startswith(">"):
            q_lines = []
            while i < len(raw_lines) and raw_lines[i].strip().startswith(">"):
                q_lines.append(raw_lines[i].strip().lstrip(">").strip())
                i += 1
            joined = _strip_md_plain(" ".join(q_lines))
            wrapped = textwrap.wrap(joined, width=88) or [""]
            box_h = len(wrapped) * 11.5 + 14
            ensure_space(box_h + 6)
            cur_y -= 4
            cur_cmds.append(("callout", [_esc_only(w) for w in wrapped], cur_y, box_h))
            cur_y -= box_h + 8
            continue

        # Skip the very first H1 because it's drawn on the Cover Banner
        if line.startswith("# ") and not first_h1_skipped:
            first_h1_skipped = True
            i += 1
            continue

        if line.startswith("# "):
            txt = _to_pdf_latin1(line[2:].strip())
            ensure_space(28)
            cur_y -= 6
            cur_cmds.append(("h1", txt, cur_y, 0))
            cur_y -= 24

        elif line.startswith("## "):
            txt = _to_pdf_latin1(line[3:].strip())
            ensure_space(34)
            cur_y -= 8
            cur_cmds.append(("h2", txt, cur_y, 0))
            cur_y -= 20

        elif line.startswith("### "):
            txt = _to_pdf_latin1(line[4:].strip())
            ensure_space(22)
            cur_y -= 4
            cur_cmds.append(("h3", txt, cur_y, 0))
            cur_y -= 16

        elif line.startswith("#### "):
            txt = _to_pdf_latin1(line[5:].strip())
            ensure_space(18)
            cur_y -= 2
            cur_cmds.append(("h4", txt, cur_y, 0))
            cur_y -= 14

        elif line.strip() == "---":
            ensure_space(12)
            cur_y -= 4
            cur_cmds.append(("hr", "", cur_y, 0))
            cur_y -= 8

        elif re.match(r"^\s*[-*]\s+", line):
            indent = len(line) - len(line.lstrip())
            raw_txt = re.sub(r"^\s*[-*]\s+", "", line)
            plain = _strip_md_plain(raw_txt)
            width = 80 if indent < 2 else 74
            kind = "bullet" if indent < 2 else "subbullet"
            for w_idx, w in enumerate(textwrap.wrap(plain, width=width) or [""]):
                prefix = "- " if w_idx == 0 else "  "
                ensure_space(12)
                cur_cmds.append((kind, _esc_only(prefix + w), cur_y, 0))
                cur_y -= 12

        elif re.match(r"^\s*\d+\.\s+", line):
            m = re.match(r"^\s*(\d+\.)\s+(.*)$", line)
            num_lbl = m.group(1)
            plain = _strip_md_plain(m.group(2))
            for w_idx, w in enumerate(textwrap.wrap(plain, width=82) or [""]):
                prefix = f"{num_lbl} " if w_idx == 0 else "   "
                ensure_space(12)
                cur_cmds.append(("numbered", _esc_only(prefix + w), cur_y, 0))
                cur_y -= 12

        elif not line.strip():
            cur_y -= 5
            if cur_y < BOTTOM_Y:
                push_page()

        else:
            plain = _strip_md_plain(line)
            for w in textwrap.wrap(plain, width=90) or [""]:
                ensure_space(12)
                cur_cmds.append(("body", _esc_only(w), cur_y, 0))
                cur_y -= 12

        i += 1

    if cur_cmds:
        pages.append(cur_cmds)

    total_pages = len(pages)

    # PDF objects: 1=Catalog, 2=Pages, 3=Helvetica, 4=Helvetica-Bold, 5=Courier
    next_id = 6
    page_entries = []
    for idx, p_cmds in enumerate(pages):
        page_entries.append((next_id, next_id + 1, p_cmds, idx + 1))
        next_id += 2

    kids_str = " ".join(f"{p[0]} 0 R" for p in page_entries)
    pdf_objs = [
        (1, "<< /Type /Catalog /Pages 2 0 R >>"),
        (2, f"<< /Type /Pages /Kids [{kids_str}] /Count {total_pages} >>"),
        (3, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"),
        (4, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"),
        (5, "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"),
    ]

    for page_id, content_id, p_cmds, page_num in page_entries:
        pdf_objs.append((
            page_id,
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> >>",
        ))

        s = ["q"]
        if page_num == 1:
            # Cover banner
            s.append("0.09 0.21 0.48 rg")
            s.append(f"{MARGIN_L} 682 {CONTENT_W} 76 re f")
            s.append("0.15 0.62 0.85 rg")
            s.append(f"{MARGIN_L} 682 {CONTENT_W} 5 re f")
            s.append("1 1 1 rg")
            s.append("BT /F2 17 Tf 58 730 Td (Inter-Company Transactions for ERPNext) Tj ET")
            s.append("BT /F1 11 Tf 58 710 Td (Easy Step-by-Step Handbook -- Beginner to Enterprise Edition) Tj ET")
            s.append("BT /F1 8.5 Tf 58 694 Td (No Videos Needed  |  Real Examples  |  Frappe & ERPNext v15 / v16) Tj ET")
            s.append("0 0 0 rg")
        else:
            s.append("0.42 0.46 0.52 rg")
            s.append(f"BT /F1 8.5 Tf {MARGIN_L} 762 Td (Inter-Company Transactions for ERPNext -- Step-by-Step Handbook) Tj ET")
            s.append(f"0.82 0.85 0.90 RG 0.6 w {MARGIN_L} 754 m {PAGE_W - MARGIN_R} 754 l S")
            s.append("0 0 0 rg")

        # Footer
        s.append(f"0.82 0.85 0.90 RG 0.6 w {MARGIN_L} 40 m {PAGE_W - MARGIN_R} 40 l S")
        s.append("0.42 0.46 0.52 rg")
        s.append(f"BT /F1 8.5 Tf {MARGIN_L} 27 Td (Ejaz Tech  |  ejazahmad989@gmail.com) Tj ET")
        s.append(f"BT /F1 8.5 Tf {PAGE_W - MARGIN_R - 58} 27 Td (Page {page_num} of {total_pages}) Tj ET")
        s.append("0 0 0 rg")

        for kind, payload, y, extra in p_cmds:
            if kind == "h1":
                s.append(f"0.09 0.21 0.48 rg BT /F2 14 Tf {MARGIN_L} {y} Td ({payload}) Tj ET 0 0 0 rg")
            elif kind == "h2":
                s.append(f"0.93 0.96 1.00 rg {MARGIN_L} {y - 5} {CONTENT_W} 19 re f")
                s.append(f"0.09 0.21 0.48 rg {MARGIN_L} {y - 5} 3.5 19 re f")
                s.append(f"0.09 0.21 0.48 rg BT /F2 11.5 Tf {MARGIN_L + 10} {y + 1} Td ({payload}) Tj ET 0 0 0 rg")
            elif kind == "h3":
                s.append(f"0.12 0.30 0.58 rg BT /F2 10 Tf {MARGIN_L} {y} Td ({payload}) Tj ET 0 0 0 rg")
            elif kind == "h4":
                s.append(f"0.22 0.26 0.32 rg BT /F2 9.2 Tf {MARGIN_L} {y} Td ({payload}) Tj ET 0 0 0 rg")
            elif kind == "hr":
                s.append(f"0.84 0.87 0.91 RG 0.5 w {MARGIN_L} {y} m {PAGE_W - MARGIN_R} {y} l S 0 0 0 rg")
            elif kind == "bullet":
                s.append(f"0.15 0.17 0.20 rg BT /F1 8.8 Tf {MARGIN_L + 10} {y} Td ({payload}) Tj ET 0 0 0 rg")
            elif kind == "subbullet":
                s.append(f"0.20 0.22 0.26 rg BT /F1 8.5 Tf {MARGIN_L + 24} {y} Td ({payload}) Tj ET 0 0 0 rg")
            elif kind == "numbered":
                s.append(f"0.15 0.17 0.20 rg BT /F1 8.8 Tf {MARGIN_L + 8} {y} Td ({payload}) Tj ET 0 0 0 rg")
            elif kind == "code":
                s.append(f"0.95 0.96 0.98 rg {MARGIN_L} {y - 2} {CONTENT_W} 11 re f")
                s.append(f"0.14 0.22 0.36 rg BT /F3 7.4 Tf {MARGIN_L + 6} {y} Td ({payload}) Tj ET 0 0 0 rg")
            elif kind == "callout":
                box_h = extra
                top_y = y + 4
                bot_y = top_y - box_h
                s.append(f"0.93 0.97 1.00 rg {MARGIN_L} {bot_y} {CONTENT_W} {box_h} re f")
                s.append(f"0.15 0.52 0.82 rg {MARGIN_L} {bot_y} 3.5 {box_h} re f")
                ty = top_y - 12
                for w in payload:
                    s.append(f"0.12 0.22 0.36 rg BT /F1 8.4 Tf {MARGIN_L + 12} {ty} Td ({w}) Tj ET")
                    ty -= 11.5
                s.append("0 0 0 rg")
            elif kind == "table_row":
                is_hdr, wrapped_cells, row_h, col_w = payload
                top_y = y
                bot_y = top_y - row_h
                if is_hdr:
                    s.append(f"0.12 0.25 0.52 rg {MARGIN_L} {bot_y} {CONTENT_W} {row_h} re f")
                else:
                    s.append(f"0.98 0.99 1.00 rg {MARGIN_L} {bot_y} {CONTENT_W} {row_h} re f")
                s.append(f"0.78 0.82 0.88 RG 0.4 w {MARGIN_L} {bot_y} {CONTENT_W} {row_h} re S")
                for c_idx, cell_lines in enumerate(wrapped_cells):
                    cx = MARGIN_L + c_idx * col_w
                    if c_idx > 0:
                        s.append(f"0.78 0.82 0.88 RG 0.4 w {cx} {bot_y} m {cx} {top_y} l S")
                    if is_hdr:
                        s.append("1 1 1 rg")
                        font = "/F2 7.5"
                    else:
                        s.append("0.15 0.17 0.20 rg")
                        font = "/F1 7.4"
                    cy = top_y - 10.5
                    for cl in cell_lines:
                        s.append(f"BT {font} Tf {cx + 4} {cy} Td ({_esc_only(cl)}) Tj ET")
                        cy -= 9.5
                s.append("0 0 0 rg")
            else:
                s.append(f"0.15 0.17 0.20 rg BT /F1 8.8 Tf {MARGIN_L} {y} Td ({payload}) Tj ET 0 0 0 rg")

        s.append("Q")
        stream_data = "\n".join(s).encode("latin-1", "replace")
        pdf_objs.append((content_id, f"<< /Length {len(stream_data)} >>\nstream\n{stream_data.decode('latin-1')}\nendstream"))

    pdf_objs.sort(key=lambda x: x[0])

    out_file = Path(output_path).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = {}
    for obj_id, obj_body in pdf_objs:
        offsets[obj_id] = buf.tell()
        buf.write(f"{obj_id} 0 obj\n{obj_body}\nendobj\n".encode("latin-1"))

    xref_offset = buf.tell()
    total_objs = len(pdf_objs) + 1
    buf.write(f"xref\n0 {total_objs}\n".encode("latin-1"))
    buf.write(b"0000000000 65535 f \n")
    for obj_id in range(1, total_objs):
        buf.write(f"{offsets.get(obj_id, 0):010d} 00000 n \n".encode("latin-1"))

    buf.write(f"trailer\n<< /Size {total_objs} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("latin-1"))
    out_file.write_bytes(buf.getvalue())

    print(f"Successfully generated User Guide PDF at {output_path} ({os.path.getsize(output_path)} bytes, {total_pages} pages)")
    return output_path


if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    target_public = os.path.join(script_dir, "public", "Inter_Company_Transactions_User_Guide.pdf")
    out = sys.argv[1] if len(sys.argv) > 1 else target_public
    create_pdf(out)
