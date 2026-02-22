import streamlit as st
from youtube_transcript_api import YouTubeTranscriptApi
from groq import Groq
import re, os, io, time
from datetime import datetime

st.set_page_config(page_title="StudyForge", page_icon="🎓", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Syne:wght@700;800&family=DM+Sans:wght@300;400;500&display=swap');

html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
.stApp { background: #f5f3ee; }
#MainMenu, footer, header { visibility: hidden; }

.hero {
    background: linear-gradient(135deg, #0a0a0f, #1a1a2e);
    border-radius: 20px; padding: 44px 40px; text-align: center; margin-bottom: 32px;
}
.hero h1 {
    font-family: 'Syne', sans-serif; font-size: 44px; font-weight: 800;
    color: white; letter-spacing: -2px; margin: 0; line-height: 1;
}
.hero h1 em { color: #e85a2a; font-style: italic; }
.hero p { color: rgba(255,255,255,0.55); font-size: 15px; margin: 12px 0 0; }

.stTabs [data-baseweb="tab-list"] {
    background: #ede9e0; border-radius: 12px; padding: 4px; gap: 4px;
}
.stTabs [data-baseweb="tab"] {
    border-radius: 9px; font-family: 'DM Sans', sans-serif;
    font-weight: 500; color: #8a8580; background: transparent;
}
.stTabs [aria-selected="true"] {
    background: white !important; color: #0a0a0f !important;
    box-shadow: 0 1px 4px rgba(10,10,15,0.08);
}

.stButton > button {
    background: #0a0a0f !important; color: white !important;
    border: none !important; border-radius: 10px !important;
    font-family: 'Syne', sans-serif !important; font-weight: 700 !important;
    width: 100%;
}
.stButton > button:hover { background: #e85a2a !important; }

[data-testid="stSidebar"] { background: #0a0a0f !important; }
[data-testid="stSidebar"] * { color: rgba(255,255,255,0.85) !important; }
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3 { color: white !important; font-family: 'Syne', sans-serif !important; }
[data-testid="stSidebar"] .stTextInput input {
    background: rgba(255,255,255,0.08) !important;
    border: 1px solid rgba(255,255,255,0.15) !important;
    color: white !important; border-radius: 8px !important;
}
</style>
""", unsafe_allow_html=True)

# ── Session state ─────────────────────────────────────────────
for key, val in [('subjects', {}), ('results', None), ('transcript', None)]:
    if key not in st.session_state:
        st.session_state[key] = val

# ── Helpers ───────────────────────────────────────────────────
def extract_video_id(url):
    for p in [r'(?:v=|/)([0-9A-Za-z_-]{11})', r'youtu\.be/([0-9A-Za-z_-]{11})']:
        m = re.search(p, url)
        if m: return m.group(1)
    return None

def get_transcript(video_id):
    try:
        data = YouTubeTranscriptApi.get_transcript(video_id)
        text = ' '.join([t['text'] for t in data])
        if len(text.split()) > 50: return text
    except: pass
    try:
        for t in YouTubeTranscriptApi.list_transcripts(video_id):
            data = t.fetch()
            text = ' '.join([x['text'] for x in data])
            if len(text.split()) > 50: return text
    except: pass
    return None

def extract_pptx(file):
    from pptx import Presentation
    prs = Presentation(io.BytesIO(file.read()))
    parts = []
    for slide in prs.slides:
        texts = [s.text.strip() for s in slide.shapes if hasattr(s, 'text') and s.text.strip()]
        if texts: parts.append(' '.join(texts))
    return '\n\n'.join(parts)

def call_groq(prompt, content, api_key, max_words=4000):
    client = Groq(api_key=api_key)
    words = content.split()
    trimmed = ' '.join(words[:max_words])
    for attempt in range(3):
        try:
            res = client.chat.completions.create(
                model='llama-3.1-8b-instant',
                messages=[
                    {'role': 'system', 'content': 'You are an expert academic study assistant. Generate thorough, well-structured study materials using markdown.'},
                    {'role': 'user', 'content': f'{prompt}\n\n---CONTENT---\n{trimmed}'}
                ],
                max_tokens=2500,
                temperature=0.3
            )
            return res.choices[0].message.content
        except Exception as e:
            err = str(e)
            if '429' in err or '413' in err:
                wait = 30 if attempt == 0 else 60
                time.sleep(wait)
            else:
                raise e
    return 'Could not generate — rate limit. Try again in a minute.'

def condense_transcript(transcript, api_key):
    words = transcript.split()
    if len(words) <= 4000:
        return transcript
    # Split into chunks and summarise each
    chunks = []
    chunk_size = 3500
    for i in range(0, len(words), chunk_size):
        chunks.append(' '.join(words[i:i+chunk_size]))

    summaries = []
    for i, chunk in enumerate(chunks):
        st.caption(f'Condensing long content — part {i+1} of {len(chunks)}...')
        summary = call_groq(
            'Summarise this section of a lecture in detail, preserving all key concepts, terms, and examples.',
            chunk, api_key, max_words=3500
        )
        summaries.append(summary)
    return '\n\n'.join(summaries)

PROMPTS = {
    'notes':      'Write a 4-5 sentence SUMMARY then DETAILED NOTES with ## headers and bullet points covering every key concept. Start with ## Summary then ## Detailed Notes',
    'terms':      'Extract 12-15 key terms.\n**[Term]**\n[Definition in 2-3 sentences]\n---\nStart with ## Key Terms & Definitions',
    'flashcards': 'Create 18 flashcards.\n**Q:** [question]\n**A:** [answer in 1-3 sentences]\n---\nStart with ## Flashcards',
    'quiz':       'Create 10 multiple choice questions. Wrong answers must be plausible.\n**Question N: [question]**\nA) ... B) ... C) ... D) ...\nCorrect: [letter] — [explanation]\n---\n3 easy, 4 medium, 3 hard. Start with ## Quiz',
    'timeline':   'Map content as a topic timeline.\n**[Topic]**\nCovered: [2-3 sentences]\nLink to next: [1 sentence]\n---\nStart with ## Topic Timeline',
    'tips':       'Give 6 study tips specific to this content.\n**Tip N: [title]** — [2-3 sentences]\n---\n### What to prioritise\n[Top 3 things with reasons]\nStart with ## Study Tips'
}

# ── Sidebar ───────────────────────────────────────────────────
with st.sidebar:
    st.markdown('# 🎓 StudyForge')
    st.markdown('---')

    st.markdown('### ⚙️ API Key')
    api_key = st.text_input('Groq API Key', type='password',
                             placeholder='gsk_...',
                             help='Free at console.groq.com — just needs email signup')
    if api_key:
        st.success('Key saved ✓')

    st.markdown('---')
    st.markdown('### 📁 Subject Folders')

    col1, col2 = st.columns([3, 1])
    with col1:
        new_subject = st.text_input('', placeholder='e.g. Biology, Maths...', label_visibility='collapsed')
    with col2:
        if st.button('＋', use_container_width=True) and new_subject.strip():
            name = new_subject.strip()
            if name not in st.session_state.subjects:
                st.session_state.subjects[name] = []
            st.rerun()

    st.markdown('---')
    if st.session_state.subjects:
        for subject, items in st.session_state.subjects.items():
            st.markdown(f"**📚 {subject}** — {len(items)} lecture{'s' if len(items)!=1 else ''}")
            for i, item in enumerate(items):
                if st.button(f"  📄 {item['title']}", key=f'load_{subject}_{i}', use_container_width=True):
                    st.session_state.results = item['results']
                    st.session_state.transcript = item['transcript']
                    st.rerun()
    else:
        st.caption('No folders yet — create one above')

# ── Main ──────────────────────────────────────────────────────
st.markdown("""
<div class='hero'>
    <h1>Stop watching. <em>Start studying.</em></h1>
    <p>Turn any lecture into notes, flashcards, a quiz and more — free for everyone</p>
</div>
""", unsafe_allow_html=True)

tab_yt, tab_text, tab_pptx = st.tabs(['▶  YouTube URL', '✏️  Paste Text / Transcript', '📊  Upload PowerPoint'])

with tab_yt:
    url = st.text_input('', placeholder='https://youtube.com/watch?v=...', label_visibility='collapsed')
    st.caption('Works on any video with captions. No captions? Use the Paste Text tab.')

with tab_text:
    pasted = st.text_area('', placeholder='Paste anything here — transcript, notes, article, any length.\n\nTo get a YouTube transcript:\n1. Click ... under the video → Show transcript\n2. Toggle timestamps off\n3. Select all → Copy → Paste here',
                          height=200, label_visibility='collapsed')

with tab_pptx:
    uploaded = st.file_uploader('', type=['pptx'], label_visibility='collapsed')
    if uploaded:
        st.success(f'✓ {uploaded.name} ready')

st.markdown('')
col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    generate = st.button('🚀  Generate Study Materials', use_container_width=True)

# ── Generate ──────────────────────────────────────────────────
if generate:
    if not api_key:
        st.error('Enter your Groq API key in the sidebar first. Free at console.groq.com')
        st.stop()

    transcript = None

    with st.status('Getting content...', expanded=True) as status:
        if uploaded:
            st.write('Reading PowerPoint...')
            try:
                uploaded.seek(0)
                transcript = extract_pptx(uploaded)
                if not transcript: raise Exception('empty')
            except:
                status.update(label='Error', state='error')
                st.error('Could not read that file — make sure it is a .pptx file.')
                st.stop()

        elif pasted and len(pasted.strip()) > 50:
            transcript = pasted.strip()
            st.write(f'Using pasted text — {len(transcript.split()):,} words')

        elif url and url.strip():
            vid = extract_video_id(url.strip())
            if not vid:
                status.update(label='Error', state='error')
                st.error('Invalid YouTube URL.')
                st.stop()
            st.write('Fetching captions from YouTube...')
            transcript = get_transcript(vid)
            if not transcript:
                status.update(label='No captions found', state='error')
                st.warning('''
**This video has no captions.** Get the transcript manually in 30 seconds:
1. Open the video on YouTube
2. Click **...** below the video → **Show transcript**
3. Click the three dots in transcript panel → **Toggle timestamps** off
4. Select all → Copy → paste into the **Paste Text** tab
                ''')
                st.stop()

        else:
            status.update(label='Error', state='error')
            st.error('Please provide a YouTube URL, paste some text, or upload a PowerPoint.')
            st.stop()

        word_count = len(transcript.split())
        st.write(f'Got {word_count:,} words. Condensing if needed...')
        effective = condense_transcript(transcript, api_key)

        sections = [
            ('notes',      '📝 Notes & Summary'),
            ('terms',      '📖 Key Terms'),
            ('flashcards', '🃏 Flashcards'),
            ('quiz',       '✅ Quiz'),
            ('timeline',   '⏱️ Timeline'),
            ('tips',       '💡 Study Tips'),
        ]

        results = {}
        for i, (key, label) in enumerate(sections):
            st.write(f'Generating {label}... ({i+1}/6)')
            results[key] = call_groq(PROMPTS[key], effective, api_key)

        status.update(label='Done! ✅', state='complete', expanded=False)

    st.session_state.results = results
    st.session_state.transcript = transcript
    st.rerun()

# ── Results ───────────────────────────────────────────────────
if st.session_state.results:
    results = st.session_state.results
    st.markdown('---')
    st.markdown("## Your Study Materials")

    # Save to folder
    if st.session_state.subjects:
        c1, c2, c3 = st.columns([3, 2, 1])
        with c1:
            save_title = st.text_input('Lecture title', placeholder='e.g. Week 3 — Cell Biology')
        with c2:
            save_to = st.selectbox('Save to folder', list(st.session_state.subjects.keys()))
        with c3:
            st.markdown('<div style="height:28px"></div>', unsafe_allow_html=True)
            if st.button('💾 Save'):
                if save_title.strip():
                    st.session_state.subjects[save_to].append({
                        'title': save_title.strip(),
                        'results': results,
                        'transcript': st.session_state.transcript,
                        'saved': datetime.now().strftime('%d %b %Y')
                    })
                    st.success(f"Saved to {save_to} ✓")
                    st.rerun()
    else:
        st.info('💡 Create a subject folder in the sidebar to save these materials')

    st.markdown('')

    t1, t2, t3, t4, t5, t6 = st.tabs(['📝 Notes', '📖 Key Terms', '🃏 Flashcards', '✅ Quiz', '⏱️ Timeline', '💡 Study Tips'])
    with t1: st.markdown(results.get('notes', ''))
    with t2: st.markdown(results.get('terms', ''))
    with t3: st.markdown(results.get('flashcards', ''))
    with t4: st.markdown(results.get('quiz', ''))
    with t5: st.markdown(results.get('timeline', ''))
    with t6: st.markdown(results.get('tips', ''))
