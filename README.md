# QuickNote v2 🎙️🍔

A modern, voice-powered food ordering application. Speak your order naturally, and QuickNote transcribes the audio, extracts items and quantities using an LLM, fuzzy-matches them to a menu, and presents an editable order sheet with automatic price calculation.

---

## Architecture Overview

```
┌────────────────────────────────────────────────────────┐
│                   React 19 Frontend                    │
│   (Vite + Tailwind CSS v4 + Browser MediaRecorder API) │
└───────────────────────────┬────────────────────────────┘
                            │  HTTP / JSON
                            ▼
┌────────────────────────────────────────────────────────┐
│                   FastAPI Backend                      │
│                                                        │
│  1. Gemini Multimodal  → Audio STT + Item JSON (1 call)│
│  2. thefuzz            → Fuzzy-match to menu.json      │
│  3. SQLite Orders      → History & frequently ordered   │
└────────────────────────────────────────────────────────┘
```

### Key Upgrades from v1

| Feature | v1 (Old) | v2 (New) |
|---|---|---|
| **Frontend** | Streamlit (Python) | React 19 + Vite + Tailwind CSS v4 |
| **Audio Input** | `st.audio_input` | Native Browser MediaRecorder API |
| **STT & Extraction** | Local Whisper + Local Ollama | **Gemini Multimodal Audio (`gemini-3.5-flash-lite`)** (single round-trip) |
| **Data Processing** | Pandas DataFrames | Plain Python dicts/lists + Pydantic models |
| **Menu Matching** | `fuzzywuzzy` | `thefuzz` (maintained fork) |
| **Menu Source** | Hardcoded in Python script | `menu.json` served via REST API |
| **Tunneling** | Hardcoded ngrok URL | Vite dev-server reverse proxy (`/api` → `:8000`) |
| **Design** | Basic Streamlit controls | Custom responsive UI with warm culinary theme |

---

## Project Structure

```
quicknote-rev/
├── backend/
│   ├── main.py              # FastAPI application & route handlers
│   ├── menu.json            # Canonical menu items & prices
│   ├── models.py            # Pydantic request/response schemas
│   ├── requirements.txt     # Python dependencies (lightweight, no torch/whisper)
│   ├── .env.example         # Groq API configuration template
│   └── services/
│       ├── __init__.py
│       ├── transcription.py # Groq Whisper STT service (whisper-large-v3-turbo)
│       ├── extraction.py    # Groq LLM extraction service (llama-3.1-8b)
│       └── matching.py      # Fuzzy menu-matching logic
├── frontend/
│   ├── package.json
│   ├── vite.config.js       # Vite config with API proxy
│   ├── index.html
│   ├── src/
│   │   ├── main.jsx         # React root
│   │   ├── App.jsx          # Main application layout & state
│   │   ├── index.css        # Tailwind styles & animations
│   │   ├── components/
│   │   │   ├── AudioRecorder.jsx # Mic recording & transcription trigger
│   │   │   ├── OrderTable.jsx    # Editable line-item table
│   │   │   ├── MenuSidebar.jsx   # Live menu fetched from API
│   │   │   └── OrderLog.jsx      # Historical submitted orders
│   │   ├── hooks/
│   │   │   └── useAudioRecorder.js # MediaRecorder lifecycle hook
│   │   └── services/
│   │       └── api.js       # Typed API client
│   └── public/
├── .devcontainer/
│   └── devcontainer.json    # Dual Python + Node.js environment
├── .gitignore
└── README.md
```

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | Health-check endpoint |
| `GET` | `/api/menu` | List menu items and up to three dishes ranked by the number of orders in the last seven days |
| `POST` | `/api/transcribe` | Upload audio file (`multipart/form-data`) → Returns transcript + priced items |
| `GET` | `/api/orders` | Retrieve list of submitted orders |
| `POST` | `/api/orders` | Submit a finalized order with items and computed total |

---

## Getting Started

### Prerequisites

1. **Python 3.10+**
2. **Node.js 18+**
3. **Groq API Key**: Get a free API key at [console.groq.com/keys](https://console.groq.com/keys).

---

### 1. Setup Backend

```bash
cd backend

# Create & activate a virtual environment
python -m venv venv
# Windows:
.\venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Install dependencies (very fast — no heavy PyTorch or local models needed!)
pip install -r requirements.txt

# Configure your Groq API key
cp .env.example .env
# Edit .env and paste your GROQ_API_KEY=gsk_...

# Start the FastAPI server
uvicorn main:app --reload --port 8000
```

The backend will be live at `http://localhost:8000`. You can inspect the interactive Swagger docs at `http://localhost:8000/docs`.

---

### 2. Setup Frontend

```bash
cd frontend

# Install Node dependencies
npm install

# Start the Vite development server
npm run dev
```

The frontend will be live at `http://localhost:5173`. Requests to `/api/*` are automatically proxied to `http://localhost:8000`.

---

## How It Works

1. **Speak your order:** Click the microphone icon to record your voice (e.g. *"I'd like two chicken burgers and three veg momos"*).
2. **Transcribe & extract via Gemini:** Hit **Transcribe**. Audio is streamed directly in-memory to Google's `gemini-3.5-flash-lite` model for single round-trip transcription and structured `{item: quantity}` JSON extraction, correcting phonetic misspellings.
3. **Resilient fallback:** If direct audio encounters network interruptions, the backend automatically falls back to Groq Whisper + LLM extraction.
4. **Fuzzy matching:** `thefuzz` matches extracted names to items in `menu.json` to attach accurate pricing.
5. **Review & edit:** Adjust quantities with `+` / `-` buttons, delete incorrect items, or review the subtotal.
6. **Submit order:** Click **Submit Order** to save it to the order log and start a new order. QuickNote stores orders in `backend/orders.sqlite3` and uses them to update **Frequently ordered**.
