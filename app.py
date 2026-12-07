import streamlit as st
from google import genai
from PIL import Image
import json
import os
import re

client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])

st.title("Highlighter & Universal Translator")

# Load saved rules by target language
if os.path.exists("rules.json"):
    with open("rules.json", "r", encoding="utf-8") as f:
        rules_db = json.load(f)
else:
    rules_db = {"Azerbaijani": {}, "Russian": {}, "English": {}}

user_lang = st.selectbox("Target language:", ["Azerbaijani", "Russian", "English"])
current_rules = rules_db.setdefault(user_lang, {})

# Train database for the selected target language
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

uploaded_file = st.file_uploader("Upload document (PDF, JPG, PNG):", type=["pdf", "jpg", "jpeg", "png"])
user_text = st.text_area("Or paste text to translate:", height=150)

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

if st.button("Translate & Fix", type="primary"):
    if uploaded_file or user_text:
        with st.spinner("Translating and applying glossary rules..."):
            try:
                final_text, total_fixed = translate_and_fix(user_lang, current_rules, user_text, uploaded_file)
                st.subheader("Finished Result:")
                st.write(final_text)
                st.success(f"{total_fixed} hard rules enforced! ({len(current_rules)} rules active for {user_lang})")
                st.download_button(
                    label="⬇️ Download Translation (.txt)",
                    data=final_text,
                    file_name=f"translated_{user_lang.lower()}.txt",
                    mime="text/plain"
                )
            except Exception as e:
                st.error(f"Translation error: {e}")
    else:
        st.warning("Please upload a file or paste some text first.")
