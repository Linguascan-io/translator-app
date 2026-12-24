import csv
import json
import os
import re
import time
from collections import Counter
from io import BytesIO, StringIO

import docx
import pymupdf
import streamlit as st
from docx.oxml.ns import qn
from google import genai
from google.genai import types
from lxml import etree
from PIL import Image, ImageDraw, ImageFont, ImageOps

# ---------------------------------------------------------------------------
# 1. Page Config & Title
# ---------------------------------------------------------------------------
st.set_page_config(page_title="Universal Glossary Translator", page_icon="🌐", layout="centered")
st.title("🌐 Universal Glossary & Document Translator")
st.caption("Layout-preserving document translation with strict custom terminology enforcement.")


# Helper: Verify Gemini API key live with Google (cached for 1 hour)
@st.cache_data(ttl=3600)
def verify_gemini_key(api_key_str):
    if len(api_key_str) < 20:
        return False
    try:
        test_client = genai.Client(api_key=api_key_str)
        test_client.models.get(model="gemini-3.5-flash-lite")
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 2. Sidebar Access & API Key Gate
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("🔑 Access & Settings")

    active_api_key = None
    user_key = st.text_input("Paste your Gemini API Key:", type="password")
    if user_key.strip():
        if verify_gemini_key(user_key.strip()):
            active_api_key = user_key.strip()
            st.success("Valid Gemini API Key verified!")
        else:
            st.error("Invalid or inactive Gemini API Key.")
    else:
        st.info("Get a free key from Google AI Studio.")

    st.divider()
    domain_tone = st.selectbox(
        "Translation Style / Domain:",
        ["Standard Professional", "Formal Legal & Contract", "Technical & IT", "Business & Marketing", "Natural & Casual"],
    )

if not active_api_key:
    st.warning("👈 Please paste your Gemini API Key in the left sidebar to unlock the app.")
    st.stop()

client = genai.Client(api_key=active_api_key)

# ---------------------------------------------------------------------------
# 3. Universal Language Selector & Per-User Glossary
# ---------------------------------------------------------------------------
if "rules_db" not in st.session_state:
    st.session_state.rules_db = {}

POPULAR_LANGUAGES = [
    "English", "Azerbaijani", "Russian", "Turkish",
    "German", "French", "Spanish", "Italian", "Portuguese",
    "Arabic", "Persian", "Chinese (Simplified)", "Japanese", "Korean",
    "Ukrainian", "Kazakh", "Georgian", "Polish", "Dutch", "Hindi",
    "Other (Type custom language...)",
]

selected_option = st.selectbox("Target language:", POPULAR_LANGUAGES)
if selected_option == "Other (Type custom language...)":
    custom_lang = st.text_input("Enter target language (e.g., Swedish, Uzbek, Hebrew):")
    user_lang = custom_lang.strip().title() if custom_lang.strip() else "English"
else:
    user_lang = selected_option

lang_data = st.session_state.rules_db.setdefault(user_lang, {"glossary": {}, "autofix": {}})
glossary_rules = lang_data.setdefault("glossary", {})
autofix_rules = lang_data.setdefault("autofix", {})
total_active_rules = len(glossary_rules) + len(autofix_rules)

# ---------------------------------------------------------------------------
# 4. Two-Tab Glossary Manager + CSV Export & Import
# ---------------------------------------------------------------------------
with st.expander(f"📚 Manage Terminology for {user_lang} ({total_active_rules} active rules)"):
    tab1, tab2 = st.tabs([
        f"📖 Bilingual Glossary ({len(glossary_rules)})",
        f"🔧 {user_lang} Auto-Fix ({len(autofix_rules)})",
    ])

    with tab1:
        st.caption(f"Map an original source word/phrase directly to your approved {user_lang} translation.")
        src_term = st.text_input("Original Source Term (e.g., English/Russian):", key="src_input")
        tgt_term = st.text_input(f"Approved {user_lang} Translation:", key="tgt_input")
        if st.button("➕ Save Glossary Rule", key="save_gloss"):
            if src_term.strip() and tgt_term.strip():
                glossary_rules[src_term.strip()] = tgt_term.strip()
                st.success(f"Saved: '{src_term.strip()}' → '{tgt_term.strip()}'")
                st.rerun()

        if glossary_rules:
            st.divider()
            for s_word, t_word in list(glossary_rules.items()):
                c1, c2 = st.columns([5, 1])
                c1.write(f"`{s_word}` → **{t_word}**")
                if c2.button("🗑️", key=f"del_g_{user_lang}_{s_word}"):
                    del glossary_rules[s_word]
                    st.rerun()

    with tab2:
        st.caption(f"Automatically replace unwanted {user_lang} words in the final output.")
        bad_word = st.text_input(f"Unwanted {user_lang} Word / AI Mistake:", key="bad_input")
        good_word = st.text_input(f"Approved {user_lang} Replacement:", key="good_input")
        if st.button("➕ Save Auto-Fix Rule", key="save_fix"):
            if bad_word.strip() and good_word.strip():
                autofix_rules[bad_word.strip()] = good_word.strip()
                st.success(f"Saved: '{bad_word.strip()}' → '{good_word.strip()}'")
                st.rerun()

        if autofix_rules:
            st.divider()
            for b_word, g_word in list(autofix_rules.items()):
                c1, c2 = st.columns([5, 1])
                c1.write(f"`{b_word}` → **{g_word}**")
                if c2.button("🗑️", key=f"del_f_{user_lang}_{b_word}"):
                    del autofix_rules[b_word]
                    st.rerun()

    st.divider()
    all_rules_count = sum(
        len(lang_dict.get("glossary", {})) + len(lang_dict.get("autofix", {}))
        for lang_dict in st.session_state.rules_db.values()
    )

    csv_buffer = StringIO()
    writer = csv.writer(csv_buffer)
    writer.writerow(["Target Language", "Rule Type", "Original Term", "Approved Replacement"])
    for lang_name, sections in st.session_state.rules_db.items():
        for src_w, tgt_w in sections.get("glossary", {}).items():
            writer.writerow([lang_name, "Glossary", src_w, tgt_w])
        for bad_w, good_w in sections.get("autofix", {}).items():
            writer.writerow([lang_name, "Auto-Fix", bad_w, good_w])

    st.download_button(
        label="⬇️ Export Glossary Spreadsheet (.csv)",
        data=csv_buffer.getvalue().encode("utf-8-sig"),
        file_name="translator_glossary.csv",
        mime="text/csv",
        disabled=(all_rules_count == 0),
    )
    if all_rules_count == 0:
        st.caption("Add at least one glossary or auto-fix rule to enable spreadsheet export.")

    uploaded_csv = st.file_uploader("⬆️ Import Glossary Spreadsheet (.csv):", type=["csv"])
    if uploaded_csv is not None:
        try:
            decoded = uploaded_csv.getvalue().decode("utf-8-sig")
            reader = csv.DictReader(StringIO(decoded))
            for row in reader:
                lang_key = (row.get("Target Language") or "").strip()
                rule_type = (row.get("Rule Type") or "").strip().lower()
                orig = (row.get("Original Term") or "").strip()
                repl = (row.get("Approved Replacement") or "").strip()
                if lang_key and orig and repl:
                    st.session_state.rules_db.setdefault(lang_key, {"glossary": {}, "autofix": {}})
                    bucket = "autofix" if "fix" in rule_type else "glossary"
                    st.session_state.rules_db[lang_key][bucket][orig] = repl
            st.success("Glossary spreadsheet imported!")
            st.rerun()
        except Exception:
            st.error("Invalid CSV glossary file. Please use a spreadsheet exported from this app.")


# ---------------------------------------------------------------------------
# 5. Resilient Gemini calls: retry + model fallback
# ---------------------------------------------------------------------------
MODELS_TO_TRY = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
]

_TRANSIENT_MARKERS = (
    "503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED",
    "INTERNAL", "DEADLINE_EXCEEDED", "overloaded",
)
_MODEL_GONE_MARKERS = ("404", "NOT_FOUND")


def _is_transient(err):
    code = getattr(err, "code", None)
    if code in (429, 500, 502, 503, 504):
        return True
    text = str(err)
    return any(marker in text for marker in _TRANSIENT_MARKERS)


def generate_with_fallback(contents, config=None):
    """Call Gemini; retry transient errors, then fall through the model list."""
    last_error = None
    for model_name in MODELS_TO_TRY:
        for attempt in range(2):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as e:
                last_error = e
                if _is_transient(e):
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if any(marker in str(e) for marker in _MODEL_GONE_MARKERS):
                    break  # this model name is unavailable, try the next one
                raise
    raise last_error


def _resp_text(resp):
    try:
        return resp.text or ""
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# 6. Output rules (glossary / auto-fix hard enforcement)
# ---------------------------------------------------------------------------
def apply_output_rules(text, combined_rules):
    """Single-pass, Unicode-safe whole-word replacement (no chained replacements)."""
    rules = {k: v for k, v in combined_rules.items() if k}
    if not rules or not text:
        return text, 0
    keys = sorted(rules.keys(), key=len, reverse=True)
    parts = [f"(?P<g{i}>(?<!\\w){re.escape(k)}(?!\\w))" for i, k in enumerate(keys)]
    pattern = re.compile("|".join(parts), flags=re.IGNORECASE)
    count = 0

    def _sub(match):
        nonlocal count
        count += 1
        idx = int(match.lastgroup[1:])
        return rules[keys[idx]]

    return pattern.sub(_sub, text), count


def build_prompt(target_lang, tone, gloss_dict, fix_dict):
    prompt = f"Translate accurately into {target_lang} using a {tone} tone. "
    if gloss_dict:
        prompt += (
            f"Strictly follow this glossary (source term -> required {target_lang} translation; "
            f"adapt grammatical endings naturally where needed): "
            f"{json.dumps(gloss_dict, ensure_ascii=False)}. "
        )
    if fix_dict:
        prompt += (
            f"Never output these unwanted {target_lang} words; use the replacement instead: "
            f"{json.dumps(fix_dict, ensure_ascii=False)}. "
        )
    prompt += "Return ONLY the translated text without extra commentary or markdown wrappers."
    return prompt


# ---------------------------------------------------------------------------
# 7. Tagged translation (shared by PDF, DOCX and image pipelines)
# ---------------------------------------------------------------------------
def translate_string(tagged_text, target_lang, tone, gloss_dict, fix_dict, tag_prefix="b"):
    """Translate one batch of <{prefix}N>...</{prefix}N> segments. Returns raw tagged text."""
    prompt = (
        f"{build_prompt(target_lang, tone, gloss_dict, fix_dict)}\n\n"
        f"The input is split into segments wrapped in tags such as <{tag_prefix}0>...</{tag_prefix}0>. "
        f"Segments may contain nested run tags such as <r0>...</r0>; keep those intact too.\n"
        f"Universal Rules:\n"
        f"1. Translate ALL text inside every tag into natural, complete {target_lang}: common words, "
        f"sentences, legal clauses, headings, vehicle and document types, month names, institutional / "
        f"government names and abbreviations (translate them into their {target_lang} equivalent), and "
        f"field labels that end with a colon (e.g. 'Qeyd:' becomes the {target_lang} word for 'Note:').\n"
        f"2. Keep ONLY these exactly as spelled in the source, in any language or script: actual personal "
        f"names including patronymic markers (e.g. QIZI, OGLU, KYZY, OGLY, IBN, BIN), serial numbers, VINs, "
        f"license plates, e-mails, URLs, phone numbers and document / registration IDs. Never translate "
        f"or transliterate them into a third language or script.\n"
        f"3. Corrupted source characters: where encoding produced '?' or a replacement character inside "
        f"a word (e.g. 'M?NIK' for a word with a special letter), reconstruct the intended source word from "
        f"context and translate it fully. A real question mark at the end of a sentence stays a question mark.\n"
        f"4. Strict target-language purity: output ONLY {target_lang} (plus the preserved items from rule 2). "
        f"Never leave source-language words or sentences untranslated. If a segment is already in "
        f"{target_lang}, keep it as is.\n"
        f"5. Return exactly one output tag per input tag, with the same tag names and numbers, in the same "
        f"order. Never merge, split, drop or add tags. Keep leading and trailing spaces inside each tag. "
        f"Keep numbers, dates and punctuation sensible.\n"
        f"Return ONLY the tagged translated text:\n\n{tagged_text}"
    )
    return _resp_text(generate_with_fallback(prompt))


def translate_tagged(texts, tag_prefix, target_lang, tone, gloss_dict, fix_dict,
                     max_items=40, max_chars=6000, progress=None):
    """Translate a list of strings in batches. Returns a list (None where translation is missing)."""
    results = [None] * len(texts)
    pattern = re.compile(rf"<{tag_prefix}(\d+)>(.*?)</{tag_prefix}\1>", flags=re.DOTALL)

    def run(indices):
        tagged = "\n".join(f"<{tag_prefix}{n}>{texts[i]}</{tag_prefix}{n}>" for n, i in enumerate(indices))
        raw = translate_string(tagged, target_lang, tone, gloss_dict, fix_dict, tag_prefix)
        for num, body in pattern.findall(raw):
            n = int(num)
            if 0 <= n < len(indices):
                results[indices[n]] = body

    pending = [i for i, t in enumerate(texts) if t and t.strip()]
    done = 0

    def tick(count):
        nonlocal done
        done += count
        if progress and pending:
            progress(done / len(pending))

    batch, chars = [], 0
    for i in pending:
        if batch and (len(batch) >= max_items or chars + len(texts[i]) > max_chars):
            run(batch)
            tick(len(batch))
            batch, chars = [], 0
        batch.append(i)
        chars += len(texts[i])
    if batch:
        run(batch)
        tick(len(batch))

    missing = [i for i in pending if results[i] is None]
    for start in range(0, len(missing), 10):
        try:
            run(missing[start:start + 10])
        except Exception:
            pass
    return results


# ---------------------------------------------------------------------------
# 8. Universal font selection (Linux first, safe fallback to Helvetica)
# ---------------------------------------------------------------------------
_REGULAR_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansHebrew-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansGeorgian-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
_BOLD_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
_FONT_CACHE = {}


def _load_font(path):
    if path not in _FONT_CACHE:
        try:
            _FONT_CACHE[path] = pymupdf.Font(fontfile=path)
        except Exception:
            _FONT_CACHE[path] = None
    return _FONT_CACHE[path]


def _font_covers(font, text):
    for ch in text:
        if ch.isspace() or ord(ch) < 32:
            continue
        try:
            if not font.has_glyph(ord(ch)):
                return False
        except Exception:
            return False
    return True


def _pick_font(text, is_bold=False):
    """Return (pymupdf.Font, path_or_None) covering every glyph in text when possible."""
    candidates = (_BOLD_FONTS + _REGULAR_FONTS) if is_bold else _REGULAR_FONTS
    first_usable = None
    for path in candidates:
        if not os.path.exists(path):
            continue
        font = _load_font(path)
        if font is None:
            continue
        if first_usable is None:
            first_usable = (font, path)
        if _font_covers(font, text):
            return font, path
    try:
        cjk = pymupdf.Font("cjk")
        if _font_covers(cjk, text):
            return cjk, None
    except Exception:
        pass
    if first_usable is not None:
        return first_usable
    return pymupdf.Font("helv"), None


def _is_rtl(text):
    for ch in text:
        code = ord(ch)
        if 0x0590 <= code <= 0x08FF or 0xFB1D <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF:
            return True
    return False


# ---------------------------------------------------------------------------
# 9. PDF: layout-preserving in-place translation
# ---------------------------------------------------------------------------
COLUMN_GAP = 40      # only used for single-row table lines
MIN_FONT = 5.5
MAX_PDF_PAGES = 60   # raise or lower to match your hosting limits


def _line_chars(line):
    out = []
    for span in line.get("spans", []):
        flags = span.get("flags", 0)
        font_name = (span.get("font") or "").lower()
        bold = bool(flags & 16) or "bold" in font_name
        size = float(span.get("size", 10.0))
        color = int(span.get("color", 0))
        for ch in span.get("chars", []):
            out.append((pymupdf.Rect(ch["bbox"]), ch.get("c", ""), size, color, bold))
    # Some generators write the right-hand cell first in the content stream.
    # Restore visual left-to-right order (RTL scripts keep their stream order).
    if not any(_is_rtl(item[1]) for item in out):
        out.sort(key=lambda item: item[0].x0)
    return out


def _chars_to_text(chars):
    buf, prev = [], None
    for bbox, c, size, _, _ in chars:
        if c.isspace():
            if buf and buf[-1] != " ":
                buf.append(" ")
            prev = None
            continue
        if prev is not None and (bbox.x0 - prev.x1) > max(1.8, size * 0.3) and buf and buf[-1] != " ":
            buf.append(" ")
        buf.append(c)
        prev = bbox
    return "".join(buf).strip()


def _chars_rect(chars):
    rect = None
    for bbox, c, _, _, _ in chars:
        if c.isspace():
            continue
        rect = pymupdf.Rect(bbox) if rect is None else (rect | bbox)
    return rect


def _split_columns(chars):
    """Split a SINGLE-ROW line into side-by-side table columns by large horizontal gaps."""
    groups = [[]]
    prev_item = None
    for item in chars:
        bbox, c = item[0], item[1]
        if not c.isspace():
            if prev_item is not None:
                gap = bbox.x0 - prev_item[0].x1
                style_changed = item[3] != prev_item[3] or item[4] != prev_item[4]
                # New cell on a wide gap, or on a color/weight change with a clear gap
                # (e.g. grey "Label :" followed by a dark value).
                if gap > COLUMN_GAP or (style_changed and gap > item[2] * 1.5):
                    groups.append([])
            prev_item = item
        groups[-1].append(item)
    return [g for g in groups if g]


def _make_item(char_lists):
    """Build one text item (paragraph or cell) from one or more lines of characters."""
    texts, rect, last_x1, tops = [], None, None, []
    sizes, colors, bolds = Counter(), Counter(), Counter()
    entries = []
    for chars in char_lists:
        line_rect = _chars_rect(chars)
        line_text = _chars_to_text(chars)
        if line_text and line_rect is not None:
            entries.append((line_rect, line_text, chars))
    entries.sort(key=lambda e: round(e[0].y0, 1))  # reading order = top to bottom
    for line_rect, line_text, chars in entries:
        texts.append(line_text)
        tops.append(line_rect.y0)
        rect = pymupdf.Rect(line_rect) if rect is None else (rect | line_rect)
        last_x1 = line_rect.x1
        for bbox, c, size, color, bold in chars:
            if c.isspace():
                continue
            sizes[round(size, 1)] += 1
            colors[color] += 1
            bolds[bold] += 1
    if not texts or rect is None:
        return None
    color_int = colors.most_common(1)[0][0]
    return {
        "rect": rect,
        "text": " ".join(texts),
        "size": sizes.most_common(1)[0][0],
        "color": (
            ((color_int >> 16) & 255) / 255.0,
            ((color_int >> 8) & 255) / 255.0,
            (color_int & 255) / 255.0,
        ),
        "bold": bolds[True] > bolds[False],
        "lines": len(texts),
        "last_x1": last_x1,
        "tops": tops,
    }


def _has_side_by_side(line_lists):
    rects = [r for r in (_chars_rect(c) for c in line_lists) if r is not None]
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            overlap = min(rects[i].y1, rects[j].y1) - max(rects[i].y0, rects[j].y0)
            if overlap > 0.5 * min(rects[i].height, rects[j].height):
                return True
    return False


def _line_ratio(item):
    """Original line pitch / font size, so translated paragraphs keep their leading."""
    tops = sorted(item.get("tops", []))
    diffs = [b - a for a, b in zip(tops, tops[1:]) if b - a > 1]
    if not diffs:
        return None
    diffs.sort()
    pitch = diffs[len(diffs) // 2]
    return max(1.05, min(1.6, pitch / item["size"]))


def _extract_text_items(page):
    flags = getattr(pymupdf, "TEXT_PRESERVE_WHITESPACE", 1) | getattr(pymupdf, "TEXT_MEDIABOX_CLIP", 64)
    items = []
    for block in page.get_text("rawdict", flags=flags)["blocks"]:
        if block.get("type") != 0:
            continue
        lines = block.get("lines", [])
        if not lines:
            continue
        if len(lines) == 1:
            # Single row: safe to split side-by-side table columns.
            for group in _split_columns(_line_chars(lines[0])):
                item = _make_item([group])
                if item:
                    items.append(item)
        else:
            line_lists = [_line_chars(ln) for ln in lines]
            if _has_side_by_side(line_lists):
                # MuPDF grouped a "label | value" row into one block: each line is its own cell.
                for chars in line_lists:
                    for group in _split_columns(chars):
                        item = _make_item([group])
                        if item:
                            items.append(item)
            else:
                # Real paragraph: never split on horizontal gaps (justified spacing).
                item = _make_item(line_lists)
                if item:
                    items.append(item)
    return items


def _merge_text_items(items):
    """Merge overlapping boxes and vertically adjacent lines of one paragraph."""
    merged = []
    for it in sorted(items, key=lambda x: (round(x["rect"].y0, 1), x["rect"].x0)):
        target = None
        for m in reversed(merged[-40:]):
            r1, r2 = m["rect"], it["rect"]
            inter = r1 & r2
            if not inter.is_empty:
                small = min(r1.get_area(), r2.get_area())
                if small > 0 and inter.get_area() / small > 0.5:
                    target = m
                    break
            same_style = abs(m["size"] - it["size"]) < 0.6 and m["bold"] == it["bold"]
            if not same_style:
                continue
            left_diff = it["rect"].x0 - r1.x0
            same_left = abs(left_diff) < 3 or (m["lines"] == 1 and -it["size"] * 3 < left_diff < -3)
            gap = r2.y0 - r1.y1
            line_full = (
                m["last_x1"] >= r1.x1 - max(6.0, m["size"])
                and r1.width >= m["size"] * 8
            )
            if same_left and -2 <= gap <= it["size"] * 0.6 and r2.x1 <= r1.x1 + 4 and line_full:
                target = m
                break
        if target is None:
            merged.append(dict(it))
        else:
            target["rect"] = target["rect"] | it["rect"]
            target["text"] = f"{target['text']} {it['text']}".strip()
            target["lines"] += it["lines"]
            target["last_x1"] = it["last_x1"]
            target["tops"] = target["tops"] + it["tops"]
    return merged


def _page_obstacles(page):
    """Images and non-trivial vector shapes (QR codes, boxes) that translated text must not cover."""
    page_area = page.rect.get_area()
    obstacles = []
    try:
        for info in page.get_image_info():
            r = pymupdf.Rect(info["bbox"])
            if 4 < r.width and 4 < r.height and r.get_area() < page_area * 0.6:
                obstacles.append(r)
    except Exception:
        pass
    try:
        for d in page.get_drawings()[:600]:
            r = pymupdf.Rect(d["rect"])
            if r.width > 4 and r.height > 4 and r.get_area() < page_area * 0.5:
                obstacles.append(r)
    except Exception:
        pass
    return obstacles


def _fill(tw, box, text, font, size, rtl, lineheight=None):
    kwargs = {"font": font, "fontsize": size}
    if lineheight:
        kwargs["lineheight"] = lineheight
    try:
        if rtl:
            try:
                return tw.fill_textbox(
                    box, text, align=pymupdf.TEXT_ALIGN_RIGHT, right_to_left=True, **kwargs
                )
            except TypeError:
                return tw.fill_textbox(box, text, align=pymupdf.TEXT_ALIGN_RIGHT, **kwargs)
        return tw.fill_textbox(box, text, **kwargs)
    except (ValueError, TypeError):
        return [text]


def _place_text(page, box, text, size, color, bold, lineheight=None):
    font, _ = _pick_font(text, is_bold=bold)
    rtl = _is_rtl(text)
    current = size
    while current >= MIN_FONT:
        tw = pymupdf.TextWriter(page.rect, color=color)
        if not _fill(tw, box, text, font, current, rtl, lineheight):
            tw.write_text(page)
            return
        current -= 0.5
    tw = pymupdf.TextWriter(page.rect, color=color)
    _fill(tw, box, text, font, MIN_FONT, rtl, lineheight)
    tw.write_text(page)


def _apply_redactions(page):
    """Apply redactions but keep images and vector graphics."""
    kwargs = {"images": pymupdf.PDF_REDACT_IMAGE_NONE}
    if hasattr(pymupdf, "PDF_REDACT_LINE_ART_NONE"):
        kwargs["graphics"] = pymupdf.PDF_REDACT_LINE_ART_NONE
    try:
        page.apply_redactions(**kwargs)
    except TypeError:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)


def _is_scanned_page(page):
    """A page dominated by one big image with no visible live text = a scan."""
    page_area = page.rect.get_area()
    try:
        big_image = any(
            pymupdf.Rect(info["bbox"]).get_area() >= page_area * 0.7
            for info in page.get_image_info()
        )
    except Exception:
        return False
    if not big_image:
        return False
    try:
        visible_text = any(t.get("type") != 3 for t in page.get_texttrace())  # 3 = invisible OCR layer
    except Exception:
        visible_text = bool(page.get_text("text").strip())
    return not visible_text


def _translate_scanned_page(page, target_lang, tone, gloss_dict, fix_dict):
    png = page.get_pixmap(dpi=150).tobytes("png")
    new_png, preview, fixed = translate_image(png, target_lang, tone, gloss_dict, fix_dict, "PNG")
    if new_png is None:
        return "", 0
    page.add_redact_annot(page.rect, fill=None)  # drops any hidden OCR text layer
    _apply_redactions(page)
    page.insert_image(page.rect, stream=new_png)
    return preview, fixed


def translate_pdf_in_place(file_bytes, target_lang, tone, gloss_dict, fix_dict, progress=None):
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    if doc.page_count > MAX_PDF_PAGES:
        count = doc.page_count
        doc.close()
        raise ValueError(f"This PDF has {count} pages; the limit is {MAX_PDF_PAGES} pages per file.")
    rules = {**gloss_dict, **fix_dict}
    total_fixed = 0
    preview_lines = []

    for page_no, page in enumerate(doc):
        if progress:
            progress(page_no / doc.page_count, f"Translating page {page_no + 1} of {doc.page_count}...")

        if _is_scanned_page(page):
            scan_preview, scan_fixed = _translate_scanned_page(page, target_lang, tone, gloss_dict, fix_dict)
            if scan_preview:
                preview_lines.append(scan_preview)
            total_fixed += scan_fixed
            continue

        items = _merge_text_items(_extract_text_items(page))
        if not items:
            continue

        translations = translate_tagged(
            [it["text"] for it in items], "b", target_lang, tone, gloss_dict, fix_dict
        )

        replacements = []
        for it, tr in zip(items, translations):
            text = (tr if tr is not None else it["text"]).strip()
            text, fixed = apply_output_rules(text, rules)
            total_fixed += fixed
            text = re.sub(r"\s*\n\s*", " ", text)
            preview_lines.append(text)
            replacements.append((it, text))

        # Remove only the original text: keep images, vector art, borders and backgrounds.
        for it, _ in replacements:
            r = it["rect"]
            safe = pymupdf.Rect(r.x0 + 0.5, r.y0 + 0.5, r.x1 - 0.5, r.y1 - 0.5)
            if safe.width > 1 and safe.height > 1:
                page.add_redact_annot(safe, fill=None)
        _apply_redactions(page)

        obstacles = _page_obstacles(page) + [it["rect"] for it, _ in replacements]

        for idx, (it, text) in enumerate(replacements):
            rect = it["rect"]
            others = [o for j, o in enumerate(obstacles) if j != (len(obstacles) - len(replacements) + idx)]
            multiline = it["lines"] > 1

            bottom_limit = page.rect.y1 - 20
            for o in others:
                h_overlap = min(o.x1, rect.x1 + 3) - max(o.x0, rect.x0)
                if o.y0 >= rect.y1 - 1 and h_overlap > 2:
                    bottom_limit = min(bottom_limit, o.y0 - 1)

            if multiline:
                right = min(page.rect.x1 - 15, rect.x1 + 3)
                bottom = min(bottom_limit, rect.y1 + max(10.0, rect.height * 0.5))
            else:
                right = min(page.rect.x1 - 25, rect.x1 + 55)
                for o in others:
                    v_overlap = min(o.y1, rect.y1) - max(o.y0, rect.y0)
                    if o.x0 >= rect.x1 - 1 and o.x0 > rect.x0 + 5 and v_overlap > 2:
                        right = min(right, o.x0 - 4)
                right = max(right, rect.x1 + 3)
                bottom = min(bottom_limit, rect.y1 + 3)

            bottom = max(bottom, rect.y1 + 1)
            box = pymupdf.Rect(rect.x0, rect.y0 - 1, right, bottom)
            _place_text(page, box, text, it["size"], it["color"], it["bold"], _line_ratio(it))

    if progress:
        progress(1.0, "Saving PDF...")
    out_bytes = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out_bytes, "\n\n".join(preview_lines), total_fixed


# ---------------------------------------------------------------------------
# 10. DOCX: in-place run-level translation (colors, shading, images preserved)
# ---------------------------------------------------------------------------
W_P, W_R, W_T, W_RPR = qn("w:p"), qn("w:r"), qn("w:t"), qn("w:rPr")
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _owner_paragraph(el):
    parent = el.getparent()
    while parent is not None and parent.tag != W_P:
        parent = parent.getparent()
    return parent


def _group_text(group):
    return "".join("".join(t.text or "" for t in r.findall(W_T)) for r in group)


def _paragraph_groups(p):
    """Group consecutive text runs that share identical formatting."""
    groups, last_key = [], None
    for r in p.iter(W_R):
        if _owner_paragraph(r) is not p:
            continue
        if not r.findall(W_T):
            last_key = None
            continue
        if not all(child.tag in (W_RPR, W_T) for child in r):
            groups.append([r])  # run also holds tabs, breaks, symbols: keep it standalone
            last_key = None
            continue
        rpr = r.find(W_RPR)
        key = etree.tostring(rpr) if rpr is not None else b""
        if groups and last_key is not None and key == last_key:
            groups[-1].append(r)
        else:
            groups.append([r])
        last_key = key
    return [g for g in groups if _group_text(g) != ""]


def _set_run_text(run, text):
    nodes = run.findall(W_T)
    if not nodes:
        return
    nodes[0].text = text
    nodes[0].set(XML_SPACE, "preserve")
    for extra in nodes[1:]:
        extra.text = ""


def _keep_edge_spaces(orig, new):
    if not orig.strip():
        return orig
    lead = orig[: len(orig) - len(orig.lstrip())]
    trail = orig[len(orig.rstrip()):]
    return lead + new.strip() + trail


def _collect_units(root):
    units = []
    for p in root.iter(W_P):
        groups = _paragraph_groups(p)
        if not groups:
            continue
        joined = "".join(_group_text(g) for g in groups)
        if not any(ch.isalpha() for ch in joined):
            continue
        unit = "".join(f"<r{i}>{_group_text(g)}</r{i}>" for i, g in enumerate(groups))
        units.append((groups, unit))
    return units


def _collect_docx_roots(doc):
    roots = [doc.element.body]
    for section in doc.sections:
        for hf in (
            section.header, section.first_page_header, section.even_page_header,
            section.footer, section.first_page_footer, section.even_page_footer,
        ):
            try:
                if hf.is_linked_to_previous:
                    continue
                el = hf._element
                if not any(el is existing for existing in roots):
                    roots.append(el)
            except Exception:
                continue

    writebacks = []
    try:
        for rel in doc.part.rels.values():
            if rel.is_external or not rel.reltype.endswith(("/footnotes", "/endnotes")):
                continue
            part = rel.target_part
            if hasattr(part, "_element"):
                roots.append(part._element)
            else:
                root = etree.fromstring(part.blob)
                roots.append(root)
                writebacks.append((part, root))
    except Exception:
        pass
    return roots, writebacks


def translate_docx_in_place(file_bytes, target_lang, tone, gloss_dict, fix_dict, progress=None):
    doc = docx.Document(BytesIO(file_bytes))
    rules = {**gloss_dict, **fix_dict}
    roots, writebacks = _collect_docx_roots(doc)

    all_units = []
    for root in roots:
        all_units.extend(_collect_units(root))

    unique_units = list(dict.fromkeys(unit for _, unit in all_units))
    translated_units = dict(zip(
        unique_units,
        translate_tagged(
            unique_units, "p", target_lang, tone, gloss_dict, fix_dict, max_items=30,
            progress=(lambda f: progress(f, "Translating document...")) if progress else None,
        ),
    ))

    run_pattern = re.compile(r"<r(\d+)>(.*?)</r\1>", flags=re.DOTALL)
    total_fixed = 0
    for groups, unit in all_units:
        translated = translated_units.get(unit)
        if translated is None:
            continue
        inner = {int(n): body for n, body in run_pattern.findall(translated)}
        if not inner:
            # Model dropped run tags: put the whole paragraph in the first run.
            plain = re.sub(r"</?r\d+>", "", translated).strip()
            if plain:
                inner = {0: plain}
                for gi in range(1, len(groups)):
                    inner[gi] = ""
        for gi, group in enumerate(groups):
            if gi not in inner:
                continue
            orig = _group_text(group)
            new = inner[gi].replace("\n", " ")
            if orig.strip() and not new.strip() and len(groups) > 1 and gi not in inner:
                continue
            new, fixed = apply_output_rules(new, rules)
            total_fixed += fixed
            if new.strip() or not orig.strip():
                new = _keep_edge_spaces(orig, new)
            _set_run_text(group[0], new)
            for extra in group[1:]:
                _set_run_text(extra, "")

    for part, root in writebacks:
        try:
            part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        except Exception:
            pass

    preview = []
    for p in doc.element.body.iter(W_P):
        text = "".join(_group_text([r]) for r in p.iter(W_R) if _owner_paragraph(r) is p).strip()
        if text:
            preview.append(text)

    out = BytesIO()
    doc.save(out)
    return out.getvalue(), "\n\n".join(preview), total_fixed


def create_docx_from_text(translated_text):
    """Fresh .docx for PDF / pasted text / .txt output (never used for uploaded .docx files)."""
    out_doc = docx.Document()
    for line in translated_text.split("\n"):
        if line.startswith("### "):
            out_doc.add_heading(line[4:].strip(), level=3)
        elif line.startswith("## "):
            out_doc.add_heading(line[3:].strip(), level=2)
        elif line.startswith("# "):
            out_doc.add_heading(line[2:].strip(), level=1)
        else:
            out_doc.add_paragraph(line)
    buffer = BytesIO()
    out_doc.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# 11. Images (.png / .jpg): Gemini Vision boxes + background-matched redraw
# ---------------------------------------------------------------------------
def _pil_font(path, size):
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _wrap_pil(text, font, max_w):
    lines = []
    for paragraph in text.split("\n"):
        use_words = " " in paragraph.strip()
        tokens = paragraph.split(" ") if use_words else list(paragraph)
        sep = " " if use_words else ""
        current = ""
        for tok in tokens:
            trial = tok if not current else current + sep + tok
            if not current or font.getlength(trial) <= max_w:
                current = trial
            else:
                lines.append(current)
                current = tok
        lines.append(current)
    return lines


def _fit_pil_text(text, path, box_w, box_h, start_size):
    size = int(max(6, min(start_size, 300)))
    while size >= 6:
        font = _pil_font(path, size)
        lines = _wrap_pil(text, font, box_w)
        line_h = int(size * 1.2)
        if len(lines) * line_h <= box_h and all(font.getlength(ln) <= box_w for ln in lines):
            return font, lines, line_h
        size -= 1
    font = _pil_font(path, 6)
    return font, _wrap_pil(text, font, box_w), 7


def _sample_bg(img_rgb, box, margin=4):
    """Median color of a thin ring just outside the box = the local background."""
    width, height = img_rgb.size
    x0, y0, x1, y1 = box
    strips = [
        (x0, max(0, y0 - margin), x1, y0),
        (x0, y1, x1, min(height, y1 + margin)),
        (max(0, x0 - margin), y0, x0, y1),
        (x1, y0, min(width, x1 + margin), y1),
    ]
    pixels = []
    for sx0, sy0, sx1, sy1 in strips:
        if sx1 > sx0 and sy1 > sy0:
            pixels.extend(img_rgb.crop((sx0, sy0, sx1, sy1)).getdata())
    if not pixels:
        return (255, 255, 255)
    mid = len(pixels) // 2
    return tuple(sorted(px[c] for px in pixels)[mid] for c in range(3))


def _luma(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _parse_hex(value, default=(0, 0, 0)):
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (value or "").strip())
    if not m:
        return default
    h = m.group(1)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def translate_image(file_bytes, target_lang, tone, gloss_dict, fix_dict, out_format):
    rules = {**gloss_dict, **fix_dict}
    base = ImageOps.exif_transpose(Image.open(BytesIO(file_bytes)))
    canvas = base.convert("RGBA")
    src_rgb = base.convert("RGB")
    width, height = src_rgb.size

    detect_prompt = (
        "Detect every piece of visible text in this image. Group each paragraph, label or table cell into "
        "ONE entry (a multi-line paragraph is one entry). Return a JSON array; each item must have: "
        "\"text\" (exact source text, joined into one string, no translation), "
        "\"box_2d\" ([ymin, xmin, ymax, xmax], integers normalized to 0-1000), "
        "\"text_color\" (hex like #RRGGBB of the text itself), "
        "\"align\" (\"left\", \"center\" or \"right\"). "
        "Return ONLY the JSON array."
    )
    resp = generate_with_fallback(
        [src_rgb, detect_prompt],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    raw = re.sub(r"^```(?:json)?|```$", "", _resp_text(resp).strip(), flags=re.MULTILINE).strip()
    try:
        data = json.loads(raw)
    except Exception:
        data = []
    if isinstance(data, dict):
        data = data.get("items") or data.get("texts") or []

    entries = []
    for d in data:
        try:
            ymin, xmin, ymax, xmax = [float(v) for v in d["box_2d"]]
            text = str(d["text"]).strip()
        except Exception:
            continue
        if not text:
            continue
        x0 = int(max(0, min(width, xmin / 1000 * width)))
        x1 = int(max(0, min(width, xmax / 1000 * width)))
        y0 = int(max(0, min(height, ymin / 1000 * height)))
        y1 = int(max(0, min(height, ymax / 1000 * height)))
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        entries.append({
            "text": text,
            "box": (x0, y0, x1, y1),
            "color": _parse_hex(d.get("text_color")),
            "align": d.get("align", "left"),
        })
    if not entries:
        return None, "", 0

    translations = translate_tagged([e["text"] for e in entries], "b", target_lang, tone, gloss_dict, fix_dict)

    draw = ImageDraw.Draw(canvas)
    total_fixed = 0
    preview = []
    pad = 2
    for entry, tr in zip(entries, translations):
        text = (tr if tr is not None else entry["text"]).strip()
        text, fixed = apply_output_rules(text, rules)
        total_fixed += fixed
        preview.append(text)

        x0, y0, x1, y1 = entry["box"]
        cx0, cy0 = max(0, x0 - pad), max(0, y0 - pad)
        cx1, cy1 = min(width, x1 + pad), min(height, y1 + pad)
        bg = _sample_bg(src_rgb, (cx0, cy0, cx1, cy1))
        draw.rectangle([cx0, cy0, cx1, cy1], fill=bg + (255,))

        color = entry["color"]
        if abs(_luma(color) - _luma(bg)) < 90:
            color = (0, 0, 0) if _luma(bg) > 128 else (255, 255, 255)

        box_w, box_h = x1 - x0, y1 - y0
        _, font_path = _pick_font(text, is_bold=False)
        font, lines, line_h = _fit_pil_text(text, font_path, box_w, box_h, box_h * 0.9)
        top = y0 + max(0, (box_h - len(lines) * line_h) / 2)
        for i, line in enumerate(lines):
            line_w = font.getlength(line)
            if entry["align"] == "center":
                x = x0 + (box_w - line_w) / 2
            elif entry["align"] == "right":
                x = x1 - line_w
            else:
                x = x0
            draw.text((x, top + i * line_h), line, font=font, fill=color + (255,))

    out = BytesIO()
    if out_format == "JPEG":
        canvas.convert("RGB").save(out, format="JPEG", quality=95, subsampling=0)
    else:
        canvas.save(out, format=out_format)
    return out.getvalue(), "\n\n".join(preview), total_fixed


# ---------------------------------------------------------------------------
# 11b. Plain text (.txt / pasted): chunked translation of any length
# ---------------------------------------------------------------------------
def _split_text_chunks(text, max_chars=6000):
    """Split at line / sentence boundaries; ''.join(chunks) == text."""
    pieces = []
    for line in text.splitlines(keepends=True):
        if len(line) <= max_chars:
            pieces.append(line)
            continue
        for sentence in re.findall(r".+?(?:[.!?\u3002\uff01\uff1f]+\s+|$)", line, flags=re.DOTALL):
            while len(sentence) > max_chars:
                pieces.append(sentence[:max_chars])
                sentence = sentence[max_chars:]
            if sentence:
                pieces.append(sentence)
    chunks, buf = [], ""
    for piece in pieces:
        if buf and len(buf) + len(piece) > max_chars:
            chunks.append(buf)
            buf = ""
        buf += piece
    if buf:
        chunks.append(buf)
    return chunks


def translate_plain_text(text, target_lang, tone, gloss_dict, fix_dict, progress=None):
    rules = {**gloss_dict, **fix_dict}
    chunks = _split_text_chunks(text)
    output, total_fixed = [], 0
    for n, chunk in enumerate(chunks):
        if progress:
            progress(n / max(len(chunks), 1), f"Translating part {n + 1} of {len(chunks)}...")
        if not any(ch.isalpha() for ch in chunk):
            output.append(chunk)
            continue
        prompt = (
            f"{build_prompt(target_lang, tone, gloss_dict, fix_dict)}\n"
            f"This is part {n + 1} of {len(chunks)} of a longer text: translate only this part, completely. "
            f"Preserve the original structure, headings, lists, tables and line breaks (clean Markdown is fine). "
            f"Keep ONLY personal names (including patronymic markers), serial numbers, VINs, license plates, "
            f"e-mails, URLs and document IDs exactly as written; translate everything else, including field "
            f"labels and institutional abbreviations, into {target_lang}. Reconstruct characters corrupted "
            f"to '?' from context. Output only {target_lang} plus those preserved items.\n\nText:\n{chunk}"
        )
        translated = _resp_text(generate_with_fallback(prompt))
        if not translated.strip():
            translated = chunk
        translated, fixed = apply_output_rules(translated, rules)
        total_fixed += fixed
        trailing = chunk[len(chunk.rstrip()):]
        output.append(translated.rstrip() + trailing)
    if progress:
        progress(1.0, "Finishing...")
    return "".join(output), total_fixed


# ---------------------------------------------------------------------------
# 12. Input Area & Session Storage for Export
# ---------------------------------------------------------------------------
if "last_export" not in st.session_state:
    st.session_state.last_export = None

uploaded_file = st.file_uploader(
    "Upload document (DOCX and PDF keep full layout; PNG/JPG and TXT also supported):",
    type=["docx", "pdf", "txt", "png", "jpg", "jpeg"],
)
user_text = st.text_area("Or paste text to translate:", height=150)

has_valid_input = (uploaded_file is not None) or bool(user_text and user_text.strip())

# ---------------------------------------------------------------------------
# 13. Translate Action
# ---------------------------------------------------------------------------
if st.button("Translate", type="primary", disabled=not has_valid_input):
    with st.spinner("Translating and preserving document layout..."):
        try:
            clean_lang_slug = re.sub(r"[^a-zA-Z0-9]+", "_", user_lang.lower()).strip("_")
            progress_bar = st.progress(0.0, text="Starting...")

            def report(fraction, message="Translating..."):
                progress_bar.progress(min(max(float(fraction), 0.0), 1.0), text=message)

            export = {
                "text": "", "docx_bytes": None, "docx_name": None, "txt_name": None,
                "pdf_bytes": None, "pdf_name": None,
                "img_bytes": None, "img_name": None, "img_mime": None,
                "fixed": 0, "active_rules": total_active_rules, "lang": user_lang,
            }
            file_name = uploaded_file.name.lower() if uploaded_file is not None else ""
            stem = os.path.splitext(uploaded_file.name)[0] if uploaded_file is not None else "translated"

            if file_name.endswith(".docx"):
                docx_bytes, preview_text, total_fixed = translate_docx_in_place(
                    uploaded_file.getvalue(), user_lang, domain_tone, glossary_rules, autofix_rules,
                    progress=report,
                )
                export.update(
                    docx_bytes=docx_bytes,
                    docx_name=f"{stem}_{clean_lang_slug}.docx",
                    txt_name=f"{stem}_{clean_lang_slug}.txt",
                )

            elif file_name.endswith(".pdf"):
                pdf_bytes, preview_text, total_fixed = translate_pdf_in_place(
                    uploaded_file.getvalue(), user_lang, domain_tone, glossary_rules, autofix_rules,
                    progress=report,
                )
                export.update(
                    pdf_bytes=pdf_bytes,
                    pdf_name=f"{stem}_{clean_lang_slug}.pdf",
                    docx_bytes=create_docx_from_text(preview_text) if preview_text.strip() else None,
                    docx_name=f"{stem}_{clean_lang_slug}.docx",
                    txt_name=f"{stem}_{clean_lang_slug}.txt",
                )

            elif file_name.endswith((".png", ".jpg", ".jpeg")):
                is_png = file_name.endswith(".png")
                out_format = "PNG" if is_png else "JPEG"
                report(0.2, "Reading text in the image...")
                img_bytes, preview_text, total_fixed = translate_image(
                    uploaded_file.getvalue(), user_lang, domain_tone,
                    glossary_rules, autofix_rules, out_format,
                )
                if img_bytes is None:
                    st.warning("No readable text was found in the image.")
                    st.session_state.last_export = None
                    st.stop()
                ext = "png" if is_png else "jpg"
                export.update(
                    img_bytes=img_bytes,
                    img_name=f"{stem}_{clean_lang_slug}.{ext}",
                    img_mime="image/png" if is_png else "image/jpeg",
                    txt_name=f"{stem}_{clean_lang_slug}.txt",
                )

            else:
                if uploaded_file is not None:
                    source_text = uploaded_file.getvalue().decode("utf-8", errors="ignore")
                    if not source_text.strip():
                        st.warning("The uploaded .txt file is empty.")
                        st.stop()
                else:
                    source_text = user_text.strip()

                preview_text, total_fixed = translate_plain_text(
                    source_text, user_lang, domain_tone, glossary_rules, autofix_rules, progress=report
                )
                export.update(
                    docx_bytes=create_docx_from_text(preview_text) if preview_text.strip() else None,
                    docx_name=f"{stem}_{clean_lang_slug}.docx",
                    txt_name=f"{stem}_{clean_lang_slug}.txt",
                )

            progress_bar.empty()
            if preview_text and preview_text.strip():
                export["text"] = preview_text.strip()
                export["fixed"] = total_fixed
                st.session_state.last_export = export
            else:
                st.session_state.last_export = None
                st.warning("No readable text was found to translate or export.")

        except Exception as e:
            st.session_state.last_export = None
            st.error(f"Translation error: {e}")

# ---------------------------------------------------------------------------
# 14. Persistent Export Section
# ---------------------------------------------------------------------------
export_data = st.session_state.last_export
if export_data and export_data["text"].strip():
    st.subheader("Finished Result:")
    if export_data.get("img_bytes"):
        st.image(export_data["img_bytes"], use_container_width=True)
    with st.expander("Translated text", expanded=not export_data.get("img_bytes")):
        st.write(export_data["text"])
    st.success(
        f"Done! {export_data['fixed']} hard rules enforced "
        f"({export_data['active_rules']} total rules active for {export_data['lang']})."
    )

    col_e1, col_e2, col_e3, col_e4 = st.columns([2, 2, 2, 1])
    with col_e1:
        if export_data.get("docx_bytes"):
            st.download_button(
                label="⬇️ Download Word (.docx)",
                data=export_data["docx_bytes"],
                file_name=export_data["docx_name"],
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        elif export_data.get("img_bytes"):
            ext_label = "PNG" if export_data["img_mime"] == "image/png" else "JPG"
            st.download_button(
                label=f"⬇️ Download Image (.{ext_label.lower()})",
                data=export_data["img_bytes"],
                file_name=export_data["img_name"],
                mime=export_data["img_mime"],
            )
    with col_e2:
        st.download_button(
            label="⬇️ Download Text (.txt)",
            data=export_data["text"],
            file_name=export_data["txt_name"],
            mime="text/plain",
        )
    with col_e3:
        if export_data.get("pdf_bytes"):
            st.download_button(
                label="⬇️ Download PDF (.pdf)",
                data=export_data["pdf_bytes"],
                file_name=export_data["pdf_name"],
                mime="application/pdf",
            )
    with col_e4:
        if st.button("🗑️ Clear"):
            st.session_state.last_export = None
            st.rerun()
