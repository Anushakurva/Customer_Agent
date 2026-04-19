import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "support_agent.db"


def get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_db_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                name TEXT,
                email TEXT,
                company TEXT,
                role TEXT DEFAULT 'customer',
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                role TEXT,
                content TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                issue TEXT,
                emotion TEXT,
                last_solution TEXT,
                status TEXT,
                sentiment TEXT,
                tags TEXT,
                device_info TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                title TEXT,
                description TEXT,
                status TEXT DEFAULT 'open',
                priority TEXT DEFAULT 'medium',
                assigned_to TEXT,
                created_at TEXT,
                updated_at TEXT
            );
            """
        )
        
        # Add device_info column if it doesn't exist (migration for existing databases)
        cursor = conn.execute("PRAGMA table_info(memories)")
        columns = {row[1] for row in cursor.fetchall()}
        if "device_info" not in columns:
            conn.execute("ALTER TABLE memories ADD COLUMN device_info TEXT DEFAULT ''")
            conn.commit()


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def save_chat_message(user_id: str, role: str, content: str) -> None:
    with get_db_connection() as conn:
        conn.execute(
            "INSERT INTO chat_messages (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (user_id, role, content, datetime.utcnow().isoformat()),
        )


def save_structured_memory(user_id: str, memory: dict[str, str]) -> None:
    with get_db_connection() as conn:
        conn.execute(
            "INSERT INTO memories (user_id, issue, emotion, last_solution, status, sentiment, tags, device_info, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                memory.get("issue", "unknown"),
                memory.get("emotion", "neutral"),
                memory.get("last_solution", ""),
                memory.get("status", "open"),
                memory.get("sentiment", "neutral"),
                memory.get("tags", ""),
                memory.get("device_info", ""),
                datetime.utcnow().isoformat(),
            ),
        )


def save_user_profile(user_id: str, name: str, email: str, company: str, role: str = "customer") -> dict[str, str]:
    with get_db_connection() as conn:
        conn.execute(
            "INSERT INTO users (user_id, name, email, company, role, created_at) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET name = excluded.name, email = excluded.email, company = excluded.company, role = excluded.role",
            (user_id, name, email, company, role, datetime.utcnow().isoformat()),
        )
        return {"user_id": user_id, "name": name, "email": email, "company": company, "role": role}


def get_user_profile(user_id: str) -> dict[str, str] | None:
    with get_db_connection() as conn:
        row = conn.execute("SELECT user_id, name, email, company, role FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return row_to_dict(row) if row else None


def create_ticket(user_id: str, title: str, description: str, priority: str = "medium") -> dict[str, Any]:
    with get_db_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO tickets (user_id, title, description, priority, status, created_at, updated_at) VALUES (?, ?, ?, ?, 'open', ?, ?)",
            (user_id, title, description, priority, datetime.utcnow().isoformat(), datetime.utcnow().isoformat()),
        )
        ticket_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        return row_to_dict(row)


def list_tickets(user_id: str | None = None) -> list[dict[str, Any]]:
    with get_db_connection() as conn:
        if user_id:
            rows = conn.execute("SELECT * FROM tickets WHERE user_id = ? ORDER BY updated_at DESC", (user_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM tickets ORDER BY updated_at DESC").fetchall()
        return [row_to_dict(row) for row in rows]


def update_ticket(ticket_id: int, status: str | None = None, priority: str | None = None, assigned_to: str | None = None) -> dict[str, Any] | None:
    with get_db_connection() as conn:
        if status:
            conn.execute("UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?", (status, datetime.utcnow().isoformat(), ticket_id))
        if priority:
            conn.execute("UPDATE tickets SET priority = ?, updated_at = ? WHERE id = ?", (priority, datetime.utcnow().isoformat(), ticket_id))
        if assigned_to is not None:
            conn.execute("UPDATE tickets SET assigned_to = ?, updated_at = ? WHERE id = ?", (assigned_to, datetime.utcnow().isoformat(), ticket_id))
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        return row_to_dict(row) if row else None


def get_dashboard_metrics() -> dict[str, Any]:
    with get_db_connection() as conn:
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        since = (datetime.utcnow() - timedelta(hours=24)).isoformat()
        active_chats = conn.execute("SELECT COUNT(DISTINCT user_id) FROM chat_messages WHERE created_at >= ?", (since,)).fetchone()[0]
        open_tickets = conn.execute("SELECT COUNT(*) FROM tickets WHERE status = 'open'").fetchone()[0]
        resolved_tickets = conn.execute("SELECT COUNT(*) FROM tickets WHERE status = 'resolved'").fetchone()[0]
        satisfaction_rows = conn.execute("SELECT sentiment, COUNT(*) as count FROM memories GROUP BY sentiment").fetchall()
        total_satisfaction = sum(row[1] for row in satisfaction_rows)
        positive_count = sum(row[1] for row in satisfaction_rows if row[0] in ("happy", "satisfied", "positive"))
        satisfaction_score = int((positive_count / total_satisfaction) * 100) if total_satisfaction else 70
        return {
            "total_users": total_users,
            "active_chats": active_chats,
            "open_tickets": open_tickets,
            "resolved_tickets": resolved_tickets,
            "satisfaction_score": satisfaction_score,
        }


def detect_issue_tag(text: str) -> str:
    lower = text.lower()
    if "login" in lower or "password" in lower:
        return "login_failed"
    if "payment" in lower or "checkout" in lower or "billing" in lower:
        return "payment"
    if "slow" in lower or "performance" in lower or "lag" in lower:
        return "performance"
    if "error" in lower or "bug" in lower or "crash" in lower:
        return "technical"
    return "general"


def detect_sentiment(text: str) -> str:
    lower = text.lower()
    if any(word in lower for word in ["angry", "frustrated", "upset", "furious", "annoyed"]):
        return "frustrated"
    if any(word in lower for word in ["happy", "great", "awesome", "thank you", "thanks"]):
        return "happy"
    if any(word in lower for word in ["confused", "lost", "not sure", "unclear"]):
        return "confused"
    return "neutral"


def infer_ticket_status_from_reply(reply: str) -> str:
    lower = reply.lower()
    if any(word in lower for word in ["resolved", "fixed", "completed", "done"]):
        return "resolved"
    return "open"


def infer_last_solution(issue_tag: str) -> str:
    return {
        "login_failed": "reset password or verify credentials",
        "payment": "check payment method and billing details",
        "performance": "restart app and clear cache",
        "technical": "review logs and reproduce the error",
        "general": "follow product troubleshooting steps",
    }.get(issue_tag, "follow support guidance")


def build_memory_record(user_id: str, message: str, reply: str, device_info: dict[str, str] | None = None) -> dict[str, str]:
    issue = detect_issue_tag(message)
    sentiment = detect_sentiment(message)
    status = infer_ticket_status_from_reply(reply)
    device_info_value = ""
    if device_info:
        pairs = [f"{key}: {value}" for key, value in device_info.items() if value]
        device_info_value = "; ".join(pairs)
    return {
        "issue": issue,
        "emotion": sentiment,
        "last_solution": infer_last_solution(issue),
        "status": status,
        "sentiment": sentiment,
        "tags": issue,
        "device_info": device_info_value,
    }

load_dotenv(BASE_DIR / ".env")
REQUEST_TIMEOUT_SECONDS = 30
REQUEST_RETRY_DELAYS_SECONDS = (0.6, 1.2)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("customer_support_memory_agent")

app = FastAPI(title="Customer Support Memory Agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    init_db()


def env(name: str, default: str = "") -> str:
    value = os.getenv(name, default)
    if value is None:
        return default
    return value.strip()


# Reload .env to ensure variables are loaded
load_dotenv(BASE_DIR / ".env", override=True)

GROQ_API_KEY = env("GROQ_API_KEY")
GROQ_MODEL = env("GROQ_MODEL", "openai/gpt-oss-120b")
HINDSIGHT_API_KEY = env("HINDSIGHT_API_KEY")
HINDSIGHT_BASE_URL = env("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io")
HINDSIGHT_BANK_ID = env("HINDSIGHT_BANK_ID", "support-memory-bank")


class ChatRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=100)
    message: str = Field(..., min_length=1, max_length=4000)
    device_info: dict[str, str] | None = None
    user_name: str | None = None


class ChatResponse(BaseModel):
    response: str
    memories_used: list[str]
    stored: bool
    warning: str | None = None
    structured_memory: dict[str, str] | None = None


class UserProfile(BaseModel):
    user_id: str = Field(..., min_length=1)
    name: str | None = None
    email: str | None = None
    company: str | None = None
    role: str = Field(default="customer")


class TicketCreate(BaseModel):
    user_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=3)
    description: str = Field(..., min_length=10)
    priority: str = Field(default="medium")


class TicketUpdate(BaseModel):
    status: str | None = None
    priority: str | None = None
    assigned_to: str | None = None


class TicketResponse(BaseModel):
    id: int
    user_id: str
    title: str
    description: str
    status: str
    priority: str
    assigned_to: str | None
    created_at: str
    updated_at: str


class DashboardMetrics(BaseModel):
    total_users: int
    active_chats: int
    open_tickets: int
    resolved_tickets: int
    satisfaction_score: int


def user_anchor(user_id: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]+", "-", user_id.strip().lower()).strip("-")
    return f"user:{normalized or 'anonymous'}"


def require_configuration() -> None:
    missing = []
    if not GROQ_API_KEY:
        missing.append("GROQ_API_KEY")
    if not HINDSIGHT_API_KEY:
        missing.append("HINDSIGHT_API_KEY")
    if missing:
        raise HTTPException(
            status_code=500,
            detail=f"Missing required environment variables: {', '.join(missing)}",
        )


def hindsight_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {HINDSIGHT_API_KEY}",
        "Content-Type": "application/json",
    }


def groq_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }


def hindsight_memories_url() -> str:
    return f"{HINDSIGHT_BASE_URL}/v1/default/banks/{HINDSIGHT_BANK_ID}/memories"


def extract_memory_texts(payload: dict[str, Any]) -> list[str]:
    candidates = (
        payload.get("results")
        or payload.get("items")
        or payload.get("memories")
        or payload.get("data")
        or []
    )

    texts: list[str] = []
    for item in candidates:
        if isinstance(item, str):
            text = item
        else:
            text = (
                item.get("content")
                or item.get("text")
                or item.get("memory")
                or item.get("value")
                or ""
            )
        cleaned = text.strip()
        if cleaned and cleaned not in texts:
            texts.append(cleaned)
    return texts


def list_recent_user_memories(user_id: str, limit: int = 6) -> list[str]:
    params = {
        "q": user_anchor(user_id),
        "limit": limit,
    }
    response = requests.get(
        f"{hindsight_memories_url()}/list",
        headers=hindsight_headers(),
        params=params,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return extract_memory_texts(response.json())


def recall_relevant_memories(user_id: str, message: str, limit: int = 6) -> list[str]:
    query = (
        f"{user_anchor(user_id)}\n"
        f"Customer support issue history for this user.\n"
        f"Current message: {message}\n"
        "Look for repeated problems, past fixes, preferences, and account details."
    )
    response = requests.post(
        f"{hindsight_memories_url()}/recall",
        headers=hindsight_headers(),
        json={"query": query, "limit": limit},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return extract_memory_texts(response.json())


def store_memory(user_id: str, content: str) -> None:
    response = requests.post(
        hindsight_memories_url(),
        headers=hindsight_headers(),
        json={"items": [{"content": f"{user_anchor(user_id)}\n{content}"}]},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()


def store_support_memory(user_id: str, message: str, memory_note: str) -> tuple[bool, str | None]:
    try:
        compact_memory = (
            f"Customer issue: {message}\n"
            f"Support memory: {memory_note}"
        )
        store_memory(user_id, compact_memory)
        return True, None
    except requests.HTTPError as exc:
        response = exc.response
        detail = response.text if response is not None else str(exc)
        logger.exception("Memory storage failed")
        return False, f"Reply generated, but memory could not be saved: {detail}"
    except Exception as exc:
        logger.exception("Memory storage failed")
        return False, f"Reply generated, but memory could not be saved: {exc}"


def get_usable_memories(user_id: str, message: str) -> tuple[list[str], str | None]:
    warnings: list[str] = []

    try:
        recent_memories = list_recent_user_memories(user_id)
    except requests.HTTPError as exc:
        response = exc.response
        detail = response.text if response is not None else str(exc)
        logger.exception("Recent memory lookup failed")
        recent_memories = []
        warnings.append(f"Recent memory lookup failed: {detail}")
    except Exception as exc:
        logger.exception("Recent memory lookup failed")
        recent_memories = []
        warnings.append(f"Recent memory lookup failed: {exc}")

    try:
        relevant_memories = recall_relevant_memories(user_id, message)
    except requests.HTTPError as exc:
        response = exc.response
        detail = response.text if response is not None else str(exc)
        logger.exception("Relevant memory recall failed")
        relevant_memories = []
        warnings.append(f"Relevant memory recall failed: {detail}")
    except Exception as exc:
        logger.exception("Relevant memory recall failed")
        relevant_memories = []
        warnings.append(f"Relevant memory recall failed: {exc}")

    usable_memories = dedupe_memories(recent_memories, relevant_memories)
    warning = " ".join(warnings) if warnings else None
    return usable_memories, warning


def ask_groq(messages: list[dict[str, str]], temperature: float = 0.2) -> str:
    last_error: Exception | None = None

    for attempt in range(len(REQUEST_RETRY_DELAYS_SECONDS) + 1):
        try:
            response = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=groq_headers(),
                json={
                    "model": GROQ_MODEL,
                    "temperature": temperature,
                    "messages": messages,
                },
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            payload = response.json()
            try:
                return payload["choices"][0]["message"]["content"].strip()
            except (KeyError, IndexError, TypeError) as exc:
                raise RuntimeError(f"Unexpected Groq response: {payload}") from exc
        except requests.RequestException as exc:
            last_error = exc
            if attempt < len(REQUEST_RETRY_DELAYS_SECONDS):
                time.sleep(REQUEST_RETRY_DELAYS_SECONDS[attempt])
                continue
            raise

    raise RuntimeError(f"Groq request failed: {last_error}")


def dedupe_memories(*memory_groups: list[str], limit: int = 8) -> list[str]:
    merged: list[str] = []
    for group in memory_groups:
        for entry in group:
            if entry not in merged:
                merged.append(entry)
    return merged[:limit]


def build_support_reply(user_id: str, message: str, memories: list[str], user_name: str | None = None) -> str:
    memory_context = "\n".join(f"- {memory}" for memory in memories)
    if not memory_context:
        memory_context = "- No earlier memory found for this user."

    name_label = user_name.strip() if user_name else ""
    if name_label:
        user_identity = f"User ID: {user_id}\nUser name: {name_label}\n"
    else:
        user_identity = f"User ID: {user_id}\n"

    messages = [
        {
            "role": "system",
            "content": (
                "You are a customer support assistant with memory. "
                "Address the customer by name when the name is available. "
                "Use the stored memories only when they are clearly relevant to the current message. "
                "If the user says something vague like 'same issue again' and the memory clearly shows the previous issue, "
                "say that you remember it and mention the earlier issue plus the last troubleshooting path. "
                "If memory is weak or unrelated, do not pretend you remember. Give a normal support reply instead. "
                "Keep the reply practical, concise, and personalized."
            ),
        },
        {
            "role": "user",
            "content": (
                f"{user_identity}Relevant memory:\n{memory_context}\n\n"
                f"Current customer message:\n{message}\n\n"
                "Write a helpful support response."
            ),
        },
    ]
    return ask_groq(messages, temperature=0.15)


def build_memory_note(message: str, reply: str, memories: list[str]) -> str:
    memory_context = "\n".join(f"- {memory}" for memory in memories)
    if not memory_context:
        memory_context = "- No earlier memory found."

    messages = [
        {
            "role": "system",
            "content": (
                "Create one compact customer-support memory note for future retrieval. "
                "Capture the concrete issue, any user-specific detail, and the troubleshooting steps or resolution discussed. "
                "If the customer said 'same issue again', use the prior memory context to resolve what issue they meant. "
                "Write plain text only and keep it under 90 words."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Previous memory context:\n{memory_context}\n\n"
                f"Customer message:\n{message}\n\n"
                f"Assistant reply:\n{reply}"
            ),
        },
    ]
    return ask_groq(messages, temperature=0.01)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def home() -> FileResponse:
    return FileResponse(BASE_DIR / "landing.html")


@app.get("/login")
def login_page() -> FileResponse:
    return FileResponse(BASE_DIR / "login.html")


@app.get("/signup")
def signup_page() -> FileResponse:
    return FileResponse(BASE_DIR / "signup.html")


@app.get("/chat")
def chat_page() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html")


@app.get("/script.js")
def script() -> FileResponse:
    return FileResponse(BASE_DIR / "script.js", media_type="application/javascript")


@app.get("/dashboard")
def admin_dashboard() -> FileResponse:
    return FileResponse(BASE_DIR / "dashboard.html")


@app.get("/dashboard.js")
def dashboard_script() -> FileResponse:
    return FileResponse(BASE_DIR / "dashboard.js", media_type="application/javascript")


@app.get("/api/profile", response_model=UserProfile)
def get_profile(user_id: str) -> UserProfile:
    profile = get_user_profile(user_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return UserProfile(**profile)


@app.post("/api/profile", response_model=UserProfile)
def save_profile(profile: UserProfile) -> UserProfile:
    saved = save_user_profile(profile.user_id, profile.name or "", profile.email or "", profile.company or "", profile.role)
    return UserProfile(**saved)


@app.get("/api/dashboard", response_model=DashboardMetrics)
def api_dashboard() -> DashboardMetrics:
    metrics = get_dashboard_metrics()
    return DashboardMetrics(**metrics)


@app.get("/api/tickets", response_model=list[TicketResponse])
def api_tickets(user_id: str | None = None) -> list[TicketResponse]:
    return [TicketResponse(**ticket) for ticket in list_tickets(user_id)]


@app.post("/api/tickets", response_model=TicketResponse)
def api_create_ticket(ticket: TicketCreate) -> TicketResponse:
    created = create_ticket(ticket.user_id, ticket.title, ticket.description, ticket.priority)
    return TicketResponse(**created)


@app.patch("/api/tickets/{ticket_id}", response_model=TicketResponse)
def api_update_ticket(ticket_id: int, update: TicketUpdate) -> TicketResponse:
    ticket = update_ticket(ticket_id, status=update.status, priority=update.priority, assigned_to=update.assigned_to)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return TicketResponse(**ticket)


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    require_configuration()

    message = request.message.strip()
    user_id = request.user_id.strip()
    save_chat_message(user_id, "user", message)

    try:
        usable_memories, memory_warning = get_usable_memories(user_id, message)

        reply = build_support_reply(user_id, message, usable_memories, request.user_name)
        save_chat_message(user_id, "agent", reply)

        memory_note = build_memory_note(message, reply, usable_memories)
        stored, store_warning = store_support_memory(user_id, message, memory_note)

        structured_memory = build_memory_record(user_id, message, reply, request.device_info)
        save_structured_memory(user_id, structured_memory)

        warning = " ".join(part for part in [memory_warning, store_warning] if part)

        return ChatResponse(
            response=reply,
            memories_used=usable_memories,
            stored=stored,
            warning=warning,
            structured_memory=structured_memory,
        )
    except HTTPException:
        raise
    except requests.HTTPError as exc:
        response = exc.response
        body = response.text if response is not None else str(exc)
        logger.exception("External API request failed")
        raise HTTPException(
            status_code=502,
            detail=f"External API request failed: {body}",
        ) from exc
    except requests.RequestException as exc:
        logger.exception("External API network request failed")
        raise HTTPException(
            status_code=502,
            detail=f"External API network request failed: {exc}",
        ) from exc
    except Exception as exc:
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to process chat request: {exc}",
        ) from exc
