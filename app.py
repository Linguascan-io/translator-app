import streamlit as st
from google import genai
from PIL import Image
import docx
from io import BytesIO
import json
import os
import re

# 1. Connect AI API
client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])

st.title("Highlighter & Universal Translator")

# 2. Load saved rules by target language
if os.path.exists("rules.json"):
    with open("rules.json", "r", encoding="utf-8") as f:
        rules_db = json.load(f)
else:
    rules_db = {"Azerbaijani": {}, "Russian": {}, "English": {}}

user_lang = st.selectbox("Target language:", ["Azerbaijani", "Russian", "English"])
current_rules = rules_db.setdefault(user_lang, {})

# 3. Train your database for the selected target language
with st.expander(f"➕ Manage Glossary Rules for {user_lang} ({len(current_rules)} saved)"):
    col1, col2 = st.columns(2)
    with col1:
        wrong_word = st.text_input("AI mistake / source term:")
    with col2:
        right_word = st.text_input("Correct replacement:")

    if st.button("Save Rule"):
        if wrong_word and right_word:
            current_rules[wrong_word.strip()] = right_word.strip()
            with open("rules.json", "w", encoding="utf-8") as f:
                json.dump(rules_db, f, ensure_ascii=False, indent=4)
            st.success(f"Saved for {user_lang}: '{wrong_word}' -> '{right_word}'")

    if current_rules:
        st.json(current_rules)

# 4. Upload a File OR Paste Text
uploaded_file = st.file_uploader(
    "Upload document (PDF, DOCX, TXT, JPG, PNG):",
    type=["pdf", "docx", "txt", "jpg", "jpeg", "png"]
)
user_text = st.text_area("Or paste text to translate:", height=150)

# Helper: Build a clean downloadable .docx file in memory
def create_docx_bytes(translated_text):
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

# 5. Translate & Apply Rules
def translate_and_fix(target_lang, rules, text=None, file=None):
    prompt = f"""
    Extract all text from this input and translate it accurately into {target_lang}.
    Preserve the original structure, headings, lists, and tables using clean Markdown.
    Strictly follow these terminology rules (adapting grammatical endings naturally where needed): {json.dumps(rules, ensure_ascii=False)}
    Return ONLY the translated text without extra commentary.
    """

    if file is not None:
        if file.type == "application/pdf":
            content_to_send = [genai.types.Part.from_bytes(data=file.getvalue(), mime_type="application/pdf"), prompt]
        elif file.name.lower().endswith(".docx"):
            doc = docx.Document(file)
            extracted = "\n".join([p.text for p in doc.paragraphs if p.text.strip()])
            for table in doc.tables:
                for row in table.rows:
                    extracted += "\n" + " | ".join([cell.text.strip() for cell in row.cells])
            content_to_send = f"{prompt}\n\nDocument Text:\n{extracted}"
        elif file.name.lower().endswith(".txt"):
            extracted = file.getvalue().decode("utf-8", errors="ignore")
            content_to_send = f"{prompt}\n\nText:\n{extracted}"
        else:
            content_to_send = [Image.open(file), prompt]
    else:
        content_to_send = f"{prompt}\n\nText:\n{text}"

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=content_to_send
    )
    result = response.text

    # Safe whole-word regex replacement (longest phrases first)
    fixed_count = 0
    for wrong in sorted(rules.keys(), key=len, reverse=True):
        right = rules[wrong]
        pattern = re.compile(r'\b' + re.escape(wrong) + r'\b', flags=re.IGNORECASE)
        if pattern.search(result):
            result = pattern.sub(right, result)
            fixed_count += 1

    return result, fixed_count

# 6. Run Button
if st.button("Translate", type="primary"):
    if uploaded_file or user_text:
        with st.spinner("Translating and applying glossary rules..."):
            try:
                final_text, total_fixed = translate_and_fix(user_lang, current_rules, user_text, uploaded_file)
                st.subheader("Finished Result:")
                st.write(final_text)
                st.success(f"{total_fixed} hard rules enforced! ({len(current_rules)} rules active for {user_lang})")

                col_dl1, col_dl2 = st.columns(2)
                with col_dl1:
                    st.download_button(
                        label="⬇️ Download Word (.docx)",
                        data=create_docx_bytes(final_text),
                        file_name=f"translated_{user_lang.lower()}.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    )
                with col_dl2:
                    st.download_button(
                        label="⬇️ Download Text (.txt)",
                        data=final_text,
                        file_name=f"translated_{user_lang.lower()}.txt",
                        mime="text/plain"
                    )
            except Exception as e:
                st.error(f"Translation error: {e}")
    else:
        st.warning("Please upload a file or paste some text first.")
