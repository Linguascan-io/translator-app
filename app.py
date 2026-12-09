import streamlit as st
from google import genai
from PIL import Image
import docx
from io import BytesIO
import json
import os
import re

# 1. Page Config & Title
st.set_page_config(page_title="Universal Glossary Translator", page_icon="🌐", layout="centered")
st.title("🌐 Universal Glossary & Document Translator")
st.caption("Layout-preserving document translation with strict custom terminology enforcement.")

# 2. Connect AI API
client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])

# 3. Initialize Per-User Glossary in Session State (Prevents multi-user collisions)
if "rules_db" not in st.session_state:
    if os.path.exists("rules.json"):
        with open("rules.json", "r", encoding="utf-8") as f:
            st.session_state.rules_db = json.load(f)
    else:
        st.session_state.rules_db = {"Azerbaijani": {}, "Russian": {}, "English": {}}

user_lang = st.selectbox("Target language:", ["Azerbaijani", "Russian", "English"])
current_rules = st.session_state.rules_db.setdefault(user_lang, {})

# 4. Glossary Manager (Add, Delete, Export, Import)
with st.expander(f"📚 Manage Glossary for {user_lang} ({len(current_rules)} rules)"):
    col1, col2 = st.columns(2)
    with col1:
        wrong_word = st.text_input("Source term / AI mistake:")
    with col2:
        right_word = st.text_input("Approved replacement:")

    if st.button("➕ Add Rule"):
        if wrong_word.strip() and right_word.strip():
            current_rules[wrong_word.strip()] = right_word.strip()
            st.success(f"Added: '{wrong_word.strip()}' → '{right_word.strip()}'")
            st.rerun()

    # Display & Delete existing rules
    if current_rules:
        st.divider()
        st.write("**Active Rules:**")
        for term, replacement in list(current_rules.items()):
            r_col1, r_col2 = st.columns([4, 1])
            r_col1.write(f"`{term}` → **{replacement}**")
            if r_col2.button("🗑️", key=f"del_{user_lang}_{term}"):
                del current_rules[term]
                st.rerun()

    # Export / Import Glossary Backup (So users keep their glossaries forever)
    st.divider()
    g_col1, g_col2 = st.columns(2)
    with g_col1:
        st.download_button(
            label="⬇️ Export Glossary (.json)",
            data=json.dumps(st.session_state.rules_db, ensure_ascii=False, indent=4),
            file_name="my_translator_glossary.json",
            mime="application/json"
        )
    with g_col2:
        uploaded_glossary = st.file_uploader("⬆️ Import Glossary (.json)", type=["json"], label_visibility="collapsed")
        if uploaded_glossary is not None:
            try:
                loaded_data = json.load(uploaded_glossary)
                if isinstance(loaded_data, dict):
                    st.session_state.rules_db = loaded_data
                    st.success("Glossary imported!")
                    st.rerun()
            except Exception:
                st.error("Invalid glossary JSON file.")

# 5. Helper: Apply Hard Regex Glossary Rules
def apply_glossary_rules(text, rules):
    fixed_count = 0
    for wrong in sorted(rules.keys(), key=len, reverse=True):
        right = rules[wrong]
        pattern = re.compile(r'\b' + re.escape(wrong) + r'\b', flags=re.IGNORECASE)
        if pattern.search(text):
            text = pattern.sub(right, text)
            fixed_count += 1
    return text, fixed_count

# 6. Helper: Translate a Single Text String via Gemini
def translate_string(text, target_lang, rules):
    if not text.strip():
        return text, 0
    prompt = f"""
    Translate the following text accurately into {target_lang}.
    Strictly follow these terminology rules (adapting grammatical endings naturally where needed): {json.dumps(rules, ensure_ascii=False)}
    Return ONLY the translated text without extra commentary or markdown wrappers.
    
    Text:
    {text}
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt
    )
    return apply_glossary_rules(response.text.strip(), rules)

# 7. Helper: In-Place .docx Layout-Preserving Translator
def translate_docx_in_place(file_bytes, target_lang, rules):
    doc = docx.Document(BytesIO(file_bytes))
    total_fixed = 0
    preview_lines = []

    # Translate all main body paragraphs in-place (preserving fonts & alignment)
    for p in doc.paragraphs:
        if p.text.strip():
            translated, fixed = translate_string(p.text, target_lang, rules)
            total_fixed += fixed
            preview_lines.append(translated)
            if p.runs:
                p.runs[0].text = translated
                for r in p.runs[1:]:
                    r.text = ""
            else:
                p.text = translated

    # Translate all tables in-place (preserving cell borders, widths & structure)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    if p.text.strip():
                        translated, fixed = translate_string(p.text, target_lang, rules)
                        total_fixed += fixed
                        preview_lines.append(translated)
                        if p.runs:
                            p.runs[0].text = translated
                            for r in p.runs[1:]:
                                r.text = ""
                        else:
                            p.text = translated

    out_buffer = BytesIO()
    doc.save(out_buffer)
    out_buffer.seek(0)
    return out_buffer.getvalue(), "\n\n".join(preview_lines), total_fixed

# 8. Helper: Build Fresh .docx for PDF / Image / Pasted Text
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

# 9. Input Area
uploaded_file = st.file_uploader(
    "Upload document (DOCX preserves full layout; PDF, TXT, JPG, PNG also supported):",
    type=["docx", "pdf", "txt", "jpg", "jpeg", "png"]
)
user_text = st.text_area("Or paste text to translate:", height=150)

# 10. Translate Action
if st.button("Translate", type="primary"):
    if uploaded_file or user_text:
        with st.spinner("Translating and preserving document layout..."):
            try:
                # Case A: .docx file -> True In-Place Layout Preservation
                if uploaded_file is not None and uploaded_file.name.lower().endswith(".docx"):
                    docx_bytes, preview_text, total_fixed = translate_docx_in_place(
                        uploaded_file.getvalue(), user_lang, current_rules
                    )
                    output_filename = f"{os.path.splitext(uploaded_file.name)[0]}_{user_lang.lower()}.docx"
                # Case B: PDF, Image, TXT, or Pasted Text
                else:
                    prompt = f"""
                    Extract all text from this input and translate it accurately into {target_lang}.
                    Preserve the original structure, headings, lists, and tables using clean Markdown.
                    Strictly follow these terminology rules (adapting grammatical endings naturally where needed): {json.dumps(current_rules, ensure_ascii=False)}
                    Return ONLY the translated text without extra commentary.
                    """
                    if uploaded_file is not None:
                        if uploaded_file.type == "application/pdf":
                            content_to_send = [genai.types.Part.from_bytes(data=uploaded_file.getvalue(), mime_type="application/pdf"), prompt]
                        elif uploaded_file.name.lower().endswith(".txt"):
                            extracted = uploaded_file.getvalue().decode("utf-8", errors="ignore")
                            content_to_send = f"{prompt}\n\nText:\n{extracted}"
                        else:
                            content_to_send = [Image.open(uploaded_file), prompt]
                    else:
                        content_to_send = f"{prompt}\n\nText:\n{user_text}"

                    response = client.models.generate_content(
                        model="gemini-3.5-flash-lite",
                        contents=content_to_send
                    )
                    preview_text, total_fixed = apply_glossary_rules(response.text, current_rules)
                    docx_bytes = create_docx_from_text(preview_text)
                    output_filename = f"translated_{user_lang.lower()}.docx"

                st.subheader("Finished Result:")
                st.write(preview_text)
                st.success(f"Done! {total_fixed} glossary rules enforced ({len(current_rules)} active for {user_lang}).")

                col_dl1, col_dl2 = st.columns(2)
                with col_dl1:
                    st.download_button(
                        label="⬇️ Download Word (.docx)",
                        data=docx_bytes,
                        file_name=output_filename,
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    )
                with col_dl2:
                    st.download_button(
                        label="⬇️ Download Text (.txt)",
                        data=preview_text,
                        file_name=f"translated_{user_lang.lower()}.txt",
                        mime="text/plain"
                    )
            except Exception as e:
                st.error(f"Translation error: {e}")
    else:
        st.warning("Please upload a file or paste some text first.")
