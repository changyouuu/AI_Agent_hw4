"""Local formula inspection from the PDF's glyph geometry."""
from io import BytesIO
import re
from statistics import median

import pdfplumber
from pdfminer.encodingdb import name2unicode
from pdfminer.pdfexceptions import PDFException
from pdfminer.pdftypes import resolve1
from pdfminer.psparser import PSLiteral, literal_name


OPERATORS = re.compile(r"[=≠≈≃≡≤≥∑∏∫√∂∇∞±×÷→∥⋅]|\(cid:\d+\)")
EQUATION_NUMBER = re.compile(r"\(\d+(?:\.\d+)*[a-z]?\)\s*$", re.I)
RELATION = {"=", "≈", "≃", "≡", "≤", "≥"}
CID = re.compile(r"\(cid:(\d+)\)")
TEX_GLYPHS = {
    name + variant: symbol
    for name, symbol in (("summation", "∑"), ("product", "∏"), ("integral", "∫"))
    for variant in ("text", "display")
}
TEX_GLYPHS.update({"parenleftBig": "(", "parenrightBig": ")", "bardbl": "∥",
                   "lscript": "ℓ", "angbracketleft": "⟨", "angbracketright": "⟩",
                   "hatwide": "ˆ"})
FUNCTIONS = {"sin", "cos", "tan", "exp", "log", "lim", "min", "max", "det", "arg"}


def type1_glyph_maps(page):
    """Read each embedded Type 1 font's own glyph names, without guessing CID values."""
    resources = resolve1(page.page_obj.resources)
    if not isinstance(resources, dict):
        return {}
    fonts = resolve1(resources.get("Font", {}))
    if not isinstance(fonts, dict):
        return {}
    maps = {}
    for reference in fonts.values():
        font = resolve1(reference)
        if not isinstance(font, dict):
            continue
        family = font.get("BaseFont")
        subtype = font.get("Subtype")
        if not isinstance(family, PSLiteral) or not isinstance(subtype, PSLiteral):
            continue
        if literal_name(subtype) != "Type1":
            continue
        mapping = {}
        descriptor = resolve1(font.get("FontDescriptor", {}))
        file = resolve1(descriptor.get("FontFile")) if isinstance(descriptor, dict) else None
        if file is not None:
            header = file.get_data().split(b"eexec", 1)[0]
            for code, glyph in re.findall(rb"\bdup\s+(\d+)\s+/([A-Za-z0-9_.]+)\s+put\b", header):
                mapping[int(code)] = glyph.decode("ascii")
        encoding = resolve1(font.get("Encoding"))
        if isinstance(encoding, dict):
            code = 0
            for item in resolve1(encoding.get("Differences", [])):
                if isinstance(item, int):
                    code = item
                elif isinstance(item, PSLiteral):
                    mapping[code] = literal_name(item)
                    code += 1
        maps[literal_name(family)] = mapping
    return maps


def resolved_glyphs(page):
    chars = [c for c in page.chars if c["text"].strip()]
    if not any(CID.fullmatch(c["text"]) for c in chars):
        return chars
    try:
        maps = type1_glyph_maps(page)
    except (PDFException, ValueError, OSError):
        # A broken font stream must not disable the page preview.
        return chars
    resolved = []
    for char in chars:
        cid = CID.fullmatch(char["text"])
        glyph = maps.get(char["fontname"], {}).get(int(cid[1])) if cid else None
        # MathTime's small delimiter pair has control-code glyph names.
        # Match both the font and its embedded glyph name.
        if char["fontname"].split("+")[-1] == "MT2EXA" and glyph in {"NUL", "SOH"}:
            char = dict(char, text={"NUL": "(", "SOH": ")"}[glyph], displaced_delimiter=True)
            resolved.append(char)
            continue
        if glyph:
            try:
                symbol = TEX_GLYPHS.get(glyph) or name2unicode(glyph)
            except KeyError:
                symbol = None
            if symbol and len(symbol) == 1 and symbol.isprintable():
                char = dict(char, text=symbol)
        resolved.append(char)
    return resolved


def bounds(chars):
    return (min(c["x0"] for c in chars), min(c["top"] for c in chars),
            max(c["x1"] for c in chars), max(c["bottom"] for c in chars))


def expression(chars, baseline, size, *, script_offset=.12, depth=0):
    """Recover small, vertically offset glyph groups as explicit scripts."""
    output = []
    groups = {}
    last = None

    def flush():
        for script, group in groups.items():
            main_size = max(c["size"] for c in group)
            main_base = median(c["bottom"] for c in group if c["size"] >= .88 * main_size)
            if depth < 2 and main_size < .9 * size:
                value = expression(group, main_base, main_size, script_offset=script_offset, depth=depth+1)
            else:
                value = "".join(c["text"] for c in group)
            output.append(script + "{" + value + "}")
        groups.clear()

    for char in sorted(chars, key=lambda c: (c["x0"], c["top"])):
        value = char["text"]
        shift = char["bottom"] - baseline
        marker = ""
        if char["size"] <= .86 * size and abs(shift) > script_offset * size:
            marker = "^" if shift < 0 else "_"
        if marker:
            groups.setdefault(marker, []).append(char)
            last = char
            continue
        flush()
        if last and char["x0"] - last["x1"] > .27 * size:
            output.append(" ")
        output.append(value)
        last = char
    flush()
    return "".join(output).strip()


def text_rows(page):
    words = page.extract_words(return_chars=True)
    rows = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if not rows or word["top"] - rows[-1][0]["top"] > 3:
            rows.append([])
        rows[-1].append(word)
    for row in rows:
        segment = []
        for word in sorted(row, key=lambda w: w["x0"]):
            if segment and word["x0"] - segment[-1]["x1"] > 27:
                yield segment
                segment = []
            segment.append(word)
        if segment:
            yield segment


def fraction_side(chars, bar, *, above):
    """Find the baseline next to the bar and retain its smaller script glyphs."""
    if above:
        eligible = [c for c in chars if c["top"] < bar and c["bottom"] <= bar + 1]
    else:
        eligible = [c for c in chars if c["bottom"] > bar + 2
                    and (c["top"] >= bar - 3 or
                         (c["text"] == "√" and c["top"] >= bar - .8 * c["size"]))]
    if not eligible:
        return [], ""
    size = max(c["size"] for c in eligible)
    main = [c for c in eligible if c["size"] >= .88 * size]
    if not above:
        main = [c for c in main if c["top"] >= bar] or main
    anchor = (max if above else min)(c["bottom"] for c in main)
    selected = [c for c in eligible if abs(c["bottom"] - anchor) <= .28 * size
                or (c["size"] < .88 * size and abs(c["bottom"] - anchor) <= .85 * size)
                or (not above and c["top"] < bar
                    and (CID.fullmatch(c["text"]) or c["text"] in "∑∏∫√"))]
    if not selected:
        return [], ""
    return selected, expression(selected, anchor, size, script_offset=.08)


def label_at(labels, right, top, tolerance):
    adjacent = [item for item in labels if 0 <= item[0] - right <= 240
                and abs(item[1] - top) <= tolerance]
    return min(adjacent)[2] if adjacent else ""


def fraction_prefix(chars, left, bar):
    """Capture an adjacent assignment ending at the fraction, inside its line."""
    equals = [c for c in chars if c["text"] in {"=", "≈", "≃"}
              and 0 <= left - c["x1"] <= 1.75 * c["size"]
              and c["top"] <= bar <= c["bottom"] + .1 * c["size"]]
    if not equals:
        return "", None
    anchor = max(equals, key=lambda c: c["x1"])
    size, base = anchor["size"], anchor["bottom"]
    line = [c for c in chars if left - 205 <= c["x0"] and c["x1"] <= anchor["x1"] + .1
            and c["top"] >= anchor["top"] - .65 * size and c["bottom"] <= base + .35 * size
            and (abs(c["bottom"] - base) <= .16 * size or c["size"] <= .86 * size)]
    selected = []
    start = anchor["x1"]
    for char in sorted(line, key=lambda c: c["x0"], reverse=True):
        if start - char["x1"] > 1.35 * size:
            break
        selected.append(char)
        start = char["x0"]
    if len(selected) < 2:
        return "", None
    text = expression(selected, base, size, script_offset=.08)
    if not text.endswith(("=", "≈", "≃")) or any(
        word.casefold() not in FUNCTIONS and word.casefold() != "softmax"
        for word in re.findall(r"\b[A-Za-z]{3,}\b", re.sub(r"\{[^}]*\}", "", text))
    ):
        return "", None
    return text, bounds(selected)


def stacked_fractions(page, chars, labels):
    """Associate a drawn horizontal bar with nearby, horizontally aligned glyphs."""
    fractions = []
    rules = [*page.lines, *[r for r in page.rects if r["height"] <= 1.5]]
    for rule in rules:
        x0, x1, bar = rule["x0"], rule["x1"], rule["top"]
        span = x1 - x0
        if not 5 <= span <= 120 or rule["bottom"] - bar > 1.5:
            continue
        nearby = [c for c in chars if c["x0"] >= x0 - 2 and c["x1"] <= x1 + 2
                  and c["top"] >= bar - 31 and c["bottom"] <= bar + 31]
        num, numerator = fraction_side(nearby, bar, above=True)
        den, denominator = fraction_side(nearby, bar, above=False)
        if not num or not den:
            continue
        middle = (x0 + x1) / 2
        sides = (num, den)
        if any(abs((box[0] + box[2]) / 2 - middle) > max(3, .28 * span)
               for box in map(bounds, sides)):
            continue
        if max(c["bottom"] for c in num) < bar - 12 or min(c["top"] for c in den) > bar + 12:
            continue
        if any(not re.search(r"\w", part) or len(part) > 75
               or any(word.casefold() not in FUNCTIONS
                      for word in re.findall(r"\b[A-Za-z]{3,}\b",
                                            re.sub(r"\(cid:\d+\)|\{[^}]*\}", "", part)))
               for part in (numerator, denominator)):
            continue
        lx, uy, rx, by = bounds(num + den)
        prefix, prefix_box = fraction_prefix(chars, x0, bar)
        needs_review = bool(CID.search(numerator + denominator + prefix))
        box = (min(x0, lx), uy, max(x1, rx), by)
        fraction = f"({numerator})/({denominator})"
        result = dict(box=box, text=fraction, kind="分式候選",
                      number=label_at(labels, x1, bar - 5, 4), needs_review=needs_review)
        if prefix_box:
            result["equation"] = prefix + " " + fraction
            result["equation_box"] = (prefix_box[0], min(uy, prefix_box[1]), box[2], max(by, prefix_box[3]))
        fractions.append(result)
    return fractions


def bounded_operators(chars, labels):
    """Read compact bounds vertically aligned with a displayed operator."""
    for op in chars:
        if op["text"] not in {"∑", "∏", "∫"}:
            continue
        size = op["size"]
        lower, upper = [], []
        for char in chars:
            if char["size"] >= .85 * size or not (
                op["x0"] - .2 * size <= char["x0"]
                and char["x1"] <= op["x1"] + .45 * size
            ):
                continue
            if char["top"] >= op["bottom"] + .12 * size and char["top"] <= op["bottom"] + 1.5 * size:
                lower.append(char)
            elif char["bottom"] <= op["top"] + .3 * size and char["top"] >= op["top"] - 1.5 * size:
                upper.append(char)
        if not lower or not upper:
            continue

        def limit(group):
            largest = max(c["size"] for c in group)
            baseline = median(c["bottom"] for c in group if c["size"] >= .88 * largest)
            return expression(group, baseline, largest, script_offset=.08)

        down, up = limit(lower), limit(upper)
        if not down or not up or max(len(down), len(up)) > 30:
            continue
        box = bounds([op, *lower, *upper])
        yield dict(box=box, text=op["text"] + "_{" + down + "}^{" + up + "}",
                   kind="上下限候選", number=label_at(labels, box[2], op["top"], size),
                   needs_review=bool(CID.search(down + up)))


def fractional_scripts(rules, glyphs, box, base, size):
    """Collapse a compact stacked numeric exponent before linearizing the equation."""
    left, top, right, _ = box
    tokens = list(glyphs)
    uncertain = False
    for rule in rules:
        a, b, y = rule["x0"], rule["x1"], rule["top"]
        if not (left <= a < b <= right and 2.5 <= b-a <= size
                and top - size <= y <= base - .35 * size
                and rule["bottom"] - y <= .8):
            continue
        nearby = [c for c in tokens if a - 1 <= c["x0"] and c["x1"] <= b + 1
                  and c["size"] <= .67 * size and c["top"] >= y - .85 * size
                  and c["bottom"] <= y + .85 * size]
        upper = [c for c in nearby if c["bottom"] <= y + .1 * size]
        lower = [c for c in nearby if c["top"] >= y - .1 * size and c not in upper]
        if not nearby:
            continue
        parts = ["".join(c["text"] for c in sorted(row, key=lambda c: c["x0"]))
                 for row in (upper, lower)]
        if not all(re.fullmatch(r"[0-9]+", part) for part in parts) or int(parts[1]) == 0:
            uncertain = True
            continue
        signs = [c for c in tokens if c["text"] in {"−", "-"}
                 and c["size"] <= .83 * size and 0 <= a-c["x1"] <= .45 * size
                 and abs(c["top"]-y) <= .38 * size]
        if len(signs) > 1:
            uncertain = True
            continue
        consumed = upper + lower + signs
        tokens = [c for c in tokens if c not in consumed]
        tokens.append(dict(upper[0], text=("-" if signs else "") + "/".join(parts),
                           x0=min(a, *(c["x0"] for c in consumed)), x1=b,
                           top=min(c["top"] for c in upper), bottom=y + .22 * size,
                           size=.69 * size))
    return tokens, uncertain


def numbered_equations(page, chars, anchors, structured):
    """Use right-margin equation numbers to recover content within the same column."""
    middle = page.width / 2
    right_starts = {}
    for word in page.extract_words():
        if middle + 1 <= word["x0"] <= middle + 22 and len(word["text"]) >= 2:
            position = round(word["x0"])
            right_starts[position] = right_starts.get(position, 0) + 1
    dual = any(w["x0"] < middle for w in anchors) or max(right_starts.values(), default=0) >= 8
    rules = [*page.lines, *[r for r in page.rects if r["height"] <= .8]]

    for anchor in anchors:
        number = anchor["text"]
        label_x = anchor["x0"]
        if (label_x < middle and label_x < middle - 42) or (
                label_x >= middle and label_x < page.width * .76):
            continue
        x_min = middle if dual and label_x >= middle else 0
        base = anchor["bottom"]
        size = anchor["bottom"] - anchor["top"]
        column = [c for c in chars if x_min <= c["x0"] and c["x1"] <= label_x - 2
                  and c["size"] >= .83 * size]
        lane = [c for c in column if abs(c["bottom"] - base) <= .38 * size]
        relations = [c for c in lane if c["text"] in RELATION]
        shifted = False
        if not lane:
            nearby = [c for c in column if c["text"] in RELATION
                      and .5 * size <= base - c["bottom"] <= 2.4 * size]
            if nearby:
                shifted = True
                previous_base = max(c["bottom"] for c in nearby)
                lane = [c for c in column if abs(c["bottom"] - previous_base) <= .38 * size]
                relations = [c for c in lane if c["text"] in RELATION]
        if not relations or len(lane) < 3:
            continue
        lane.sort(key=lambda c: c["x0"])
        # Exclude nearby prose and isolate the segment that contains a relation.
        spans = [[]]
        max_gap = (4.5 if shifted else 3.1) * size
        for char in lane:
            if spans[-1] and char["x0"] - spans[-1][-1]["x1"] > max_gap:
                spans.append([])
            spans[-1].append(char)
        groups = [span for span in spans if any(c["text"] in RELATION for c in span)]
        if not groups:
            continue
        main = max(groups, key=len)
        if len(main) < 3:
            continue
        x0, top, x1, bottom = bounds(main)
        original = next((item for item in structured if item.get("equation")
                         and item["number"] == number and abs(item["box"][1] - top) <= 35
                         and not item["needs_review"]), None)
        if original:
            continue
        base = median(c["bottom"] for c in main)
        size = median(c["size"] for c in main)
        expanded = [c for c in chars if max(x_min, x0 - .3 * size) <= c["x0"]
                    and c["x1"] <= min(label_x - 2, x1 + .9 * size)
                    and (abs(c["bottom"] - base) <= .27 * size
                         or (c.get("displaced_delimiter") and abs(c["bottom"] - base) <= .55 * size)
                         or (c["size"] <= .86 * size and top - .75 * size <= c["top"]
                             and c["bottom"] <= bottom + .8 * size))]
        tokens, unresolved_power = fractional_scripts(rules, expanded, (x0, top, x1, bottom), base, size)
        text = expression(tokens, base, size, script_offset=.06)
        text = text.replace("ˆ", "\u0302").replace("˜", "\u0303").replace("ﬁ", "fi").replace("ﬂ", "fl")
        text = text.rstrip(",.;")
        if len(text) < 4 or len(re.findall(r"\b[A-Za-z]{4,}\b", text)) >= 6:
            continue
        stacked = [item for item in structured if item["kind"] == "分式候選"
                   and x_min <= item["box"][0] < label_x
                   and item["box"][2] <= label_x
                   and item["box"][0] <= x1 + 2 * size
                   and item["box"][2] >= x0
                   and item["box"][1] <= bottom and item["box"][3] >= top]
        if (len(stacked) == 1 and stacked[0]["number"] == number
                and not stacked[0]["needs_review"] and stacked[0]["box"][0] > x0
                and re.search(r"\b(?:softmax|sigmoid|log|exp)(?:[_^]\{[^{}]+\})*\s*$", text, re.I)):
            text = text.rstrip() + "(" + stacked[0]["text"] + ")"
        # Extend the crop for detached limits and delimiters. Don't flatten isolated
        # off-baseline symbols into a confident one-line transcript.
        outer = [c for c in chars if max(x_min, x0 - size) <= c["x0"]
                 and c["x1"] <= min(label_x - 2, x1 + 2 * size)
                 and top - 1.9 * size <= c["top"] and c["bottom"] <= bottom + 1.9 * size
                 and (c["size"] <= .86 * size or CID.fullmatch(c["text"])
                      or c["text"] in {"∑", "∏", "∫", "√"}
                      or c["fontname"].split("+")[-1].startswith("CMEX")
                      or c["text"] in {"ˆ","˜","¯","˙"})]
        neighbors = [other for other in anchors if other is not anchor
                     and abs(other["x0"] - label_x) <= 10]
        center = (anchor["top"] + anchor["bottom"]) / 2
        outer = [c for c in outer if all(
            abs((c["top"] + c["bottom"]) / 2 - center)
            <= abs((c["top"] + c["bottom"] - other["top"] - other["bottom"]) / 2)
            for other in neighbors)]
        # Font-extension pieces can be encoded as ordinary letters in the PDF.
        # Keep them inside the image region while marking the text as partial.
        extensions = [c for c in chars if x0 <= c["x0"] <= x1 + 2 * size
                      and top - 2.1 * size <= c["top"] and c["bottom"] <= bottom + 1.9 * size
                      and c["fontname"].split("+")[-1] == "MT2EXA"
                      and not c.get("displaced_delimiter")]
        if any(char in extensions for char in expanded):
            safe = [dict(c, text="□") if c in extensions else c for c in tokens]
            text = expression(safe, base, size, script_offset=.06).rstrip(" ,.;")
            text = text.replace("ˆ", "\u0302").replace("ﬁ", "fi").replace("ﬂ", "fl")
        source = bounds([*expanded, *outer, *extensions, *anchor["chars"]])
        extra = [item["box"] for item in stacked]
        box = (min([source[0], *[b[0] for b in extra]]),
               min([source[1], *[b[1] for b in extra]]),
               max([source[2], *[b[2] for b in extra]]),
               max([source[3], *[b[3] for b in extra]]))
        missing_structure = any(c not in expanded for c in outer)
        yield dict(box=box, equation_box=box, text=text, kind="編號公式", number=number,
                   needs_review=bool(shifted or CID.search(text) or stacked or extensions or missing_structure
                                     or unresolved_power))



def displaced_math_equations(page, chars, anchors, structured):
    """Conservative second pass for display equations in embedded TeX fonts.

    Font names come from the PDF's own Type 1 encoding. The fallback retains
    the original region and always asks for manual review. It never copies a
    reference equation or infers a missing glyph from language-model output.
    """
    if not anchors:
        return
    try:
        maps = type1_glyph_maps(page)
    except (PDFException, ValueError, OSError):
        return
    math_font = re.compile(r"^(?:CM(?:MI|SY|EX|BX|R)\d+)$")
    def family(c):
        return c["fontname"].split("+")[-1]

    # Explicit Unicode semantics for glyph names read from the document.
    # The uppercase/downward-shifted extension pieces in CMEX are *not*
    # interpreted as prose or scripts.
    glyph_symbols = {
        "parenleftBig": "(", "parenrightBig": ")",
        "parenleftbig": "(", "parenrightbig": ")",
        "parenleftBigg": "(", "parenrightBigg": ")",
        "circledot": "⊙", "latticetop": "⊤", "hatwide": "ˆ",
    }
    special = []
    for raw in page.chars:
        cid = CID.fullmatch(raw["text"])
        if cid and math_font.fullmatch(family(raw)):
            name = maps.get(raw["fontname"], {}).get(int(cid[1]))
            if name in glyph_symbols:
                special.append(dict(raw, text=glyph_symbols[name], glyph_name=name))
        elif raw["text"] in {"∗", "⊙"} and family(raw).startswith("CMSY"):
            special.append(dict(raw, glyph_name="displaced_operator"))

    middle = page.width / 2
    dual = any(middle - 42 <= a["x0"] < middle for a in anchors) or sum(
        middle <= w["x0"] <= middle+22 and len(w["text"]) > 1
        for w in page.extract_words()) >= 8
    for anchor in anchors:
        label_x = anchor["x0"]
        if not (middle-42 <= label_x < middle or label_x >= .76*page.width):
            continue
        base = anchor["bottom"]
        size = anchor["bottom"]-anchor["top"]
        left = middle if dual and label_x >= middle else page.bbox[0]
        if any(c["kind"] == "編號公式" and not c["needs_review"]
               and c["number"] == anchor["text"] and c["box"][0] >= left
               and c["box"][2] <= anchor["x1"]+2
               and c["box"][1] <= base <= c["box"][3]+size
               for c in structured):
            continue
        lane = [c for c in chars if left <= c["x0"] < c["x1"] <= label_x-2
                and c["size"] >= .85*size and abs(c["bottom"]-base) <= .35*size]
        lane.sort(key=lambda c:c["x0"])
        if len(lane) < 5:
            continue
        if sum(bool(math_font.fullmatch(family(c))) for c in lane) / len(lane) < .8:
            continue
        x0, top, x1, bottom = bounds(lane)
        # A displayed, centered expression must not include running prose or
        # a widely separated text fragment from the neighboring column.
        if x0-left < 10 or label_x-x1 < .6*size or any(
            lane[i+1]["x0"]-lane[i]["x1"] > 3.1*size for i in range(len(lane)-1)):
            continue
        nearby = [c for c in chars if x0-.25*size <= c["x0"] and
                  c["x1"] <= x1+.4*size and
                  (abs(c["bottom"]-base) <= .35*size or
                   (c["size"] <= .86*size and top-.5*size <= c["top"]
                    and c["bottom"] <= bottom+.65*size))]
        displaced = [c for c in special if x0-.25*size <= c["x0"] and
                     c["x1"] <= x1+.4*size and abs(c["bottom"]-base) <= 2.05*size]
        if not displaced:
            continue
        # Use nearest anchored display line; prevent overlap with another label.
        neighbors = [a for a in anchors if a is not anchor and abs(a["x0"]-label_x)<10]
        displaced = [c for c in displaced if all(
            abs(c["bottom"]-base) <= abs(c["bottom"]-a["bottom"]) for a in neighbors)]
        if not displaced:
            continue
        def same_glyph(a,b):
            return (abs(a["x0"]-b["x0"]) < .05 and abs(a["top"]-b["top"]) < .05
                    and a["fontname"] == b["fontname"])
        clean=[c for c in nearby if not any(same_glyph(c,d) for d in displaced)]
        for char in displaced:
            offset = -.28*size if char["glyph_name"]=="latticetop" else 0
            clean.append(dict(char, bottom=base+offset,
                              top=base+offset-char["size"]))
        text = expression(clean,base,size,script_offset=.06).replace("ˆ","\u0302").rstrip(" ,.;")
        if CID.search(text) or text.count("(")!=text.count(")") or not any(c in text for c in "=−+∗⊙"):
            continue
        # Only accept function expressions without equals when math is explicit.
        if not any(c in text for c in RELATION) and (
                not re.fullmatch(r"[A-Za-z]\s*\(.+\)", text) or not re.search(r"[σ∑∏√∫]",text)):
            continue
        if any(c["number"]==anchor["text"] and c["kind"]=="編號公式"
               and abs(c["box"][1]-top)<=2.5*size
               and re.sub(r"\s+", "", c["text"])==re.sub(r"\s+", "", text)
               for c in structured):
            continue
        source=bounds([*nearby,*displaced,*anchor["chars"]])
        # Keep a conservative full source bounding box; the PDF clip is padded
        # by inspect_page. Normalization of displaced glyphs changes text only.
        yield dict(box=source,equation_box=source,text=text,number=anchor["text"],
                   kind="編號公式",needs_review=True,reconstruction="displaced_glyphs")



def two_branch_equations(page, chars, anchors):
    """Read a two-row cases display when a single large brace is identifiable.

    The semicolon and closing brace in the output are serialization syntax;
    the PDF's visible if-conditions determine each row. Unknown/multi-piece
    braces and more complicated layouts remain image-only.
    """
    if not anchors:
        return
    try:
        maps=type1_glyph_maps(page)
    except (PDFException,ValueError,OSError):
        return
    braces=[]
    for c in page.chars:
        cid=CID.fullmatch(c["text"])
        glyph=maps.get(c["fontname"],{}).get(int(cid[1])) if cid else None
        if glyph in {"braceleftBig","braceleftbig","braceleftBigg","braceleftbigg"}:
            braces.append(c)
    for anchor in anchors:
        x=anchor["x0"]
        size=anchor["bottom"]-anchor["top"]
        base=anchor["bottom"]
        same_column_start=page.width/2 if x>=.76*page.width else page.bbox[0]
        for brace in braces:
            if not (same_column_start <= brace["x0"] < x-2*size and
                    .6*size <= base-brace["bottom"] <= 1.9*size):
                continue
            lhs=[c for c in chars if same_column_start<=c["x0"] and
                 c["x1"]<=brace["x0"]+.1*size and c["x0"]>=brace["x0"]-8*size and
                 (abs(c["bottom"]-base)<=.32*size or
                  (c["size"]<=.86*size and abs(c["bottom"]-base)<=.7*size))]
            lhs.sort(key=lambda c:c["x0"])
            if not lhs or lhs[-1]["text"]!="=" or brace["x0"]-lhs[-1]["x1"]>.65*size:
                continue
            prefix=expression(lhs,base,size,script_offset=.06)
            if CID.search(prefix) or len(prefix)>45:
                continue
            body=[c for c in chars if brace["x1"]-.15*size<=c["x0"] and
                  c["x1"]<=x-2 and abs(c["bottom"]-base)<=1.2*size]
            rows=[]
            for offset in (-1,1):
                main=[c for c in body if c["size"]>=.86*size and
                      .36*size<=offset*(c["bottom"]-base)<=1.1*size and c["text"]!="ˆ"]
                if not main:
                    break
                line_base=median(c["bottom"] for c in main)
                row=[c for c in body if abs(c["bottom"]-line_base)<=.26*size or
                     (c["size"]<=.86*size and abs(c["bottom"]-line_base)<=.53*size)]
                row.sort(key=lambda c:c["x0"])
                # The typeset word 'if' is the explicit separator: do not
                # invent conditions or choose among unrelated lines.
                separators=[i for i in range(len(row)-1)
                            if row[i]["text"]=="i" and row[i+1]["text"]=="f" and
                            abs(row[i]["bottom"]-line_base)<.25*size and
                            abs(row[i+1]["bottom"]-line_base)<.25*size and
                            i>0 and row[i]["x0"]-row[i-1]["x1"]>=.6*size]
                if len(separators)!=1:
                    break
                idx=separators[0]
                value=expression(row[:idx],line_base,size,script_offset=.06).rstrip(", ")
                cond=expression(row[idx+2:],line_base,size,script_offset=.06).rstrip(",.; ")
                value=value.replace("ˆ","\u0302")
                value=re.sub(r"\^\{[^{}]*\}",lambda m:m.group().replace("−","-"),value)
                if not value or not cond or not any(t in cond for t in ("=","∈","<",">","≤","≥")):
                    break
                if CID.search(value+cond) or value.count("(")!=value.count(")"):
                    break
                rows.append((value+",if "+cond,row))
            if len(rows)!=2:
                continue
            text=prefix+"{"+ ";".join(r[0] for r in rows)+"}"
            box=bounds(lhs+[brace]+[c for _,r in rows for c in r]+anchor["chars"])
            yield dict(box=box,equation_box=box,text=text,kind="編號公式",
                       number=anchor["text"],needs_review=True,reconstruction="two_branch")



def shifted_structured_equations(page, chars, anchors, structured):
    """Compose a shifted numbered display from validated fraction and sum parts.

    Require one assignment-prefix fraction and one adjacent bounded operator
    within the existing partial candidate. The right expression must consist
    of contiguous TeX glyphs and balanced delimiters in the same column.
    """
    if not anchors:
        return
    try:
        maps=type1_glyph_maps(page)
    except (PDFException,ValueError,OSError):
        return
    delimiters={"parenleftBig":"(", "parenleftbig":"(", "parenleftBigg":"(",
                "parenrightBig":")", "parenrightbig":")", "parenrightBigg":")"}
    for anchor in anchors:
        size=anchor["bottom"]-anchor["top"]
        label_x=anchor["x0"]
        label_base=anchor["bottom"]
        partials=[r for r in structured if r["kind"]=="編號公式" and r["needs_review"]
                  and r["number"]==anchor["text"] and r["box"][2]>=label_x
                  and r["box"][1]<label_base<=r["box"][3]+.1*size]
        for partial in partials:
            lx,t,rx,b=partial["box"]
            fractions=[r for r in structured if r["kind"]=="分式候選" and
                       not r["needs_review"] and r.get("equation") and
                       lx-.2*size<=r["equation_box"][0] and r["box"][2]<label_x
                       and t-.6*size<=r["box"][1] and r["box"][3]<=b]
            if len(fractions)!=1:
                continue
            frac=fractions[0]
            operators=[r for r in structured if r["kind"]=="上下限候選" and not r["needs_review"]
                       and frac["box"][2]-.2*size<=r["box"][0]<=frac["box"][2]+1.2*size
                       and t-.6*size<=r["box"][1] and r["box"][3]<=b]
            if len(operators)!=1:
                continue
            op=operators[0]
            eq=[c for c in chars if c["text"] in RELATION and
                frac["equation_box"][0]<=c["x0"]<=frac["box"][0]
                and t<=c["top"]<=b and .7*size<=label_base-c["bottom"]<=2.6*size]
            if len(eq)!=1:
                continue
            base=eq[0]["bottom"]
            body=[]
            source=[]
            for c in chars:
                if not (op["box"][2]-.1*size<=c["x0"] and c["x1"]<=rx and
                        base-1.6*size<=c["top"] and c["bottom"]<=base+.55*size):
                    continue
                fam=c["fontname"].split("+")[-1]
                if not re.fullmatch(r"CM(?:MI|SY|EX|BX|R)\d+",fam):
                    continue
                raw=c
                cid=CID.fullmatch(c["text"])
                sym=delimiters.get(maps.get(c["fontname"],{}).get(int(cid[1]))) if cid else None
                if sym:
                    c=dict(c,text=sym,top=base-c["size"],bottom=base)
                elif abs(c["bottom"]-base)>.31*size and not (
                        c["size"]<=.86*size and abs(c["bottom"]-base)<=.75*size):
                    continue
                source.append(raw)
                body.append(c)
            if not body:
                continue
            body.sort(key=lambda c:c["x0"])
            if body[0]["x0"]-op["box"][2]>.5*size or any(
                body[i+1]["x0"]-body[i]["x1"]>1.3*size for i in range(len(body)-1)):
                continue
            tail=expression(body,base,size,script_offset=.06).rstrip(" ,.;")
            if (CID.search(tail) or not tail.startswith("(") or
                not tail.endswith(")") or tail.count("(")!=tail.count(")") or
                len(tail)<12):
                continue
            text=frac["equation"]+" "+op["text"]+" "+tail
            src=bounds(source+anchor["chars"])
            boxes=[frac["equation_box"],op["box"],src,partial["box"]]
            box=(min(x[0] for x in boxes),min(x[1] for x in boxes),
                 max(x[2] for x in boxes),max(x[3] for x in boxes))
            yield dict(box=box,equation_box=box,text=text,number=anchor["text"],
                       kind="編號公式",needs_review=True,reconstruction="shifted_components")


def multifraction_radical_equations(page, chars, anchors):
    """Conservative TeX display reconstruction: co-linear fractions plus a
    displaced bounded operator and a nested radical overbar.

    All text comes from the original glyphs. Compound layout is accepted only
    when bar/overbar geometry, operator limits and column/label are consistent.
    The resulting candidate is never presented as an automatically certified
    mathematical transcription.
    """
    if not anchors:
        return
    try:
        maps = type1_glyph_maps(page)
    except (PDFException, ValueError, OSError):
        return
    math_font = re.compile(r"^CM(?:MI|SY|EX|BX|R)\d+$")
    def family(c):
        return c["fontname"].split("+")[-1]
    glyphs = []
    for c in page.chars:
        if not math_font.fullmatch(family(c)) or not c["text"].strip():
            continue
        cid = CID.fullmatch(c["text"])
        name = maps.get(c["fontname"], {}).get(int(cid[1])) if cid else None
        if name in ("radical", "radicalbig", "radicalBig", "radicalbigg", "radicalBigg"):
            c = dict(c, text="√", radical_piece=True)
        elif name in ("summationdisplay", "summationtext", "productdisplay", "producttext"):
            c = dict(c, text="∑" if name.startswith("summation") else "∏", bounded_piece=True)
        elif cid:
            v = TEX_GLYPHS.get(name)
            if not v:
                try:
                    v = name2unicode(name) if name else None
                except KeyError:
                    v = None
            if v and len(v) == 1 and v.isprintable():
                c = dict(c, text=v)
        elif c["text"] in "∑∏":
            c = dict(c, bounded_piece=True)
        glyphs.append(c)
    if not any(c.get("radical_piece") for c in glyphs) or not any(c.get("bounded_piece") for c in glyphs):
        return
    mid = page.width / 2
    dual = any(mid-42 <= a["x0"] < mid for a in anchors)
    rules = [r for r in [*page.lines, *page.rects] if r["height"] <= .8 and r["x1"]-r["x0"] > 5]
    for a in anchors:
        size = a["bottom"]-a["top"]
        label_x = a["x0"]
        if size <= 0 or not (mid-42 <= label_x < mid or label_x >= .76*page.width):
            continue
        left = mid if dual and label_x >= mid else page.bbox[0]
        pool = [c for c in glyphs if left <= c["x0"] and c["x1"] <= label_x-2
                and a["top"]-4.2*size <= c["top"] and c["bottom"] <= a["bottom"]+.75*size]
        bars = [r for r in rules if left <= r["x0"] < r["x1"] <= label_x-2
                and a["top"]-3.5*size <= r["top"] <= a["bottom"]+.2*size]
        for radical in [c for c in pool if c.get("radical_piece")]:
            # A radical extension glyph must be paired with an actual
            # horizontal overbar, which is nested just below a fraction bar.
            overbars = [r for r in bars if abs(r["x0"]-radical["x1"]) <= .22*size
                        and r["x1"]-r["x0"] >= 1.1*size
                        and 1.1*size <= radical["top"]-r["top"] <= 2.8*size]
            if len(overbars) != 1:
                continue
            rootbar = overbars[0]
            enclosing = [r for r in bars if abs(r["x0"]-radical["x0"]) <= .25*size
                         and abs(r["x1"]-rootbar["x1"]) <= .25*size
                         and .04*size <= rootbar["top"]-r["top"] <= .5*size]
            if len(enclosing) != 1:
                continue
            second = enclosing[0]
            preceding = [r for r in bars if r["x1"] < second["x0"]-size
                         and abs(r["top"]-second["top"]) <= .12*size]
            if len(preceding) != 1:
                continue
            first = preceding[0]
            op = [c for c in pool if c.get("bounded_piece")
                  and first["x1"] < c["x0"] < c["x1"] < second["x0"]
                  and 0 <= c["top"]-first["top"] <= 2.0*size]
            if len(op) != 1:
                continue
            op = op[0]
            y = first["top"]
            # Normal math glyphs around the two aligned bars; skip unrelated
            # preceding/following display lines and running prose by font/height.
            lane = [c for c in pool if y-2.0*size <= c["top"] and c["bottom"] <= y+3.4*size]
            def span(x0,x1):
                return [c for c in lane if c["x0"] >= x0-.06*size and c["x1"] <= x1+.06*size]
            n1 = [c for c in span(first["x0"],first["x1"]) if c["bottom"] <= y+.1*size]
            d1 = [c for c in span(first["x0"],first["x1"]) if c["top"] >= y+.06*size]
            n2 = [c for c in span(second["x0"],second["x1"]) if c["bottom"] <= y+.1*size]
            d2 = [c for c in span(rootbar["x0"],rootbar["x1"]) if c["top"] >= rootbar["top"]+.04*size]
            limits = [c for c in span(op["x0"],op["x1"]) if c is not op and not c.get("bounded_piece")]
            upper = [c for c in limits if c["bottom"] < y]
            lower = [c for c in limits if c["top"] > y]
            front = [c for c in lane if c["x1"] <= first["x0"]-.15*size]
            middle = span(first["x1"]+.1*size,op["x0"]-.1*size)
            tail = [c for c in lane if c["x0"] >= second["x1"]+.06*size and c["x1"] <= label_x-.1*size]
            # The label can be shifted downward or slightly left of tail:
            # include math glyphs on the anchored row immediately to the
            # left of the column edge (never the label's own text/font).
            label_col_end = (mid if label_x < mid else page.width)
            tail = [c for c in glyphs if c["x0"] >= second["x1"]+.06*size
                    and c["x1"] <= min(label_col_end, label_x+size)
                    and y-.9*size <= c["top"] and c["bottom"] <= y+1.3*size
                    and not c.get("radical_piece") and not c.get("bounded_piece")]
            groups = [front,n1,d1,middle,upper,lower,n2,d2,tail]
            if any(not g for g in groups):
                continue
            def read(group, displaced=False):
                # Use main glyphs, not small scripts, to find each local baseline.
                major = max(c["size"] for c in group)
                base_group = [c["bottom"] for c in group if c["size"] >= .90*major
                              and c["text"] not in {"←","→","¯"}]
                base = median(base_group or [c["bottom"] for c in group])
                aligned = [dict(c, bottom=base, top=base-c["size"]) if displaced and
                           c["text"] in {"←","→"} else c for c in group]
                text = expression(aligned,base,major,script_offset=.04)
                text = re.sub(r"([A-Za-z])¯", r"\1̄", text)
                # Serialize simultaneous simple scripts in sub/sup order.
                text = re.sub(r"\^\{([^{}]*)\}_\{([^{}]*)\}", r"_{\2}^{\1}", text)
                return text
            a0,b1,c1,m,u,l,b2,c2,z = [read(g,displaced=(idx==0)) for idx,g in enumerate(groups)]
            if (not any(rel in a0 for rel in ("←","→","=","≈","≡")) or
                    not re.search(r"[+−-]\s*$", m) or not re.search(r"=",l)
                    or any(CID.search(t) for t in (a0,b1,c1,m,u,l,b2,c2,z))):
                continue
            text = f"{a0} ({b1})/({c1}){m}{op['text']}_{{{l}}}^{{{u}}}({b2})/(√({c2})){z}".rstrip(" ,.;")
            if text.count("(")!=text.count(")") or text.count("{")!=text.count("}"):
                continue
            source = bounds([*front,*n1,*d1,*middle,*upper,*lower,*n2,*d2,*tail,
                             radical, op, *a["chars"]])
            yield dict(box=source,equation_box=source,text=text,number=a["text"],
                       kind="編號公式",needs_review=True,reconstruction="multifraction_radical",
                       anchor_top=a["top"])
            break


def tex_delimited_displays(page, anchors):
    """Reassemble a single TeX display with complete, displaced delimiter pairs.
    Recover stacked accents and script glyph groups from geometry; never infer
    missing delimiters. On all reconstructed results retain manual review.
    """
    if not anchors:
        return
    try:
        maps=type1_glyph_maps(page)
    except (PDFException,ValueError,OSError):
        return
    base_font=re.compile(r"^CM(?:MI|MIB|SY|EX|BX|R)\d+$")
    def family(c): return c["fontname"].split("+")[-1]
    raw=[]
    for c in page.chars:
        if not c["text"].strip(): continue
        cid=CID.fullmatch(c["text"])
        name=maps.get(c["fontname"],{}).get(int(cid[1])) if cid else None
        if cid and name and base_font.fullmatch(family(c)):
            if re.fullmatch(r"paren(?:left|right)(?:big|Big|bigg|Bigg)",name):
                c=dict(c,text="(" if "left" in name else ")",shifted_pair=name)
            elif name in ("summationdisplay","summationtext","productdisplay","producttext"):
                c=dict(c,text="∑" if name.startswith("summation") else "∏",shifted_operator=True)
            elif name=="epsilon1": c=dict(c,text="ε")
            else:
                try: resolved=TEX_GLYPHS.get(name) or name2unicode(name)
                except KeyError: resolved=None
                if resolved and len(resolved)==1 and resolved.isprintable(): c=dict(c,text=resolved)
        raw.append(c)
    mid=page.width/2
    dual=any(mid-42<=a["x0"]<mid for a in anchors)
    for anchor in anchors:
        ax=anchor["x0"]; base=anchor["bottom"]; size=anchor["bottom"]-anchor["top"]
        if not(mid-42<=ax<mid or ax>=.76*page.width): continue
        left=mid if dual and ax>=mid else page.bbox[0]
        lane=sorted([c for c in raw if left<=c["x0"]<c["x1"]<=ax-2 and c["size"]>=.87*size
                     and abs(c["bottom"]-base)<=.25*size and c["text"] not in ("ˆ","˜")],key=lambda c:c["x0"])
        if len(lane)<8 or not any(c["text"] in RELATION for c in lane): continue
        if sum(bool(base_font.fullmatch(family(c))) for c in lane)/len(lane)<.60: continue
        if any(lane[i+1]["x0"]-lane[i]["x1"]>3.5*size and not any(
            c.get("shifted_operator") and lane[i]["x1"]<=c["x0"]<lane[i+1]["x0"]
            and abs(c["bottom"]-base)<=1.5*size for c in raw
        ) for i in range(len(lane)-1)): continue
        x0,top,x1,bottom=bounds(lane)
        pairs=[c for c in raw if c.get("shifted_pair") and x0<=c["x0"]<c["x1"]<=x1+.5*size and
               .30*size<=base-c["bottom"]<=1.45*size]
        if len(pairs)<2 or len(pairs)%2: continue
        stack=[]; valid=True
        for c in sorted(pairs,key=lambda c:c["x0"]):
            if c["text"]=="(": stack.append(c["shifted_pair"].replace("left","right"))
            elif not stack or stack.pop()!=c["shifted_pair"]: valid=False; break
        if not valid or stack: continue
        pool=[c for c in raw if x0-.2*size<=c["x0"] and c["x1"]<=x1+.5*size
              and (base-2.2*size<=c["top"] or c in pairs) and c["bottom"]<=base+1.25*size
              and (c["size"]<=.86*size or c in lane or c in pairs or c.get("shifted_operator")
                   or c["text"] in ("ˆ","˜"))]
        # Lower/upper script signs may be vertically displaced within the
        # smaller font run: use contiguous same-size neighbors on both sides.
        used=[]; tokens=[]
        main=[c for c in pool if c in lane or c in pairs or c.get("shifted_operator")]
        main.sort(key=lambda c:c["x0"])
        for i,c in enumerate(main):
            # Superscripts and subscripts are assigned to the prior main glyph.
            end=main[i+1]["x0"] if i+1<len(main) else x1+.5*size
            is_operator=c.get("shifted_operator")
            scripts=[a for a in pool if a["size"]<=.86*size and a not in used
                     and a["x0"]>=c["x1"]-.12*size and a["x1"]<=end+.15*size]
            if scripts:
                groups={"^":[],"_":[]}; uncertain=False
                for a in sorted(scripts,key=lambda v:v["x0"]):
                    shift=a["bottom"]-base
                    if is_operator:
                        if shift<.15*size: uncertain=True; break
                        marker="_"
                    elif shift<=-.22*size: marker="^"
                    elif a["text"] in ("−","+","-"):
                        # The sign belongs to a script only if between two
                        # already geometrically identified script glyphs.
                        prev=[z for z in scripts if z["x1"]<=a["x0"]+.15*size and base-z["bottom"]>=.22*size and a["x0"]-z["x1"]<.3*size]
                        nxt=[z for z in scripts if z["x0"]>=a["x1"]-.15*size and base-z["bottom"]>=.22*size and z["x0"]-a["x1"]<.3*size]
                        if prev and nxt: marker="^"
                        elif shift>=.04*size: marker="_"
                        else: uncertain=True; break
                    elif shift>=.04*size: marker="_"
                    else: uncertain=True; break
                    groups[marker].append(a)
                if uncertain: valid=False; break
            else: groups={"^":[],"_":[]}
            value=c["text"]
            accents=[a for a in pool if a["text"] in ("ˆ","˜") and a not in used and
                     c["x0"]<=a["x0"] and a["x1"]<=c["x1"]+.1*size and a["bottom"]<base-.15*size]
            if accents:
                if len({a["text"] for a in accents})!=len(accents) or not value.isalpha(): valid=False;break
                value+="".join({"˜":"\u0303","ˆ":"\u0302"}[a["text"]] for a in sorted(accents,key=lambda a:-a["top"]))
            for marker in ("_","^"):
                group=groups[marker]
                if group: value+=marker+"{"+"".join(a["text"] for a in group)+"}"
            if is_operator and not groups["_"]: valid=False;break
            used.extend(scripts+accents)
            tokens.append(value)
        if not valid or any(c not in main and c not in used for c in pool): continue
        text="".join(tokens).rstrip(" ,.;")
        if CID.search(text) or text.count("(")!=text.count(")") or not any(c in text for c in RELATION):continue
        source=bounds([*pool,*anchor["chars"]])
        yield dict(box=source,equation_box=source,anchor_top=anchor["top"],text=text,number=anchor["text"],
                   kind="編號公式",needs_review=True,reconstruction="tex_delimiter_accent_scripts")


def mixed_font_displays(page, anchors):
    """Conservative single-line displays with baseline small caps and nested scripts.

    Use the embedded font mappings, the relation/assignment sign, baseline
    and horizontal intervals - never identifiers, page numbers or target formulas.
    """
    try:
        maps = type1_glyph_maps(page)
    except (PDFException, ValueError, OSError):
        maps = {}
    raw = []
    math_font = re.compile(r"^CM(?:MI|MIB|SY|EX|BX|R)\d+$")
    def family(c): return c["fontname"].split("+")[-1]
    for c in page.chars:
        if not c["text"].strip(): continue
        cid = CID.fullmatch(c["text"])
        if cid:
            name = maps.get(c["fontname"], {}).get(int(cid[1]))
            if name and re.fullmatch(r"paren(?:left|right)(?:big|Big|bigg|Bigg)", name):
                c = dict(c, text="(" if "left" in name else ")", delimiter=True)
            else:
                try: val = (TEX_GLYPHS.get(name) or name2unicode(name)) if name else None
                except KeyError: val = None
                if val and len(val) == 1 and val.isprintable(): c = dict(c, text=val)
        raw.append(c)
    mid = page.width/2
    dual = any(mid-34 <= a["x0"] < mid for a in anchors)
    relations = RELATION | {"←", "→", "≔", "≠"}
    for a in anchors:
        ax, base, size = a["x0"], a["bottom"], a["bottom"]-a["top"]
        if not (mid-34 <= ax < mid or ax >= .76*page.width) or size <= 0: continue
        left = mid if dual and ax>=mid else page.bbox[0]
        main = [c for c in raw if left <= c["x0"] < c["x1"] <= ax-1.8
                and .74*size <= c["size"] <= 1.25*size
                and abs(c["bottom"]-base) <= .13*size and not c.get("delimiter")]
        main.sort(key=lambda c: c["x0"])
        if len(main)<8 or not any(c["text"] in relations for c in main): continue
        if ax-main[-1]["x1"]<1.3*size: continue
        if sum(bool(math_font.fullmatch(family(c))) for c in main)/len(main)<.52: continue
        if len([c for c in main if c["text"] in relations])!=1: continue
        x0,_,x1,_ = bounds(main)
        delimiters = [c for c in raw if c.get("delimiter") and x0<=c["x0"]<c["x1"]<=x1+.2*size
                      and .23*size<=base-c["bottom"]<=1.3*size]
        main = sorted(main + delimiters, key=lambda c:c["x0"])
        small = [c for c in raw if x0-.15*size<=c["x0"]<c["x1"]<=x1+.18*size
                 and c not in main and c["size"]<=.76*size
                 and base-1.8*size<=c["top"] and c["bottom"]<=base+.65*size
                 and (base-c["bottom"]>.15*size or c["bottom"]-base>.045*size)]
        if not small and not delimiters: continue
        if any(main[i+1]["x0"]-main[i]["x1"]>3.0*size for i in range(len(main)-1)):continue
        def script_text(chars):
            chars = sorted(chars,key=lambda c:(c["x0"], c["top"]))
            output = []
            i = 0
            while i<len(chars):
                c = chars[i]; token = c["text"]; i+=1
                nested = []
                while i<len(chars):
                    q=chars[i]; shift=q["bottom"]-c["bottom"]
                    if (q["size"]<=.83*c["size"] and -.08*c["size"]<=q["x0"]-c["x1"]<=.4*c["size"]
                        and (shift>.04*c["size"] or shift<-.18*c["size"])):
                        nested.append(("^" if shift<0 else "_",q["text"])); i+=1
                    else: break
                for sign in ("_","^"):
                    group="".join(t for m,t in nested if m==sign)
                    if group: token+=sign+"{"+group+"}"
                output.append(token)
            return "".join(output)
        used=[]; tokens=[]
        for i,c in enumerate(main):
            end=main[i+1]["x0"] if i+1<len(main) else x1+.22*size
            scripts=[q for q in small if q not in used and q["x0"]>=c["x1"]-.10*size and q["x1"]<=end+.12*size]
            lower=[q for q in scripts if q["bottom"]-base>.045*size]
            upper=[q for q in scripts if base-q["bottom"]>.15*size]
            if len(lower)+len(upper)!=len(scripts): break
            t=c["text"]
            for marker,group in (("_",lower),("^",upper)):
                if group:t+=marker+"{"+script_text(group)+"}"
            tokens.append(t);used.extend(scripts)
        if len(tokens)!=len(main) or len(used)!=len(small): continue
        text="".join(tokens).rstrip(" ,.;")
        if CID.search(text) or not any(c in relations for c in text): continue
        # Retain authored punctuation even if unbalanced; no invented delimiter.
        source=bounds([*main,*small,*a["chars"]])
        yield dict(box=source,equation_box=source,anchor_top=a["top"],text=text,
                   kind="編號公式",number=a["text"],needs_review=True,
                   reconstruction="mixed_font_nested_scripts")


def numbered_source_regions(page, anchors, structured):
    """Keep journal equation labels navigable when the glyphs cannot be reassembled."""
    middle = page.width / 2
    lanes = (
        [anchor for anchor in anchors if middle - 34 <= anchor["x0"] < middle],
        [anchor for anchor in anchors if anchor["x0"] >= .76 * page.width],
    )
    left_margin, top_margin, _, bottom_margin = page.bbox
    dual = bool(lanes[0]) or sum(
        abs(word["x0"] - middle - 6) <= 3 and len(word["text"]) > 1
        for word in page.extract_words()
    ) >= 8
    for lane, left in zip(lanes, (left_margin, middle if dual else left_margin)):
        ordered = sorted(lane, key=lambda anchor: anchor["top"])
        for index, anchor in enumerate(ordered):
            if anchor["x0"] < .83*page.width and anchor["x0"] >= .76*page.width:
                span=[c for c in page.chars if left<=c["x0"]<c["x1"]<=anchor["x0"]-2
                      and abs(c["bottom"]-anchor["bottom"])<.35*(anchor["bottom"]-anchor["top"])]
                if not any(c["text"] in RELATION|{"←","→","∑","∫"} for c in span): continue
            center = (anchor["top"] + anchor["bottom"]) / 2
            if any(item["kind"] == "編號公式" and item["number"] == anchor["text"]
                   and item["box"][0] >= left and item["box"][2] >= anchor["x0"]
                   and item["box"][1] <= center <= item["box"][3]
                   and not item["needs_review"] for item in structured):
                continue
            size = anchor["bottom"] - anchor["top"]
            top = max(top_margin, center - 2.6 * size)
            bottom = min(bottom_margin, center + 2.6 * size)
            if index:
                top = max(top, (ordered[index - 1]["bottom"] + anchor["top"]) / 2)
            if index + 1 < len(ordered):
                bottom = min(bottom, (anchor["bottom"] + ordered[index + 1]["top"]) / 2)
            yield dict(box=(left, top, anchor["x1"], bottom),
                       text="查看公式原圖", kind="編號原圖", number=anchor["text"], needs_review=True)


def candidates(page):
    chars = resolved_glyphs(page)
    regions = []
    rows = list(text_rows(page))
    anchors = [w for w in page.extract_words(return_chars=True)
               if EQUATION_NUMBER.fullmatch(w["text"])]
    labels = [(w["x0"], w["top"], w["text"]) for w in anchors]
    for words in rows:
        raw = " ".join(w["text"] for w in words)
        if not OPERATORS.search(raw):
            continue
        main = [c for word in words for c in word["chars"] if c["text"].strip()]
        size = median(c["size"] for c in main)
        base = median(c["bottom"] for c in main if c["size"] >= .9 * size)
        x0, top, x1, bottom = bounds(main)
        selected = [c for c in chars if c["x0"] >= x0 - 1 and c["x1"] <= x1 + .75 * size
                    and c["top"] >= top - .55 * size and c["bottom"] <= bottom + .45 * size
                    and (abs(c["bottom"] - base) <= .14 * size or c["size"] <= .86 * size)]
        if selected:
            inline_number = EQUATION_NUMBER.search(raw)
            text = expression(selected, base, size)
            if not OPERATORS.search(text):
                continue
            if len(re.findall(r"\b[A-Za-z]{4,}\b", text)) >= 5 and not re.search(r"[=≠≈≃≤≥]", text):
                continue
            regions.append(dict(box=bounds(selected), text=text, needs_review=bool(CID.search(text)),
                                kind="算式候選", number=(inline_number.group() if inline_number else
                                    label_at(labels, x1, top, 3))))

    structured = stacked_fractions(page, chars, labels) + list(bounded_operators(chars, labels))
    structured.extend(numbered_equations(page, chars, anchors, structured))
    structured.extend(displaced_math_equations(page, chars, anchors, structured))
    structured.extend(two_branch_equations(page, chars, anchors))
    structured.extend(shifted_structured_equations(page, chars, anchors, structured))
    structured.extend(multifraction_radical_equations(page, chars, anchors))
    reconstructed=list(tex_delimited_displays(page, anchors))
    reconstructed.extend(mixed_font_displays(page, anchors))
    # Older flattening can omit a visible delimiter/accent without a CID.
    # The complete geometric candidate is not a certified formula either.
    for candidate in reconstructed:
        for old in structured:
            if (old["kind"]=="編號公式" and old["number"]==candidate["number"]
                    and abs(old["box"][1]-candidate["box"][1])<25
                    and old.get("equation",old["text"])!=candidate["text"]):
                old["needs_review"]=True
    structured.extend(reconstructed)
    for candidate in regions:
        if candidate["number"] or any(old["number"] and abs(old["box"][1]-candidate["box"][1])<12
                                      and old["box"][0] <= candidate["box"][2]
                                      and candidate["box"][0] <= old["box"][2]
                                      for old in reconstructed):
            candidate["needs_review"]=True
    complete_boxes = [item.get("equation_box", item["box"]) for item in structured
                      if not item["needs_review"]]

    def covered(box):
        x0, top, x1, bottom = box
        return any(left - 2 <= x0 and upper - 2 <= top
                   and right + 2 >= x1 and lower + 2 >= bottom
                   for left, upper, right, lower in complete_boxes)

    regions = (structured + list(numbered_source_regions(page, anchors, structured))
               + [item for item in regions if not covered(item["box"])])
    return sorted(regions, key=lambda item: (round(item["box"][1] / 4), item["box"][0]))


def page_count(raw):
    with pdfplumber.open(BytesIO(raw)) as pdf:
        return len(pdf.pages)


def index_formulas(raw):
    with pdfplumber.open(BytesIO(raw)) as pdf:
        return {page.page_number: candidates(page) for page in pdf.pages}


def inspect_page(raw, number, region=None, *, render=False):
    with pdfplumber.open(BytesIO(raw)) as pdf:
        page = pdf.pages[number - 1]
        if not render:
            return candidates(page)
        if region is not None:
            x0, top, x1, bottom = region
            left, upper, right, lower = page.bbox
            page = page.crop((max(left, x0 - 12), max(upper, top - 12),
                              min(right, x1 + 12), min(lower, bottom + 12)))
        preview = BytesIO()
        page.to_image(resolution=170 if region else 130).original.save(preview, format="PNG")
        return preview.getvalue()
