import streamlit as st
from google import genai
from PIL import Image
import docx
from io import BytesIO, StringIO
import csv
import json
import os
import re
import pymupdf
import time
from collections import Counter


# 1. Page Config & Title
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

# 2. Sidebar Access & API Key Gate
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
        ["Standard Professional", "Formal Legal & Contract", "Technical & IT", "Business & Marketing", "Natural & Casual"]
    )

if not active_api_key:
    st.warning("👈 Please unlock the app in the left sidebar using an Access Code or your own Gemini API Key.")
    st.stop()

client = genai.Client(api_key=active_api_key)

# 3. Universal Language Selector & Per-User Glossary
if "rules_db" not in st.session_state:
    st.session_state.rules_db = {}

POPULAR_LANGUAGES = [
    "English", "Azerbaijani", "Russian", "Turkish",
    "German", "French", "Spanish", "Italian", "Portuguese",
    "Arabic", "Persian", "Chinese (Simplified)", "Japanese", "Korean",
    "Ukrainian", "Kazakh", "Georgian", "Polish", "Dutch", "Hindi",
    "Other (Type custom language...)"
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

# 4. Top-to-Bottom Two-Tab Glossary Manager + Excel/CSV Export & Import
with st.expander(f"📚 Manage Terminology for {user_lang} ({total_active_rules} active rules)"):
    tab1, tab2 = st.tabs([
        f"📖 Bilingual Glossary ({len(glossary_rules)})",
        f"🔧 {user_lang} Auto-Fix ({len(autofix_rules)})"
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
        disabled=(all_rules_count == 0)
    )
    if all_rules_count == 0:
        st.caption("Add at least one glossary or auto-fix rule to enable spreadsheet export.")

    uploaded_csv = st.file_uploader("⬆️ Import Glossary Spreadsheet (.csv):", type=["csv"])
    if uploaded_csv is not None:
        try:
            decoded = uploaded_csv.getvalue().decode("utf-8-sig")
            reader = csv.DictReader(StringIO(decoded))
            for row in reader:
                lang_key = row.get("Target Language", "").strip()
                rule_type = row.get("Rule Type", "").strip().lower()
                orig = row.get("Original Term", "").strip()
                repl = row.get("Approved Replacement", "").strip()
                if lang_key and orig and repl:
                    st.session_state.rules_db.setdefault(lang_key, {"glossary": {}, "autofix": {}})
                    bucket = "autofix" if "fix" in rule_type else "glossary"
                    st.session_state.rules_db[lang_key][bucket][orig] = repl
            st.success("Glossary spreadsheet imported!")
            st.rerun()
        except Exception:
            st.error("Invalid CSV glossary file. Please use a spreadsheet exported from this app.")
            
# 5. Helper: Apply Hard Regex Rules on Output
def apply_output_rules(text, combined_rules):
    fixed_count = 0
    for wrong in sorted(combined_rules.keys(), key=len, reverse=True):
        right = combined_rules[wrong]
        pattern = re.compile(r'\b' + re.escape(wrong) + r'\b', flags=re.IGNORECASE)
        if pattern.search(text):
            text = pattern.sub(right, text)
            fixed_count += 1
    return text, fixed_count

# 6. Helper: Build Translation Instructions
def build_prompt(target_lang, tone, gloss_dict, fix_dict):
    combined_for_prompt = {**gloss_dict, **fix_dict}
    return (
        f"Translate accurately into {target_lang} using a {tone} tone. "
        f"Strictly follow these terminology mappings (adapting grammatical endings naturally where needed): "
        f"{json.dumps(combined_for_prompt, ensure_ascii=False)}. "
        f"Return ONLY the translated text without extra commentary or markdown wrappers."
    )

# 9. Helper: Build Fresh .docx for PDF / Image / Pasted Text
def create_docx_from_text(translated_text):
    out_doc = docx.Document()
    for line in translated_text.split("\n"):
        if line.startswith("# "):
            out_doc.add_heading(line[2:].strip(), level=1)
        elif line.startswith("## "):
            out_doc.add_heading(line[3:].strip(), level=2)
        elif line.startswith("### "):
            out_doc.add_heading(line[4:].strip(), level=3)
        else:
            out_doc.add_paragraph(line)
    buffer = BytesIO()
    out_doc.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()

MODELS_TO_TRY = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
]

def generate_with_fallback(contents):
    last_error = None
    for model_name in MODELS_TO_TRY:
        for attempt in range(2):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                )
            except Exception as e:
                last_error = e
                err_str = str(e)
                if "503" in err_str or "UNAVAILABLE" in err_str or "429" in err_str:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise e
    raise last_error


def translate_string(text, target_lang, tone_prompt, gloss_dict, fix_dict):
    prompt = (
        f"{tone_prompt}\n"
        f"Translate ALL text inside every <bN>...</bN> tag into natural, complete {target_lang}. "
        f"Rules:\n"
        f"1. Keep proper names, patronymic suffixes ('QIZI', 'Qızı', 'OĞLU', 'Oğlu'), document IDs, VINs, and license plates in their original Latin spelling—NEVER translate 'QIZI' into 'кызы' or any other word.\n"
        f"2. If the source text contains '?' symbols where special letters failed to encode (e.g. 'n?tic?sind?' or 'inteqrasiyas?'), "
        f"reconstruct the intended words from context and translate them fully into {target_lang}.\n"
        f"3. Keep every <b0>, <b1>, etc. opening and closing tag intact.\n"
        f"Return ONLY the tagged translated text:\n\n{text}"
    )
    resp = generate_with_fallback(prompt)
    cleaned = re.sub(r"\bкызы\b", "QIZI", resp.text, flags=re.IGNORECASE)
    return apply_output_rules(cleaned, {**gloss_dict, **fix_dict})

def translate_pdf_in_place(file_bytes, target_lang, tone, gloss_dict, fix_dict):
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    total_fixed = 0
    preview_lines = []

    for page in doc:
        blocks = page.get_text("dict")["blocks"]
        raw_items = []

        for b in blocks:
            if b["type"] != 0:
                continue

            # Split any line that has wide horizontal gaps between spans (two-column table rows!)
            cell_lines = []
            for ln in b["lines"]:
                valid_spans = [s for s in ln["spans"] if s["text"].strip()]
                if not valid_spans:
                    continue
                valid_spans.sort(key=lambda s: s["bbox"][0])

                span_groups = [[valid_spans[0]]]
                for s in valid_spans[1:]:
                    prev_x1 = span_groups[-1][-1]["bbox"][2]
                    curr_x0 = s["bbox"][0]
                    if curr_x0 - prev_x1 > 35:  # Wide column gap -> separate left & right cells!
                        span_groups.append([s])
                    else:
                        span_groups[-1].append(s)

                for sg in span_groups:
                    sg_rect = pymupdf.Rect(sg[0]["bbox"])
                    for s in sg[1:]:
                        sg_rect |= pymupdf.Rect(s["bbox"])
                    cell_lines.append((sg_rect, sg))

            if not cell_lines:
                continue

            # If this block has multiple columns (different x0 positions), keep every cell independent
            min_x0 = min(r.x0 for r, _ in cell_lines)
            max_x0 = max(r.x0 for r, _ in cell_lines)
            is_multi_column_block = (max_x0 - min_x0) > 40

            groups = [[cl] for cl in cell_lines] if is_multi_column_block else [cell_lines]

            for grp in groups:
                rect = pymupdf.Rect(grp[0][0])
                for r, _ in grp[1:]:
                    rect |= r

                lines_text = []
                size_votes = Counter()
                bold_chars = 0
                total_chars = 0
                text_color = (0, 0, 0)

                for _, spans in grp:
                    line_spans = []
                    for s in spans:
                        txt = s["text"]
                        if txt.strip():
                            line_spans.append(txt)
                            n = len(txt.strip())
                            size_votes[round(s["size"], 1)] += n
                            total_chars += n
                            if s.get("flags", 0) & 16:
                                bold_chars += n
                            c = s["color"]
                            text_color = (
                                ((c >> 16) & 255) / 255.0,
                                ((c >> 8) & 255) / 255.0,
                                (c & 255) / 255.0,
                            )
                    if line_spans:
                        lines_text.append(" ".join(line_spans))

                raw_text = " ".join(lines_text).strip()
                if raw_text:
                    dominant_size = size_votes.most_common(1)[0][0] if size_votes else 10.0
                    is_bold = total_chars > 0 and (bold_chars / total_chars) > 0.5
                    raw_items.append((rect, raw_text, dominant_size, text_color, is_bold))

        if not raw_items:
            continue

        raw_items = _merge_overlapping_blocks(raw_items)

        tagged_input = "\n".join(f"<b{i}>{item[1]}</b{i}>" for i, item in enumerate(raw_items))
        translated_tagged, fixed = translate_string(
            tagged_input, target_lang, tone, gloss_dict, fix_dict
        )
        total_fixed += fixed

        matches = dict(re.findall(r"<b(\d+)>(.*?)</b\1>", translated_tagged, flags=re.DOTALL))

        replacements = []
        for idx, (rect, orig, font_size, text_color, is_bold) in enumerate(raw_items):
            t_text = matches.get(str(idx), orig).strip()
            preview_lines.append(t_text)
            replacements.append((rect, t_text, font_size, text_color, is_bold))

        for rect, _, _, _, _ in replacements:
            safe_redact = pymupdf.Rect(rect.x0 + 0.5, rect.y0 + 0.5, rect.x1 - 0.5, rect.y1 - 0.5)
            if safe_redact.width > 1 and safe_redact.height > 1:
                page.add_redact_annot(safe_redact, fill=None)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)

        for rect, translated, font_size, text_color, is_bold in replacements:
            is_multiline = rect.height > 22
            padded_rect = pymupdf.Rect(
                rect.x0,
                rect.y0 - 1,
                rect.x1 + 3,
                rect.y1 + (10 if is_multiline else 3),
            )
            font_obj = _pick_universal_font(translated, is_bold=is_bold)
            current_size = font_size

            while current_size >= 5.5:
                tw = pymupdf.TextWriter(page.rect, color=text_color)
                overflow = tw.fill_textbox(
                    padded_rect,
                    translated,
                    font=font_obj,
                    fontsize=current_size,
                )
                if not overflow:
                    tw.write_text(page)
                    break
                current_size -= 0.5
            else:
                tw = pymupdf.TextWriter(page.rect, color=text_color)
                tw.fill_textbox(padded_rect, translated, font=font_obj, fontsize=5.5)
                tw.write_text(page)

    out_bytes = doc.tobytes(garbage=3, deflate=True)
    return out_bytes, "\n\n".join(preview_lines), total_fixed

                                
def translate_string(text, target_lang, tone_prompt, gloss_dict, fix_dict):
    prompt = (
        f"{tone_prompt}\n"
        f"Translate ALL text inside every <bN>...</bN> tag into natural, complete {target_lang}.\n"
        f"Universal Rules:\n"
        f"1. Personal Names & Legal Identifiers: Never translate, localize, or switch scripts for personal names, surnames, patronymics/middle-name particles (in any language, e.g., Qızı/Oğlu, Kyzy/Uulu, Bin/Bint, Van/Von, de/da), company names, serial numbers, VINs, or document codes—keep them exactly as written in the source.\n"
        f"2. Strict Target-Language Purity: Output ONLY in {target_lang} (plus preserved proper nouns/codes). Never insert words from a third language.\n"
        f"3. Corrupted Source Characters: If the source text contains '?' symbols where special letters failed to encode, reconstruct the intended words from context and translate them completely into {target_lang}.\n"
        f"4. Tag Integrity: Keep every <b0>, <b1>, etc. opening and closing tag intact around its translated block.\n"
        f"Return ONLY the tagged translated text:\n\n{text}"
    )
    resp = generate_with_fallback(prompt)
    return apply_output_rules(resp.text, {**gloss_dict, **fix_dict})

def translate_pdf_in_place(file_bytes, target_lang, tone, gloss_dict, fix_dict):
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    total_fixed = 0
    preview_lines = []

    for page in doc:
        blocks = page.get_text("dict")["blocks"]
        raw_items = []

        for b in blocks:
            if b["type"] != 0:
                continue

            lines = [ln for ln in b["lines"] if any(s["text"].strip() for s in ln["spans"])]
            if not lines:
                continue

            has_side_by_side = False
            for i in range(len(lines)):
                for j in range(i + 1, len(lines)):
                    if abs(lines[i]["bbox"][1] - lines[j]["bbox"][1]) < 4 and abs(lines[i]["bbox"][0] - lines[j]["bbox"][0]) > 40:
                        has_side_by_side = True
                        break
                if has_side_by_side:
                    break

            groups = [[ln] for ln in lines] if has_side_by_side else [lines]

            for grp in groups:
                rect = pymupdf.Rect(grp[0]["bbox"])
                for ln in grp[1:]:
                    rect |= pymupdf.Rect(ln["bbox"])

                lines_text = []
                size_votes = Counter()
                bold_chars = 0
                total_chars = 0
                text_color = (0, 0, 0)

                for line in grp:
                    line_spans = []
                    for s in line["spans"]:
                        txt = s["text"]
                        if txt.strip():
                            line_spans.append(txt)
                            n = len(txt.strip())
                            size_votes[round(s["size"], 1)] += n
                            total_chars += n
                            if s.get("flags", 0) & 16:
                                bold_chars += n
                            c = s["color"]
                            text_color = (
                                ((c >> 16) & 255) / 255.0,
                                ((c >> 8) & 255) / 255.0,
                                (c & 255) / 255.0,
                            )
                    if line_spans:
                        lines_text.append(" ".join(line_spans))

                raw_text = " ".join(lines_text).strip()
                if raw_text:
                    dominant_size = size_votes.most_common(1)[0][0] if size_votes else 10.0
                    is_bold = total_chars > 0 and (bold_chars / total_chars) > 0.5
                    raw_items.append((rect, raw_text, dominant_size, text_color, is_bold))

        if not raw_items:
            continue

        raw_items = _merge_overlapping_blocks(raw_items)

        tagged_input = "\n".join(f"<b{i}>{item[1]}</b{i}>" for i, item in enumerate(raw_items))
        translated_tagged, fixed = translate_string(
            tagged_input, target_lang, tone, gloss_dict, fix_dict
        )
        total_fixed += fixed

        matches = dict(re.findall(r"<b(\d+)>(.*?)</b\1>", translated_tagged, flags=re.DOTALL))

        replacements = []
        for idx, (rect, orig, font_size, text_color, is_bold) in enumerate(raw_items):
            t_text = matches.get(str(idx), orig).strip()
            preview_lines.append(t_text)
            replacements.append((rect, t_text, font_size, text_color, is_bold))

        for rect, _, _, _, _ in replacements:
            safe_redact = pymupdf.Rect(rect.x0 + 0.5, rect.y0 + 0.5, rect.x1 - 0.5, rect.y1 - 0.5)
            if safe_redact.width > 1 and safe_redact.height > 1:
                page.add_redact_annot(safe_redact, fill=None)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)

        for rect, translated, font_size, text_color, is_bold in replacements:
            is_multiline = rect.height > 22
            padded_rect = pymupdf.Rect(
                rect.x0,
                rect.y0 - 1,
                rect.x1 + 3,
                rect.y1 + (10 if is_multiline else 3),
            )
            font_obj = _pick_universal_font(translated, is_bold=is_bold)
            current_size = font_size

            while current_size >= 5.5:
                tw = pymupdf.TextWriter(page.rect, color=text_color)
                overflow = tw.fill_textbox(
                    padded_rect,
                    translated,
                    font=font_obj,
                    fontsize=current_size,
                )
                if not overflow:
                    tw.write_text(page)
                    break
                current_size -= 0.5
            else:
                tw = pymupdf.TextWriter(page.rect, color=text_color)
                tw.fill_textbox(padded_rect, translated, font=font_obj, fontsize=5.5)
                tw.write_text(page)

    out_bytes = doc.tobytes(garbage=3, deflate=True)
    return out_bytes, "\n\n".join(preview_lines), total_fixed


def _pick_universal_font(text, is_bold=False):
    for ch in text:
        code = ord(ch)
        if 0x4E00 <= code <= 0x9FFF or 0x3040 <= code <= 0x30FF or 0xAC00 <= code <= 0xD7AF:
            for cjk_path in (
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            ):
                if os.path.exists(cjk_path):
                    return pymupdf.Font(fontfile=cjk_path)
            try:
                return pymupdf.Font("cjk")
            except Exception:
                break
        if 0x0600 <= code <= 0x06FF or 0x0590 <= code <= 0x05FF:
            for rtl_path in (
                "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ):
                if os.path.exists(rtl_path):
                    return pymupdf.Font(fontfile=rtl_path)

    font_paths = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        ]
        if is_bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        ]
    )
    for path in font_paths:
        if os.path.exists(path):
            return pymupdf.Font(fontfile=path)
    return pymupdf.Font("helv")



def _merge_overlapping_blocks(items):
    # Merges justified/split boxes that overlap so text never collides on top of itself
    merged = []
    for rect, text, size, color, is_bold in sorted(items, key=lambda x: (round(x[0].y0, 1), x[0].x0)):
        if merged:
            prev_rect, prev_text, prev_size, prev_color, prev_bold = merged[-1]
            # If boxes overlap vertically & horizontally (like split justified lines), merge into one box
            if prev_rect.intersects(rect) or (
                abs(prev_rect.y0 - rect.y0) < 4 and abs(rect.x0 - prev_rect.x1) < 25
            ):
                new_rect = prev_rect | rect  # Union of both rectangles
                merged[-1] = (
                    new_rect,
                    f"{prev_text} {text}".strip(),
                    max(prev_size, size),
                    prev_color,
                    prev_bold or is_bold,
                )
                continue
        merged.append((rect, text, size, color, is_bold))
    return merged

def translate_pdf_in_place(file_bytes, target_lang, tone, gloss_dict, fix_dict):
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    total_fixed = 0
    preview_lines = []

    for page in doc:
        blocks = page.get_text("dict")["blocks"]
        raw_items = []

        for b in blocks:
            if b["type"] != 0:
                continue

            rect = pymupdf.Rect(b["bbox"])
            lines_text = []
            size_votes = Counter()
            bold_chars = 0
            total_chars = 0
            text_color = (0, 0, 0)

            for line in b["lines"]:
                line_spans = []
                for s in line["spans"]:
                    txt = s["text"]
                    if txt.strip():
                        line_spans.append(txt)
                        n = len(txt.strip())
                        size_votes[round(s["size"], 1)] += n
                        total_chars += n
                        if s.get("flags", 0) & 16:
                            bold_chars += n
                        c = s["color"]
                        text_color = (
                            ((c >> 16) & 255) / 255.0,
                            ((c >> 8) & 255) / 255.0,
                            (c & 255) / 255.0,
                        )
                if line_spans:
                    lines_text.append(" ".join(line_spans))

            raw_text = " ".join(lines_text).strip()
            if raw_text:
                dominant_size = size_votes.most_common(1)[0][0] if size_votes else 10.0
                is_bold = total_chars > 0 and (bold_chars / total_chars) > 0.5
                raw_items.append((rect, raw_text, dominant_size, text_color, is_bold))

        if not raw_items:
            continue

        raw_items = _merge_overlapping_blocks(raw_items)

        tagged_input = "\n".join(f"<b{i}>{item[1]}</b{i}>" for i, item in enumerate(raw_items))
        translated_tagged, fixed = translate_string(
            tagged_input, target_lang, tone, gloss_dict, fix_dict
        )
        total_fixed += fixed

        matches = dict(re.findall(r"<b(\d+)>(.*?)</b\1>", translated_tagged, flags=re.DOTALL))

        replacements = []
        for idx, (rect, orig, font_size, text_color, is_bold) in enumerate(raw_items):
            t_text = matches.get(str(idx), orig).strip()
            preview_lines.append(t_text)
            replacements.append((rect, t_text, font_size, text_color, is_bold))

        for rect, _, _, _, _ in replacements:
            page.add_redact_annot(rect, fill=None)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
        
            # Allow right-hand breathing room up to the next block on the same row (fixes tiny labels)
def translate_pdf_in_place(file_bytes, target_lang, tone, gloss_dict, fix_dict):
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    total_fixed = 0
    preview_lines = []

    for page in doc:
        blocks = page.get_text("dict")["blocks"]
        raw_items = []

        for b in blocks:
            if b["type"] != 0:
                continue

            rect = pymupdf.Rect(b["bbox"])
            lines_text = []
            size_votes = Counter()
            bold_chars = 0
            total_chars = 0
            text_color = (0, 0, 0)

            for line in b["lines"]:
                line_spans = []
                for s in line["spans"]:
                    txt = s["text"]
                    if txt.strip():
                        line_spans.append(txt)
                        n = len(txt.strip())
                        size_votes[round(s["size"], 1)] += n
                        total_chars += n
                        if s.get("flags", 0) & 16:
                            bold_chars += n
                        c = s["color"]
                        text_color = (
                            ((c >> 16) & 255) / 255.0,
                            ((c >> 8) & 255) / 255.0,
                            (c & 255) / 255.0,
                        )
                if line_spans:
                    lines_text.append(" ".join(line_spans))

            raw_text = " ".join(lines_text).strip()
            if raw_text:
                dominant_size = size_votes.most_common(1)[0][0] if size_votes else 10.0
                is_bold = total_chars > 0 and (bold_chars / total_chars) > 0.5
                raw_items.append((rect, raw_text, dominant_size, text_color, is_bold))

        if not raw_items:
            continue

        raw_items = _merge_overlapping_blocks(raw_items)

        tagged_input = "\n".join(f"<b{i}>{item[1]}</b{i}>" for i, item in enumerate(raw_items))
        translated_tagged, fixed = translate_string(
            tagged_input, target_lang, tone, gloss_dict, fix_dict
        )
        total_fixed += fixed

        matches = dict(re.findall(r"<b(\d+)>(.*?)</b\1>", translated_tagged, flags=re.DOTALL))

        replacements = []
        for idx, (rect, orig, font_size, text_color, is_bold) in enumerate(raw_items):
            t_text = matches.get(str(idx), orig).strip()
            preview_lines.append(t_text)
            replacements.append((rect, t_text, font_size, text_color, is_bold))

        # Shrink redaction box by 0.5pt so adjacent cells/values are never clipped
        for rect, _, _, _, _ in replacements:
            safe_redact = pymupdf.Rect(rect.x0 + 0.5, rect.y0 + 0.5, rect.x1 - 0.5, rect.y1 - 0.5)
            if safe_redact.width > 1 and safe_redact.height > 1:
                page.add_redact_annot(safe_redact, fill=None)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)

        for rect, translated, font_size, text_color, is_bold in replacements:
            is_multiline = rect.height > 22
            # Keep original right edge (rect.x1) intact so text NEVER touches the QR code or right column!
            padded_rect = pymupdf.Rect(
                rect.x0,
                rect.y0 - 1,
                rect.x1 + 3,
                rect.y1 + (10 if is_multiline else 3),
            )
            font_obj = _pick_universal_font(translated, is_bold=is_bold)
            current_size = font_size

            while current_size >= 5.5:
                tw = pymupdf.TextWriter(page.rect, color=text_color)
                overflow = tw.fill_textbox(
                    padded_rect,
                    translated,
                    font=font_obj,
                    fontsize=current_size,
                )
                if not overflow:
                    tw.write_text(page)
                    break
                current_size -= 0.5
            else:
                tw = pymupdf.TextWriter(page.rect, color=text_color)
                tw.fill_textbox(padded_rect, translated, font=font_obj, fontsize=5.5)
                tw.write_text(page)

    out_bytes = doc.tobytes(garbage=3, deflate=True)
    return out_bytes, "\n\n".join(preview_lines), total_fixed


# 10. Input Area & Session Storage for Export
if "last_export" not in st.session_state:
    st.session_state.last_export = None

uploaded_file = st.file_uploader(
    "Upload document (DOCX preserves full layout; PDF, TXT also supported):",
    type=["docx", "pdf", "txt"]
)
user_text = st.text_area("Or paste text to translate:", height=150)

# 11. Translate Action (Blocks empty/whitespace-only inputs)
has_valid_input = (uploaded_file is not None) or bool(user_text and user_text.strip())

if st.button("Translate", type="primary", disabled=not has_valid_input):
    with st.spinner("Translating and preserving document layout..."):
        try:
            clean_lang_slug = re.sub(r'[^a-zA-Z0-9]+', '_', user_lang.lower()).strip('_')
            if uploaded_file is not None and uploaded_file.name.lower().endswith(".docx"):
                docx_bytes, preview_text, total_fixed = translate_docx_in_place(
                    uploaded_file.getvalue(), user_lang, domain_tone, glossary_rules, autofix_rules
                )
                output_filename = f"{os.path.splitext(uploaded_file.name)[0]}_{clean_lang_slug}.docx"
            else:
                base_prompt = (
                    f"Extract all text from this input and translate it accurately into {user_lang} "
                    f"using a {domain_tone} tone. Preserve the original structure, headings, lists, and tables "
                    f"using clean Markdown. Strictly follow these terminology mappings (adapting grammatical "
                    f"endings naturally where needed): {json.dumps({**glossary_rules, **autofix_rules}, ensure_ascii=False)}. "
                    f"Return ONLY the translated text without extra commentary."
                )
                pdf_bytes = None
                pdf_filename = None

                if uploaded_file is not None and uploaded_file.name.lower().endswith(".pdf"):
                    pdf_bytes, preview_text, total_fixed = translate_pdf_in_place(
                        uploaded_file.getvalue(),
                        user_lang,
                        base_prompt,
                        glossary_rules,
                        autofix_rules,
                    )
                    docx_bytes = create_docx_from_text(preview_text)
                    output_filename = f"translated_{clean_lang_slug}.docx"
                    pdf_filename = f"translated_{clean_lang_slug}.pdf"
                else:
                    if uploaded_file is not None:
                        if uploaded_file.name.lower().endswith(".txt"):
                            extracted = uploaded_file.getvalue().decode("utf-8", errors="ignore")
                            if not extracted.strip():
                                st.warning("The uploaded .txt file is empty.")
                                st.stop()
                            content_to_send = f"{base_prompt}\n\nText:\n{extracted}"
                        else:
                            content_to_send = [Image.open(uploaded_file), base_prompt]
                    else:
                        content_to_send = f"{base_prompt}\n\nText:\n{user_text.strip()}"

                    response = client.models.generate_content(
                        model="gemini-3.5-flash-lite",
                        contents=content_to_send,
                    )
                    preview_text, total_fixed = apply_output_rules(
                        response.text, {**glossary_rules, **autofix_rules}
                    )
                    docx_bytes = create_docx_from_text(preview_text)
                    output_filename = f"translated_{clean_lang_slug}.docx"

            if preview_text and preview_text.strip():
                st.session_state.last_export = {
                    "text": preview_text.strip(),
                    "docx_bytes": docx_bytes,
                    "docx_name": output_filename,
                    "txt_name": f"{os.path.splitext(output_filename)[0]}.txt",
                    "pdf_bytes": pdf_bytes,
                    "pdf_name": pdf_filename,
                    "fixed": total_fixed,
                    "active_rules": total_active_rules,
                    "lang": user_lang,
                }
            else:
                st.session_state.last_export = None
                st.warning("No readable text was found to translate or export.")

        except Exception as e:
            st.session_state.last_export = None
            st.error(f"Translation error: {e}")

# 12. Persistent Export Section
export_data = st.session_state.last_export
if export_data and export_data["text"].strip():
    st.subheader("Finished Result:")
    st.write(export_data["text"])
    st.success(
        f"Done! {export_data['fixed']} hard rules enforced "
        f"({export_data['active_rules']} total rules active for {export_data['lang']})."
    )

    col_e1, col_e2, col_e3, col_e4 = st.columns([2, 2, 2, 1])
    with col_e1:
        st.download_button(
            label="⬇️ Download Word (.docx)",
            data=export_data["docx_bytes"],
            file_name=export_data["docx_name"],
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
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
