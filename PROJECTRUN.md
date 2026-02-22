# How to Run — Smart AI Chatbot

Follow these steps **in order**. Every step is required.

---

## Prerequisites

Install these tools before you begin:

| Tool | Download | Purpose |
|---|---|---|
| Python 3.12+ | https://www.python.org/downloads/ | Backend |
| Node.js 22+ | https://nodejs.org/ | Frontend |
| Docker Desktop | https://www.docker.com/products/docker-desktop/ | PostgreSQL, Qdrant, Redis |
| Git | https://git-scm.com/ | Version control |

---

## Step 1 — Open the Project Folder

Open a terminal (PowerShell on Windows) and navigate to the project root:

```powershell
cd "d:\Projects\Smart Ai Chatbot"
```

---

## Step 2 — Start the Databases (Docker)

This starts PostgreSQL, Qdrant (vector DB), and Redis using Docker.  
Make sure **Docker Desktop is running** before this step.

```powershell
docker compose up postgres qdrant redis -d
```

Wait about 15 seconds for all three to be healthy.  
You can verify they are running with:

```powershell
docker compose ps
```

All three should show status **healthy** or **running**.

---

## Step 3 — Set Up the Backend

### 3a — Open a new terminal and go to the backend folder

```powershell
cd "d:\Projects\Smart Ai Chatbot\backend"
```

### 3b — Create a Python virtual environment

```powershell
python -m venv .venv
```

### 3c — Activate the virtual environment

```powershell
.venv\Scripts\activate
```

You should see `(.venv)` appear at the start of your terminal prompt.

### 3d — Install Python dependencies

```powershell
pip install -r requirements.txt
```

This will take 2–5 minutes the first time.

### 3e — Install Playwright browser (for URL scraping)

```powershell
playwright install chromium
```

### 3f — Create the environment file

```powershell
copy .env.example .env
```

### 3g — Open `.env` and add your OpenAI API key

Open `backend\.env` in any text editor (Notepad, VS Code, etc.) and set:

```
OPENAI_API_KEY=sk-...your-actual-key-here...
```

> Get your key from: https://platform.openai.com/api-keys

Leave all other values as they are for local development.

### 3h — Start the FastAPI backend server

```powershell
uvicorn app.main:app --reload --port 8000
```

You should see:

```
INFO:     Started server process
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     PostgreSQL tables ready.
INFO:     Qdrant connected
```

**Keep this terminal open.** The backend is now running at http://localhost:8000

---

## Step 4 — Set Up the Frontend

### 4a — Open a NEW terminal (keep the backend terminal running)

```powershell
cd "d:\Projects\Smart Ai Chatbot\frontend"
```

### 4b — Install Node.js dependencies

```powershell
npm install
```

This will take 1–3 minutes the first time.

### 4c — Create the environment file

```powershell
copy .env.local.example .env.local
```

The default value `http://localhost:8000` is correct for local development.  
No changes needed.

### 4d — Start the Next.js frontend

```powershell
npm run dev
```

You should see:

```
▲ Next.js 15.x
- Local:   http://localhost:3000
- Ready in Xms
```

**Keep this terminal open.** The frontend is now running at http://localhost:3000

---

## Step 5 — Open the App

Open your browser and go to:

```
http://localhost:3000
```

You should see the Smart AI Chatbot upload page.

---

## Step 6 — Use the App

### Upload a PDF

1. On the home page, the **PDF** tab is selected by default
2. Drag and drop a PDF file, or click to browse
3. Wait for the green "Ready! Redirecting…" message
4. You will be automatically taken to the chat page

### Upload a URL

1. Click the **URL** tab
2. Paste any public webpage URL (e.g. `https://en.wikipedia.org/wiki/Artificial_intelligence`)
3. Optionally enter a display name
4. Click **Scrape & Create Chatbot**
5. Wait for processing to complete (10–30 seconds)

### Paste Raw Text

1. Click the **TEXT** tab
2. Enter a name for your source
3. Paste your text (minimum 50 characters)
4. Click **Create Chatbot from Text**

### Chat

- Type your question in the input box at the bottom
- Press **Enter** to send (Shift+Enter for new line)
- The answer streams in real time
- Click **"X sources retrieved"** under any answer to see which document chunks were used

---

## Verify Everything is Working

| Service | URL | Expected |
|---|---|---|
| Frontend | http://localhost:3000 | Upload page loads |
| Backend API Docs | http://localhost:8000/docs | Swagger UI loads |
| Backend Health | http://localhost:8000/health | `{"status":"ok"}` |
| Qdrant Dashboard | http://localhost:6333/dashboard | Qdrant UI loads |

---

## Run the Tests

Open a new terminal in the backend folder with the virtual environment active:

```powershell
cd "d:\Projects\Smart Ai Chatbot\backend"
.venv\Scripts\activate
pytest tests/ -v
```

You should see all tests pass, especially the **isolation tests** in `test_isolation.py`.

---

## Stop Everything

To stop the servers, press **Ctrl + C** in each terminal running the backend and frontend.

To stop the Docker databases:

```powershell
cd "d:\Projects\Smart Ai Chatbot"
docker compose down
```

To stop and delete all data (full reset):

```powershell
docker compose down -v
```

---

## Common Problems & Fixes

### "OPENAI_API_KEY not set" or 401 error
→ Open `backend\.env` and make sure `OPENAI_API_KEY=sk-...` is set correctly.

### "Connection refused" on port 5432 / 6333 / 6379
→ Docker Desktop is not running, or the containers are not started.  
→ Run `docker compose up postgres qdrant redis -d` again.

### "Module not found" in Python
→ Make sure the virtual environment is activated (you should see `(.venv)` in your prompt).  
→ Re-run `pip install -r requirements.txt`.

### Frontend shows blank page or API errors
→ Make sure the backend is running on port 8000.  
→ Check `frontend\.env.local` has `NEXT_PUBLIC_API_URL=http://localhost:8000`.

### PDF ingestion stuck on "processing"
→ The PyMuPDF / pdfplumber libraries may not have installed correctly.  
→ Run `pip install PyMuPDF pdfplumber --force-reinstall`.

### URL scraping fails
→ Run `playwright install chromium` in the backend folder with the venv active.

---

## Quick Reference (All Commands Together)

```powershell
# Terminal 1 — Databases
cd "d:\Projects\Smart Ai Chatbot"
docker compose up postgres qdrant redis -d

# Terminal 2 — Backend
cd "d:\Projects\Smart Ai Chatbot\backend"
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8000

# Terminal 3 — Frontend
cd "d:\Projects\Smart Ai Chatbot\frontend"
npm run dev

# Browser
# → http://localhost:3000
```
