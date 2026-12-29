import os, sqlite3, secrets, string, time, random
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).parent
DB_PATH = os.getenv("DATABASE_PATH", str(ROOT / "secret_mission.db"))
GM_PIN = os.getenv("GM_PIN", "2468")

app = FastAPI(title="Secret Mission", version="1.0.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

DEFAULT_TASKS = [
    ("before", "Make someone say your name twice.", "conversation"),
    ("before", "Get someone to ask where you have been.", "conversation"),
    ("before", "Make another player laugh without telling a joke.", "social"),
    ("before", "Convince someone to change seats.", "social"),
    ("before", "Get someone to introduce you to another guest.", "social"),
    ("before", "Make someone ask you what you are looking at.", "observation"),
    ("before", "Get someone to ask about your weekend.", "conversation"),
    ("after", "Get someone to offer you a bite of food.", "food"),
    ("after", "Make someone compliment the food.", "food"),
    ("after", "Get someone to pass you an item from the table.", "food"),
    ("after", "Make someone say the word delicious.", "conversation"),
    ("after", "Get someone to ask your opinion about a dish.", "food"),
    ("after", "Start a conversation about someone's favourite food.", "conversation"),
    ("after", "Make someone laugh while they are eating.", "social"),
]

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS games (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          code TEXT UNIQUE NOT NULL,
          gm_token TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'lobby',
          phase TEXT NOT NULL DEFAULT 'before',
          active_player_id INTEGER,
          turn_deadline REAL,
          created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS players (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          game_id INTEGER NOT NULL REFERENCES games(id),
          name TEXT NOT NULL,
          token TEXT NOT NULL,
          score INTEGER NOT NULL DEFAULT 0,
          caught_attempts INTEGER NOT NULL DEFAULT 0,
          wrong_catches INTEGER NOT NULL DEFAULT 0,
          joined_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          phase TEXT NOT NULL,
          description TEXT NOT NULL,
          category TEXT NOT NULL,
          active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS turns (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          game_id INTEGER NOT NULL REFERENCES games(id),
          player_id INTEGER NOT NULL REFERENCES players(id),
          task_id INTEGER NOT NULL REFERENCES tasks(id),
          phase TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'active',
          started_at REAL NOT NULL,
          deadline REAL,
          submitted_at REAL,
          resolved_at REAL
        );
        CREATE TABLE IF NOT EXISTS reports (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          game_id INTEGER NOT NULL REFERENCES games(id),
          reporter_id INTEGER NOT NULL REFERENCES players(id),
          target_id INTEGER NOT NULL REFERENCES players(id),
          turn_id INTEGER NOT NULL REFERENCES turns(id),
          status TEXT NOT NULL DEFAULT 'pending',
          created_at REAL NOT NULL,
          resolved_at REAL
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          game_id INTEGER NOT NULL REFERENCES games(id),
          message TEXT NOT NULL,
          kind TEXT NOT NULL,
          created_at REAL NOT NULL
        );
        """)
        count = c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        if count == 0:
            c.executemany("INSERT INTO tasks(phase,description,category) VALUES(?,?,?)", DEFAULT_TASKS)

init_db()

def event(c, game_id, message, kind="info"):
    c.execute("INSERT INTO events(game_id,message,kind,created_at) VALUES(?,?,?,?)",
              (game_id, message, kind, time.time()))

def game_by_code(c, code):
    row = c.execute("SELECT * FROM games WHERE code=?", (code.upper(),)).fetchone()
    if not row: raise HTTPException(404, "Game room not found")
    return row

def player_auth(c, game, token):
    p = c.execute("SELECT * FROM players WHERE game_id=? AND token=?", (game["id"], token or "")).fetchone()
    if not p: raise HTTPException(401, "Player session not found. Join the room again.")
    return p

def gm_auth(game, x_gm_pin):
    if not x_gm_pin or x_gm_pin != game["gm_token"]:
        raise HTTPException(403, "Invalid Game Master PIN")

def serialize_game(c, game, player=None, gm=False):
    players = c.execute("SELECT id,name,score,caught_attempts,wrong_catches FROM players WHERE game_id=? ORDER BY joined_at,id",
                        (game["id"],)).fetchall()
    active = None
    task = None
    if game["active_player_id"]:
        active = c.execute("SELECT id,name FROM players WHERE id=?", (game["active_player_id"],)).fetchone()
        turn = c.execute("""SELECT t.*, x.description, x.category FROM turns t JOIN tasks x ON x.id=t.task_id
                            WHERE t.game_id=? AND t.status IN ('active','submitted') ORDER BY t.id DESC LIMIT 1""",
                         (game["id"],)).fetchone()
        if turn and (gm or (player and player["id"] == turn["player_id"])):
            task = {"id": turn["id"], "description": turn["description"], "category": turn["category"],
                    "status": turn["status"], "deadline": turn["deadline"]}
    events = c.execute("SELECT message,kind,created_at FROM events WHERE game_id=? ORDER BY id DESC LIMIT 15",
                       (game["id"],)).fetchall()
    pending = c.execute("""SELECT r.id,r.reporter_id,r.target_id,r.created_at,
                           a.name reporter_name,b.name target_name FROM reports r
                           JOIN players a ON a.id=r.reporter_id JOIN players b ON b.id=r.target_id
                           WHERE r.game_id=? AND r.status='pending' ORDER BY r.id""", (game["id"],)).fetchall()
    data = {
        "code": game["code"], "status": game["status"], "phase": game["phase"],
        "active_player": dict(active) if active else None,
        "players": [dict(x) for x in players],
        "events": [dict(x) for x in events],
        "server_time": time.time(),
    }
    if player:
        data["me"] = {"id": player["id"], "name": player["name"], "score": player["score"],
                      "caught_attempts": player["caught_attempts"], "wrong_catches": player["wrong_catches"]}
        data["my_task"] = task if task and game["active_player_id"] == player["id"] else None
        data["pending_reports_against_me"] = c.execute(
            "SELECT COUNT(*) FROM reports WHERE game_id=? AND target_id=? AND status='pending'",
            (game["id"], player["id"])).fetchone()[0]
    if gm:
        data["active_task"] = task
        data["pending_reports"] = [dict(x) for x in pending]
        data["turn_deadline"] = game["turn_deadline"]
        data["tasks"] = [dict(x) for x in c.execute("SELECT id,phase,description,category FROM tasks WHERE active=1 ORDER BY phase,id")]
    return data

class CreateGame(BaseModel):
    gm_name: str = "Game Master"
class JoinGame(BaseModel):
    code: str
    name: str
class StartPhase(BaseModel):
    phase: str
class StartTurn(BaseModel):
    player_id: Optional[int] = None
    duration_seconds: int = 600
class TaskAdd(BaseModel):
    phase: str
    description: str
    category: str = "custom"
class ResolveReport(BaseModel):
    approved: bool
class ResolveTurn(BaseModel):
    caught: bool = False

@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")

@app.post("/api/games")
def create_game(body: CreateGame):
    code = ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
    pin = ''.join(secrets.choice(string.digits) for _ in range(6))
    with db() as c:
        while c.execute("SELECT 1 FROM games WHERE code=?", (code,)).fetchone():
            code = ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
        cur = c.execute("INSERT INTO games(code,gm_token,created_at) VALUES(?,?,?)", (code,pin,time.time()))
        gid = cur.lastrowid
        event(c,gid,"Game room created. Waiting for players.","system")
    return {"code":code,"gm_pin":pin,"message":"Save the GM PIN. It cannot be recovered."}

@app.post("/api/games/join")
def join_game(body: JoinGame):
    name = body.name.strip()
    if not name or len(name) > 30: raise HTTPException(400,"Enter a name of 1–30 characters")
    with db() as c:
        g = game_by_code(c,body.code)
        existing = c.execute("SELECT * FROM players WHERE game_id=? AND lower(name)=lower(?)", (g["id"],name)).fetchone()
        if existing:
            return {"player_token":existing["token"],"player_id":existing["id"],"name":existing["name"],"rejoined":True}
        token = secrets.token_urlsafe(32)
        cur = c.execute("INSERT INTO players(game_id,name,token,joined_at) VALUES(?,?,?,?)",
                        (g["id"],name,token,time.time()))
        pid=cur.lastrowid
        event(c,g["id"],f"{name} joined the game.","join")
        return {"player_token":token,"player_id":pid,"name":name,"rejoined":False}

@app.get("/api/games/{code}/state")
def player_state(code: str, x_player_token: str = Header(default="")):
    with db() as c:
        g=game_by_code(c,code); p=player_auth(c,g,x_player_token)
        return serialize_game(c,g,p,False)

@app.get("/api/games/{code}/gm")
def gm_state(code: str, x_gm_pin: str = Header(default="")):
    with db() as c:
        g=game_by_code(c,code); gm_auth(g,x_gm_pin)
        return serialize_game(c,g,None,True)

@app.post("/api/games/{code}/phase")
def start_phase(code: str, body: StartPhase, x_gm_pin: str = Header(default="")):
    if body.phase not in ("before","after"): raise HTTPException(400,"Phase must be before or after")
    with db() as c:
        g=game_by_code(c,code); gm_auth(g,x_gm_pin)
        if g["active_player_id"]: raise HTTPException(409,"Finish the active turn before changing phase")
        c.execute("UPDATE games SET phase=?,status='running' WHERE id=?",(body.phase,g["id"]))
        label="Before Dinner" if body.phase=="before" else "After Dinner Served"
        event(c,g["id"],f"GM started the {label} phase.","phase")
        return {"ok":True,"phase":body.phase}

@app.post("/api/games/{code}/turn/start")
def start_turn(code: str, body: StartTurn, x_gm_pin: str = Header(default="")):
    with db() as c:
        g=game_by_code(c,code); gm_auth(g,x_gm_pin)
        if g["active_player_id"]: raise HTTPException(409,"A turn is already active")
        players=c.execute("SELECT * FROM players WHERE game_id=? ORDER BY joined_at,id",(g["id"],)).fetchall()
        if not players: raise HTTPException(400,"No players have joined")
        if body.player_id:
            selected=next((p for p in players if p["id"]==body.player_id),None)
            if not selected: raise HTTPException(404,"Player not found")
        else:
            used=c.execute("SELECT player_id,COUNT(*) n FROM turns WHERE game_id=? AND phase=? GROUP BY player_id",
                           (g["id"],g["phase"])).fetchall()
            used_ids={r["player_id"] for r in used}
            eligible=[p for p in players if p["id"] not in used_ids]
            if not eligible: raise HTTPException(409,"Every joined player has had a turn in this phase. Switch phase or choose a player manually.")
            selected=random.choice(eligible)
        tasks=c.execute("SELECT * FROM tasks WHERE phase=? AND active=1",(g["phase"],)).fetchall()
        if not tasks: raise HTTPException(400,"No missions available for this phase")
        used_tasks={r["task_id"] for r in c.execute("SELECT task_id FROM turns WHERE game_id=?",(g["id"],)).fetchall()}
        choices=[t for t in tasks if t["id"] not in used_tasks] or tasks
        chosen=random.choice(choices)
        duration=max(30,min(int(body.duration_seconds),7200))
        deadline=time.time()+duration if duration else None
        c.execute("""INSERT INTO turns(game_id,player_id,task_id,phase,started_at,deadline)
                     VALUES(?,?,?,?,?,?)""",(g["id"],selected["id"],chosen["id"],g["phase"],time.time(),deadline))
        c.execute("UPDATE games SET active_player_id=?,turn_deadline=? WHERE id=?",(selected["id"],deadline,g["id"]))
        event(c,g["id"],f"{selected['name']}'s turn has started.","turn")
        return {"ok":True,"player":selected["name"],"deadline":deadline}

@app.post("/api/games/{code}/task/done")
def submit_done(code: str, x_player_token: str = Header(default="")):
    with db() as c:
        g=game_by_code(c,code); p=player_auth(c,g,x_player_token)
        if g["active_player_id"]!=p["id"]: raise HTTPException(409,"It is not your active turn")
        turn=c.execute("SELECT * FROM turns WHERE game_id=? AND player_id=? AND status='active' ORDER BY id DESC LIMIT 1",
                       (g["id"],p["id"])).fetchone()
        if not turn: raise HTTPException(409,"No active mission")
        c.execute("UPDATE turns SET status='submitted',submitted_at=? WHERE id=?",(time.time(),turn["id"]))
        event(c,g["id"],f"{p['name']} reported that their mission is done. Awaiting GM review.","submitted")
        return {"ok":True,"message":"Completion reported to the Game Master. Wait for review."}

@app.post("/api/games/{code}/turn/resolve")
def resolve_turn(code: str, body: ResolveTurn, x_gm_pin: str = Header(default="")):
    with db() as c:
        g=game_by_code(c,code); gm_auth(g,x_gm_pin)
        turn=c.execute("SELECT * FROM turns WHERE game_id=? AND status='submitted' ORDER BY id DESC LIMIT 1",(g["id"],)).fetchone()
        if not turn: raise HTTPException(409,"No submitted mission waiting for review")
        p=c.execute("SELECT * FROM players WHERE id=?",(turn["player_id"],)).fetchone()
        pending=c.execute("SELECT COUNT(*) FROM reports WHERE turn_id=? AND status='pending'",(turn["id"],)).fetchone()[0]
        if pending: raise HTTPException(409,"Resolve pending caught reports first")
        if body.caught:
            c.execute("UPDATE turns SET status='caught',resolved_at=? WHERE id=?",(time.time(),turn["id"]))
            event(c,g["id"],f"{p['name']}'s mission was marked caught. 0 points awarded.","caught")
        else:
            c.execute("UPDATE players SET score=score+1 WHERE id=?",(p["id"],))
            c.execute("UPDATE turns SET status='completed',resolved_at=? WHERE id=?",(time.time(),turn["id"]))
            event(c,g["id"],f"{p['name']} completed a mission and earned 1 point!","completed")
        c.execute("UPDATE games SET active_player_id=NULL,turn_deadline=NULL WHERE id=?",(g["id"],))
        return {"ok":True,"result":"caught" if body.caught else "completed"}

@app.post("/api/games/{code}/caught")
def report_caught(code: str, target_id: int, x_player_token: str = Header(default="")):
    with db() as c:
        g=game_by_code(c,code); reporter=player_auth(c,g,x_player_token)
        if reporter["id"]==target_id: raise HTTPException(400,"You cannot report yourself")
        if reporter["caught_attempts"]>=2: raise HTTPException(409,"You have used both caught attempts")
        if not g["active_player_id"] or g["active_player_id"]!=target_id: raise HTTPException(409,"You can only report the active player")
        turn=c.execute("SELECT * FROM turns WHERE game_id=? AND player_id=? AND status IN ('active','submitted') ORDER BY id DESC LIMIT 1",
                       (g["id"],target_id)).fetchone()
        if not turn: raise HTTPException(409,"No active mission to report")
        dup=c.execute("SELECT 1 FROM reports WHERE turn_id=? AND reporter_id=?",(turn["id"],reporter["id"])).fetchone()
        if dup: raise HTTPException(409,"You already reported this mission")
        c.execute("UPDATE players SET caught_attempts=caught_attempts+1 WHERE id=?",(reporter["id"],))
        cur=c.execute("INSERT INTO reports(game_id,reporter_id,target_id,turn_id,created_at) VALUES(?,?,?,?,?)",
                      (g["id"],reporter["id"],target_id,turn["id"],time.time()))
        event(c,g["id"],f"{reporter['name']} reported {c.execute('SELECT name FROM players WHERE id=?',(target_id,)).fetchone()[0]} as caught. GM review pending.","report")
        return {"ok":True,"report_id":cur.lastrowid}

@app.post("/api/games/{code}/reports/{report_id}/resolve")
def resolve_report(code: str, report_id: int, body: ResolveReport, x_gm_pin: str = Header(default="")):
    with db() as c:
        g=game_by_code(c,code); gm_auth(g,x_gm_pin)
        r=c.execute("SELECT * FROM reports WHERE id=? AND game_id=?",(report_id,g["id"])).fetchone()
        if not r: raise HTTPException(404,"Report not found")
        if r["status"]!="pending": raise HTTPException(409,"Report already resolved")
        reporter=c.execute("SELECT * FROM players WHERE id=?",(r["reporter_id"],)).fetchone()
        target=c.execute("SELECT * FROM players WHERE id=?",(r["target_id"],)).fetchone()
        if body.approved:
            c.execute("UPDATE reports SET status='approved',resolved_at=? WHERE id=?",(time.time(),report_id))
            c.execute("UPDATE turns SET status='caught',resolved_at=? WHERE id=?",(time.time(),r["turn_id"]))
            c.execute("UPDATE games SET active_player_id=NULL,turn_deadline=NULL WHERE id=?",(g["id"],))
            event(c,g["id"],f"GM confirmed {target['name']} was caught. Their mission earns 0 points.","caught")
        else:
            wrong=reporter["wrong_catches"]+1
            penalty=1 if wrong>=2 else 0
            c.execute("UPDATE players SET wrong_catches=?,score=score-? WHERE id=?",(wrong,penalty,reporter["id"]))
            c.execute("UPDATE reports SET status='rejected',resolved_at=? WHERE id=?",(time.time(),report_id))
            event(c,g["id"],f"GM rejected {reporter['name']}'s caught report." + (" They lost 1 point after two wrong reports." if penalty else ""), "rejected")
        return {"ok":True,"approved":body.approved}

@app.post("/api/games/{code}/end")
def end_game(code: str, x_gm_pin: str = Header(default="")):
    with db() as c:
        g=game_by_code(c,code); gm_auth(g,x_gm_pin)
        c.execute("UPDATE games SET status='ended',active_player_id=NULL,turn_deadline=NULL WHERE id=?",(g["id"],))
        event(c,g["id"],"The Game Master ended the game.","system")
        return {"ok":True}

@app.post("/api/games/{code}/tasks")
def add_task(code: str, body: TaskAdd, x_gm_pin: str = Header(default="")):
    if body.phase not in ("before","after") or not body.description.strip(): raise HTTPException(400,"Enter a task and valid phase")
    with db() as c:
        g=game_by_code(c,code); gm_auth(g,x_gm_pin)
        cur=c.execute("INSERT INTO tasks(phase,description,category) VALUES(?,?,?)",
                      (body.phase,body.description.strip(),body.category.strip() or "custom"))
        event(c,g["id"],"GM added a custom mission to the library.","system")
        return {"ok":True,"task_id":cur.lastrowid}

@app.get("/api/health")
def health():
    return {"status":"ok","app":"Secret Mission"}
