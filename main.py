import requests
import sqlite3
import threading
import time
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse, PlainTextResponse

UPSTREAM = "https://wtxmd52.tele68.com/v1/txmd5/lite-sessions"
PARAMS = {
    "cp": "R",
    "cl": "R",
    "pf": "web",
    "at": os.getenv("TXMD5_TOKEN", "3959701241b686f12e01bfe9c3a319b8"),
}
DB_PATH = "sessions.db"
POLL_INTERVAL = 10  # giây

# ---------- DB ----------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY,
            _id TEXT,
            result TEXT,
            dices TEXT,
            point INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def save_sessions(sessions):
    conn = sqlite3.connect(DB_PATH)
    inserted = 0
    for s in sessions:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO sessions (id, _id, result, dices, point) VALUES (?,?,?,?,?)",
                (s["id"], s.get("_id"), s.get("resultTruyenThong"),
                 ",".join(map(str, s.get("dices", []))), s.get("point"))
            )
            inserted += 1
        except Exception as e:
            print("Lỗi insert:", e)
    conn.commit()
    conn.close()
    return inserted

# ---------- Fetch ----------
def fetch_upstream():
    try:
        r = requests.get(UPSTREAM, params=PARAMS, timeout=10)
        data = r.json()
        return data.get("list", [])
    except Exception as e:
        print("Lỗi fetch:", e)
        return []

def poll_loop():
    while True:
        sessions = fetch_upstream()
        if sessions:
            n = save_sessions(sessions)
            print(f"[poll] nhận {len(sessions)} phiên, insert mới {n}")
        time.sleep(POLL_INTERVAL)

# ---------- Lifespan (thay cho on_event) ----------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    threading.Thread(target=poll_loop, daemon=True).start()
    yield

app = FastAPI(lifespan=lifespan)

# ---------- Trang chủ hiển thị số phiên (hỗ trợ cả GET & HEAD) ----------
@app.api_route("/", methods=["GET", "HEAD"], response_class=PlainTextResponse)
def root():
    conn = sqlite3.connect(DB_PATH)
    total = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    tai = conn.execute("SELECT COUNT(*) FROM sessions WHERE result='TAI'").fetchone()[0]
    conn.close()
    xiu = total - tai
    return (
        f"Số phiên hiện tại: {total}\n"
        f"TAI: {tai} | XIU: {xiu}\n"
        f"API lấy lịch sử: /v1/txmd5/lite-sessions?limit=300\n"
    )

# ---------- Endpoint tổng số phiên ----------
@app.api_route("/total", methods=["GET", "HEAD"])
def get_total():
    conn = sqlite3.connect(DB_PATH)
    total = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    tai = conn.execute("SELECT COUNT(*) FROM sessions WHERE result='TAI'").fetchone()[0]
    conn.close()
    return {"total_sessions": total, "TAI": tai, "XIU": total - tai}

# ---------- API chính lấy lịch sử ----------
@app.api_route("/v1/txmd5/lite-sessions", methods=["GET", "HEAD"])
def get_sessions(limit: int = Query(300, ge=1, le=100000), offset: int = 0):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM sessions ORDER BY id DESC LIMIT ? OFFSET ?",
        (limit, offset)
    ).fetchall()
    total = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    tai = conn.execute("SELECT COUNT(*) FROM sessions WHERE result='TAI'").fetchone()[0]
    conn.close()

    data = [{
        "id": r["id"],
        "_id": r["_id"],
        "resultTruyenThong": r["result"],
        "dices": list(map(int, r["dices"].split(","))) if r["dices"] else [],
        "point": r["point"]
    } for r in rows]

    return JSONResponse({
        "total_sessions": total,
        "typeStat": {"TAI": tai, "XIU": total - tai},
        "list": data,
        "offset": offset,
        "limit": limit
    })

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
