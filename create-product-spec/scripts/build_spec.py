#!/usr/bin/env python3
"""
Google Docs batchUpdate request generator for product spec sheets.

Usage:
    python3 build_spec.py --end-index N --data product_data.json > requests.json

Or import as a module:
    from build_spec import SpecBuilder
    builder = SpecBuilder(end_index=100)
    builder.title("My Product", "amazon.es")
    builder.styled_table([("Field", "Value"), ...])
    print(builder.to_json())
"""

import json
import sys
import argparse


class SpecBuilder:
    """Builds Google Docs batchUpdate requests with precise index tracking."""

    # Brand colors
    HDR_BG = (0.184, 0.329, 0.588)   # Blue header #2F5496
    HDR_TXT = (1, 1, 1)               # White
    LEFT_BG = (0.918, 0.925, 0.941)   # Light gray left column
    TITLE_COLOR = (0.184, 0.329, 0.588)
    SUBTITLE_COLOR = (0.4, 0.4, 0.4)
    Q_COLOR = (0.184, 0.329, 0.588)   # Blue for questions

    HEADING_SIZES = {1: 20, 2: 16, 3: 14, 4: 12, 5: 11, 6: 11}

    def __init__(self, end_index=2):
        self.requests = []
        self.idx = 1
        self._tbl_start = 0
        self._tbl_cols = 0
        self._cell_offset = 0
        self._heading_ranges = []    # [(start, end, level)]
        self._explicit_sizes = []    # [(start, end, size_pt)]
        self._minimized_paras = []   # [idx] preserved paragraphs from insertTable

        # Delete existing content if any
        if end_index > 2:
            self.requests.append({
                "deleteContentRange": {
                    "range": {"startIndex": 1, "endIndex": end_index - 1}
                }
            })

    # ── Insertion primitives ──

    def insert_text(self, text):
        s = self.idx
        self.requests.append({
            "insertText": {"location": {"index": self.idx}, "text": text}
        })
        self.idx += len(text)
        return s, self.idx

    def insert_image(self, uri, width_pt, height_pt):
        s = self.idx
        self.requests.append({
            "insertInlineImage": {
                "uri": uri,
                "location": {"index": self.idx},
                "objectSize": {
                    "width": {"magnitude": width_pt, "unit": "PT"},
                    "height": {"magnitude": height_pt, "unit": "PT"}
                }
            }
        })
        self.idx += 1
        return s

    # ── Style primitives ──

    def _heading(self, s, e, style):
        level = int(style.replace("HEADING_", ""))
        self._heading_ranges.append((s, e, level))
        self.requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": s, "endIndex": e},
                "paragraphStyle": {"namedStyleType": style},
                "fields": "namedStyleType"
            }
        })

    def _bold(self, s, e):
        self.requests.append({
            "updateTextStyle": {
                "range": {"startIndex": s, "endIndex": e},
                "textStyle": {"bold": True}, "fields": "bold"
            }
        })

    def _style(self, s, e, **kw):
        style, fields = {}, []
        if "bold" in kw:
            style["bold"] = kw["bold"]; fields.append("bold")
        if "italic" in kw:
            style["italic"] = kw["italic"]; fields.append("italic")
        if "size" in kw:
            style["fontSize"] = {"magnitude": kw["size"], "unit": "PT"}
            fields.append("fontSize")
            self._explicit_sizes.append((s, e, kw["size"]))
        if "color" in kw:
            r, g, b = kw["color"]
            style["foregroundColor"] = {
                "color": {"rgbColor": {"red": r, "green": g, "blue": b}}
            }
            fields.append("foregroundColor")
        if fields:
            self.requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": s, "endIndex": e},
                    "textStyle": style, "fields": ",".join(fields)
                }
            })

    def _align(self, s, e, alignment="CENTER"):
        self.requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": s, "endIndex": e},
                "paragraphStyle": {"alignment": alignment},
                "fields": "alignment"
            }
        })

    def _link(self, s, e, url):
        self.requests.append({
            "updateTextStyle": {
                "range": {"startIndex": s, "endIndex": e},
                "textStyle": {"link": {"url": url}}, "fields": "link"
            }
        })

    # ── Table primitives ──

    def _insert_table(self, rows, cols):
        preserved_para_idx = self.idx
        self._minimized_paras.append(preserved_para_idx)
        self._tbl_start = self.idx + 1  # Table is created at idx+1
        self._tbl_cols = cols
        self._cell_offset = 0
        self.requests.append({
            "insertTable": {
                "rows": rows, "columns": cols,
                "location": {"index": self.idx}
            }
        })
        table_struct = 2 + rows * (1 + 2 * cols)
        self.idx += 1 + table_struct  # +1 for preserved paragraph
        return self._tbl_start

    def _fill_cell(self, row, col, text, bold=False):
        if not text:
            return None
        para = (self._tbl_start + 3
                + row * (1 + 2 * self._tbl_cols)
                + 2 * col
                + self._cell_offset)
        self.requests.append({
            "insertText": {"location": {"index": para}, "text": text}
        })
        if bold:
            self._bold(para, para + len(text))
        self._cell_offset += len(text)
        self.idx += len(text)
        return para, para + len(text)

    def _table_cell_bg(self, tbl_start, row, col, row_span, col_span, rgb):
        self.requests.append({
            "updateTableCellStyle": {
                "tableCellStyle": {
                    "backgroundColor": {
                        "color": {"rgbColor": {
                            "red": rgb[0], "green": rgb[1], "blue": rgb[2]
                        }}
                    }
                },
                "fields": "backgroundColor",
                "tableRange": {
                    "tableCellLocation": {
                        "tableStartLocation": {"index": tbl_start},
                        "rowIndex": row, "columnIndex": col
                    },
                    "rowSpan": row_span, "columnSpan": col_span
                }
            }
        })

    def _table_col_width(self, tbl_start, col_idx, width_pt):
        self.requests.append({
            "updateTableColumnProperties": {
                "tableStartLocation": {"index": tbl_start},
                "columnIndices": [col_idx],
                "tableColumnProperties": {
                    "widthType": "FIXED_WIDTH",
                    "width": {"magnitude": width_pt, "unit": "PT"}
                },
                "fields": "widthType,width"
            }
        })

    # ── High-level components ──

    def styled_table(self, data_rows, left_width=170):
        """Creates a 2-column table with blue header and gray left column."""
        n = 1 + len(data_rows)
        t = self._insert_table(n, 2)

        # Header
        h0 = self._fill_cell(0, 0, "Campo", bold=True)
        h1 = self._fill_cell(0, 1, "Valor", bold=True)
        if h0:
            self._style(h0[0], h0[1], color=self.HDR_TXT)
        if h1:
            self._style(h1[0], h1[1], color=self.HDR_TXT)

        # Data
        for i, (field, value) in enumerate(data_rows):
            self._fill_cell(i + 1, 0, field, bold=True)
            self._fill_cell(i + 1, 1, value)

        # Styling
        self._table_cell_bg(t, 0, 0, 1, 2, self.HDR_BG)
        if data_rows:
            self._table_cell_bg(t, 1, 0, len(data_rows), 1, self.LEFT_BG)
        self._table_col_width(t, 0, left_width)
        return t

    def variants_table(self, variant_names, data_rows, field_col_width=120):
        """Creates an N+1 column comparison table for product variants.

        Args:
            variant_names: List of variant labels (e.g., ["Small Azul", "XL Negro"])
            data_rows: List of (field_name, [value_per_variant]) tuples
            field_col_width: Fixed width for the Field column (default 120pt)
        """
        num_variants = len(variant_names)
        cols = 1 + num_variants
        n_rows = 1 + len(data_rows)
        t = self._insert_table(n_rows, cols)

        # Header row
        h0 = self._fill_cell(0, 0, "Campo", bold=True)
        if h0:
            self._style(h0[0], h0[1], color=self.HDR_TXT)
        for j, name in enumerate(variant_names):
            hj = self._fill_cell(0, j + 1, name, bold=True)
            if hj:
                self._style(hj[0], hj[1], color=self.HDR_TXT)

        # Data rows
        for i, (field, values) in enumerate(data_rows):
            self._fill_cell(i + 1, 0, field, bold=True)
            for j, val in enumerate(values):
                self._fill_cell(i + 1, j + 1, val or "\u2014")

        # Styling
        self._table_cell_bg(t, 0, 0, 1, cols, self.HDR_BG)
        if data_rows:
            self._table_cell_bg(t, 1, 0, len(data_rows), 1, self.LEFT_BG)
        self._table_col_width(t, 0, field_col_width)
        return t

    def title(self, product_name, marketplace=""):
        """Inserts centered title and marketplace subtitle."""
        s, e = self.insert_text(product_name + "\n")
        self._heading(s, e, "HEADING_1")
        self._align(s, e)
        self._style(s, e - 1, color=self.TITLE_COLOR, size=22)

        if marketplace:
            s, e = self.insert_text(f"Marketplace: {marketplace}\n")
            self._align(s, e)
            self._style(s, e - 1, italic=True, color=self.SUBTITLE_COLOR, size=11)

    def section(self, text, level=2):
        """Inserts a section heading."""
        s, e = self.insert_text(text + "\n")
        self._heading(s, e, f"HEADING_{level}")
        return s, e

    def subsection(self, text):
        return self.section(text, level=3)

    def subtitle_text(self, text):
        """Italic gray text (for notes, context)."""
        s, e = self.insert_text(text + "\n")
        self._style(s, e - 1, italic=True, color=self.SUBTITLE_COLOR)
        return s, e

    def images_row(self, image_urls_with_sizes):
        """Inserts a row of centered images. Each item: (url, w, h)."""
        start = self.idx
        for i, (url, w, h) in enumerate(image_urls_with_sizes):
            self.insert_image(url, w, h)
            if i < len(image_urls_with_sizes) - 1:
                self.insert_text("  ")
        _, end = self.insert_text("\n")
        self._align(start, end)

    def single_image(self, url, w, h):
        """Inserts a single centered image."""
        start = self.idx
        self.insert_image(url, w, h)
        _, end = self.insert_text("\n")
        self._align(start, end)

    def qa_item(self, question, answer):
        """Inserts a question/answer pair."""
        s, e = self.insert_text(question + "\n")
        self._bold(s, e - 1)
        self._style(s, e - 1, color=self.Q_COLOR)
        self.insert_text(f"\u2014 {answer}\n")

    def spacer(self):
        """Inserts an empty paragraph. AVOID between sections — headings already
        have spaceAbove/spaceBelow. Use only when explicit separation is needed
        that doesn't come from a heading or table."""
        self.insert_text("\n")

    # ── Global style ──

    def apply_global_style(self, font="Geist", body_size=10):
        """Applies global font and body text size without affecting headings.

        Strategy:
        1. Apply font + body_size to entire document
        2. Restore heading sizes (overridden by step 1)
        3. Restore explicit sizes (e.g., title 22pt)
        4. Minimize preserved paragraphs from insertTable (to 1pt, no spacing)
        """
        final_idx = self.idx

        # 1. Apply font + body_size globally
        self.requests.append({
            "updateTextStyle": {
                "range": {"startIndex": 1, "endIndex": final_idx},
                "textStyle": {
                    "fontSize": {"magnitude": body_size, "unit": "PT"},
                    "weightedFontFamily": {"fontFamily": font, "weight": 400}
                },
                "fields": "fontSize,weightedFontFamily"
            }
        })

        # 2. Restore heading sizes
        for s, e, level in self._heading_ranges:
            size = self.HEADING_SIZES.get(level, body_size)
            self.requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": s, "endIndex": e - 1},
                    "textStyle": {"fontSize": {"magnitude": size, "unit": "PT"}},
                    "fields": "fontSize"
                }
            })

        # 3. Restore explicit sizes (e.g., title 22pt, subtitle 11pt)
        for s, e, size in self._explicit_sizes:
            self.requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": s, "endIndex": e},
                    "textStyle": {"fontSize": {"magnitude": size, "unit": "PT"}},
                    "fields": "fontSize"
                }
            })

        # 4. Minimize preserved paragraphs from insertTable
        for idx in self._minimized_paras:
            self.requests.append({
                "updateParagraphStyle": {
                    "range": {"startIndex": idx, "endIndex": idx + 1},
                    "paragraphStyle": {
                        "spaceAbove": {"magnitude": 0, "unit": "PT"},
                        "spaceBelow": {"magnitude": 0, "unit": "PT"},
                        "lineSpacing": 100
                    },
                    "fields": "spaceAbove,spaceBelow,lineSpacing"
                }
            })
            self.requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": idx, "endIndex": idx + 1},
                    "textStyle": {"fontSize": {"magnitude": 1, "unit": "PT"}},
                    "fields": "fontSize"
                }
            })

    # ── Output ──

    def to_json(self):
        return json.dumps(
            {"requests": self.requests}, ensure_ascii=False
        )

    def to_parts(self, max_per_part=90):
        """Splits requests into batches to avoid shell arg limits."""
        parts = []
        reqs = self.requests
        for i in range(0, len(reqs), max_per_part):
            parts.append({"requests": reqs[i:i + max_per_part]})
        return parts

    def write_parts(self, prefix="part"):
        """Writes batches to files and returns filenames."""
        parts = self.to_parts()
        filenames = []
        for i, part in enumerate(parts):
            fn = f"{prefix}{i}.json"
            with open(fn, "w", encoding="utf-8") as f:
                json.dump(part, f, ensure_ascii=False)
            filenames.append(fn)
        return filenames


def _build_common_tail(builder, data):
    """Builds the common tail sections shared by single and family modes."""
    # Packaging
    builder.section("Packaging")
    builder.subtitle_text("Datos facilitados por proveedor")

    pkg_a = data.get("packaging_4a", [])
    if pkg_a:
        builder.subsection("Tabla 4a \u00b7 Empaque individual y cart\u00f3n")
        builder.styled_table(pkg_a)

    pkg_b = data.get("packaging_4b", [])
    if pkg_b:
        builder.subsection("Tabla 4b \u00b7 Log\u00edstica y materiales")
        builder.styled_table(pkg_b)

    if not pkg_a and not pkg_b:
        builder.insert_text("[Sin datos de packaging \u2014 solicitar al proveedor]\n")

    # Questions to supplier
    builder.section("Preguntas al proveedor")
    builder.subtitle_text("Dudas y problemas consultados")

    qa = data.get("questions", [])
    for item in qa:
        question = item["question"]
        answer = item.get("answer", "[Pendiente de respuesta]")
        builder.qa_item(question, answer)

        img_qa = item.get("image")
        if img_qa:
            builder.single_image(img_qa["url"], img_qa["w"], img_qa["h"])

    # Translated questions
    qa_translated = data.get("translated_questions", [])
    if qa_translated:
        builder.subsection("Preguntas t\u00e9cnicas [Trad. del EN]")
        for item in qa_translated:
            builder.qa_item(item["question"], item["answer"])


def main():
    parser = argparse.ArgumentParser(
        description="Generate batchUpdate JSON for product spec sheets"
    )
    parser.add_argument("--end-index", type=int, required=True,
                        help="Current endIndex of the destination document")
    parser.add_argument("--data", required=True,
                        help="JSON file with extracted product data")
    parser.add_argument("--output-parts", action="store_true",
                        help="Write to partN.json files instead of stdout")
    args = parser.parse_args()

    with open(args.data, "r", encoding="utf-8") as f:
        data = json.load(f)

    builder = SpecBuilder(end_index=args.end_index)
    mode = data.get("mode", "single")

    if mode == "family":
        # ── Family mode ──
        builder.title(data.get("family_title", "Producto"), data.get("marketplace", ""))

        # Product images
        imgs = data.get("product_images", [])
        if imgs:
            builder.section("Imagen del producto")
            builder.images_row([(url, w, h) for url, w, h in imgs])
        else:
            builder.section("Imagen del producto")
            builder.insert_text("[Imagen pendiente]\n")

        # Shared specifications
        builder.section("Especificaciones t\u00e9cnicas")
        shared_specs = data.get("shared_specs", [])
        if shared_specs:
            builder.styled_table(shared_specs)

        # Additional shared fields
        additional = data.get("additional_fields", [])
        if additional:
            builder.subsection("Campos adicionales (del documento fuente)")
            builder.styled_table(additional)

        # Usage image
        usage_img = data.get("usage_image")
        if usage_img:
            builder.subsection("Imagen explicativa de uso")
            builder.single_image(usage_img["url"], usage_img["w"], usage_img["h"])

        # Variants comparison table
        variants = data.get("variants", {})
        names = variants.get("names", [])
        fields = variants.get("fields", [])
        if names and fields:
            builder.section("Variantes")
            builder.variants_table(names, fields)

        # Per-variant images
        var_images = variants.get("images", {})
        if var_images:
            builder.subsection("Im\u00e1genes por variante")
            for vname, imgs in var_images.items():
                builder.insert_text(f"{vname}\n")
                builder.images_row([(url, w, h) for url, w, h in imgs])

    else:
        # ── Single mode ──
        builder.title(data.get("title", "Producto"), data.get("marketplace", ""))

        # Product images
        imgs = data.get("product_images", [])
        if imgs:
            builder.section("Imagen del producto")
            builder.images_row([(url, w, h) for url, w, h in imgs])
        else:
            builder.section("Imagen del producto")
            builder.insert_text("[Imagen pendiente]\n")

        # Technical specifications
        builder.section("Especificaciones t\u00e9cnicas")
        specs = data.get("specs", [])
        if specs:
            builder.styled_table(specs)

        # Additional fields
        additional = data.get("additional_fields", [])
        if additional:
            builder.subsection("Campos adicionales (del documento fuente)")
            builder.styled_table(additional)

        # Usage image
        usage_img = data.get("usage_image")
        if usage_img:
            builder.subsection("Imagen explicativa de uso")
            builder.single_image(usage_img["url"], usage_img["w"], usage_img["h"])

    # Common tail: packaging, Q&A
    _build_common_tail(builder, data)

    # Apply global style
    builder.apply_global_style()

    # Output
    if args.output_parts:
        filenames = builder.write_parts()
        print(json.dumps({"parts": filenames}))
    else:
        sys.stdout.buffer.write(builder.to_json().encode("utf-8"))


if __name__ == "__main__":
    main()
