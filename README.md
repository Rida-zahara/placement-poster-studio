# Placement Poster Studio

Paste student details from a chat or email, pick a template, and generate print-ready posters.

## Features
- Template library: upload a background, drag sliders, and see a live preview.
- Message reading: rule-based parser for `Key: value` lines, plus optional AI extraction for messy text.
- Review table: fix any field before generating.
- Photo matching by filename, or by upload order.
- QR codes: each poster can carry a QR code linking to the student's LinkedIn or portfolio.
- Background removal: optional cut-out photos (rembg).
- Batch export: individual PNGs (300 DPI) or one ZIP.

## Run locally
```bash
pip install -r requirements.txt
# optional: background removal
pip install -r requirements-optional.txt
# optional: AI message reading
export ANTHROPIC_API_KEY=sk-ant-...      # Windows: set ANTHROPIC_API_KEY=...
streamlit run app.py
```

## Run with Docker
```bash
docker build -t poster-studio .
docker run -p 8501:8501 -e ANTHROPIC_API_KEY=sk-ant-... poster-studio
```
Open http://localhost:8501. To keep templates between container restarts, mount the folder:
`-v $(pwd)/templates:/app/templates`

## Deploy on Streamlit Community Cloud
1. Push this folder to a GitHub repository.
2. At share.streamlit.io, create a new app pointing to `app.py`.
3. In the app's Settings → Secrets, add `ANTHROPIC_API_KEY = "sk-ant-..."`.
4. Add `rembg[cpu]` to requirements.txt if you want background removal.

Note: Community Cloud storage is temporary, so templates saved there can be lost on restart.
For permanent templates, use the Docker deployment on an internal server with a mounted volume.

## Message format
Students are separated by a blank line or `---`. Each line is `Key: value`:
```
Name: Anjali Menon
Qualification: B.Tech Computer Science
Course: Full Stack Development
Batch: 2022-2026
Link: https://linkedin.com/in/anjali-menon
```
Accepted keys include Qual, Branch, Year, LinkedIn and Portfolio. With AI reading enabled, any free-form message works.
