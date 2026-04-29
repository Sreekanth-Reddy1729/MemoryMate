# ============================================================
# config.py — MemoryMate V3  (Groq - Free & Fast)
# ============================================================

import os

# ── Groq API ──────────────────────────────────────────────────
# Get your FREE key at: https://console.groq.com/keys
print(os.environ.get("GROQ_API_KEY")) 
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "API_HERE") #

# Best free Groq models (pick one):
#   "llama-3.3-70b-versatile"   ← best quality (recommended)
#   "llama3-8b-8192"            ← fastest
#   "mixtral-8x7b-32768"        ← good for long context
MODEL = "MODEL_name" #llama-3.3-70b-versatile

# ── Memory ────────────────────────────────────────────────────
MEMORY_MODE            = True
RECENT_TURNS_IN_PROMPT = 6

# ── Web search (optional) ─────────────────────────────────────
WEB_SEARCH_ENABLED = False
WEB_SEARCH_RESULTS = 3

# ── Runtime (set by memory_engine) ───────────────────────────
USER_ID    = ""
DRIVE_MODE = False
