# 🪄 Sarathi — Browser Skills Agent

> **Teach once. Replay forever. Repair automatically.**

Sarathi is a browser agent that learns any website's navigation and workflows on the first visit, stores that knowledge as a reusable **Browser Skill**, replays it instantly on every future visit with zero LLM reasoning, and automatically self-heals when the site's layout changes.

Built for the **Browser-use Hackathon, Delhi Edition** · Track: **Personal Operator**

---

## 🎯 The Core Insight

> "Don't teach the agent tasks. Teach it websites. Learn a site's navigation once, and every future task on that site becomes an instant, deterministic replay instead of fresh reasoning."

Every existing AI browser agent re-figures out the same portal from scratch every single visit — same tokens spent, same latency, same risk. Nobody has actually **cached the knowledge** of how a site works.

Sarathi fixes this.

---

## 🏗️ Architecture

```
Voice/Text Input
       ↓
FastAPI Intent Router  (LLM classifies command → snake_case capability)
       ↓
Skill Registry (Supabase)
   ↙              ↘
Replay Engine    Exploration Engine
(no LLM, fast)   (LLM + Playwright, once)
       ↓
Sensitive Action Gate (human confirmation for pay/submit/delete)
       ↓
Repair Engine (5-phase self-heal when site layout changes)
       ↓
Result → TTS + Live Log Panel + Dashboard Stats
```

---

## ⚡ Key Features

| Feature | Description |
|---|---|
| **Browser Skills** | Stored step sequences learned once, replayed forever |
| **Zero LLM on Replay** | Second+ visits are pure deterministic execution |
| **Self-Repair** | 5-phase narrated healing when site layout changes |
| **Sensitive Gate** | Mandatory human confirmation for pay/submit/delete |
| **Voice + Text** | Web Speech API mic input + TTS playback |
| **Live Dashboard** | Real-time stats: skills learned, replays run, repairs |

---

## 🛠️ Tech Stack

- **Backend:** Python, FastAPI, Uvicorn
- **LLM:** Groq (`llama-3.3-70b-versatile`) — used ONLY during exploration/repair
- **Browser:** Playwright (Chromium) — visible browser window during demo
- **Database:** Supabase (Postgres) via `supabase-py`
- **Browser Infra:** `webcmd` architecture (explore once, reuse the command)
- **Frontend:** Vanilla HTML/CSS/JS, Web Speech API

---

## 🚀 Running Locally

### 1. Prerequisites
```
Python 3.11+
Node.js 20+ (for webcmd)
```

### 2. Install
```bash
python -m venv venv
.\venv\Scripts\activate       # Windows
pip install -r requirements.txt
playwright install chromium
```

### 3. Configure
```bash
copy .env.example .env
# Fill in GROQ_API_KEY, SUPABASE_URL, SUPABASE_SERVICE_KEY
```

### 4. Apply Supabase Schema
Open `supabase_schema.sql` and run it in the [Supabase SQL Editor](https://supabase.com/dashboard).

### 5. Start Everything
```bash
# Terminal 1 — Sandbox demo site
python sandbox_site/server.py

# Terminal 2 — Sarathi backend
.\venv\Scripts\activate
uvicorn app.main:app --reload --port 8000

# Terminal 3 — Frontend (open in browser)
start http://localhost:8000
```

---

## 🎬 Demo Script (Browser-use Hackathon)

1. **Cold start** — "Show my attendance" → agent explores → Browser Skill saved
2. **Warm replay** — same command → instant reply, no LLM call
3. **Sensitive gate** — "Pay my electricity bill" → confirmation modal → proceed
4. **Self-repair** — rename `#nav-attendance` → rerun → 5-phase repair narration
5. **Dashboard** — live counters prove it, not just claims

---

## 📁 Project Structure

```
sarathi/
├── app/
│   ├── main.py              # FastAPI app
│   ├── config.py            # env vars
│   ├── db.py                # Supabase client
│   ├── models.py            # Pydantic models
│   ├── llm_client.py        # Groq wrapper (swappable)
│   ├── webcmd_client.py     # Playwright browser layer
│   ├── intent_router.py     # text → capability
│   ├── skill_registry.py    # Supabase CRUD
│   ├── exploration_engine.py # LLM + browser → Browser Skill
│   ├── replay_engine.py     # deterministic replay
│   ├── repair_engine.py     # 5-phase self-heal
│   ├── sensitive_gate.py    # confirmation flow
│   └── routes/
│       ├── command.py       # POST /command (SSE)
│       ├── confirm.py       # POST /confirm
│       ├── skills.py        # GET /skills
│       └── dashboard.py     # GET /dashboard/stats
├── sandbox_site/            # self-built demo portal (EduPortal)
├── frontend/                # voice/text UI + live dashboard
├── supabase_schema.sql      # database setup
└── requirements.txt
```

---

## 🔒 Hard Rules Compliance

- ✅ Demo runs live (screen recording backup prepared)
- ✅ Only our own sandbox site used — no real personal accounts
- ✅ Every sensitive action (pay/submit/delete) requires explicit user confirmation
- ✅ No real payments ever processed — sandbox `/bills` pay flow is fully fake

---

*Built with ❤️ for the Browser-use Hackathon, Delhi*
