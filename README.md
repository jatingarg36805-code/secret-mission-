# Secret Mission — deployable starter

A mobile-friendly multiplayer dinner-party mission game built with FastAPI, SQLite and vanilla HTML/CSS/JavaScript.

## Included
- Create a room and receive a room code plus GM PIN.
- Players join from their phones, including after the game starts.
- Rejoin by using the same name and room code (starter implementation).
- Before Dinner and After Dinner phases, manually started by GM.
- GM starts a random player turn and sets the timer duration.
- Random mission assignment with no repeats until the phase/task pool is exhausted (then reuse is possible).
- Player reports task completion; GM sees the submission and resolves pending caught reports first.
- GM confirms completion (+1) or marks the mission caught (0).
- Other players can report the active player as caught; GM approves/rejects.
- Each player has two caught reports per game. Every rejected report increments wrong reports; the second rejected report deducts 1 point.
- Public activity feed announces mission completion without revealing the mission text.
- Add custom missions to either phase.
- GM manually ends the game.

## Run locally
```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload
```
Open http://127.0.0.1:8000

Default GM PIN is generated at room creation and shown once. Save it.

## Deploy
This project includes `render.yaml` for Render.
1. Create a GitHub account and a new repository.
2. Upload the contents of this folder to the repository.
3. In Render, choose New > Blueprint and connect the repository.
4. Deploy the service.
5. Open the Render URL on your phone and share the room code with players.

## Important limitations of this starter
- SQLite is used for simplicity. Free web hosting filesystems may be temporary; game data can disappear after a restart/redeploy. For persistent public use, connect PostgreSQL or a persistent disk.
- This is a starter MVP, not a hardened commercial service. Add stronger GM/player authentication, rate limiting, database migrations, HTTPS-only production settings, backups, and privacy controls before public launch.
- Timer deadline is stored on the server, but this starter does not yet auto-expire turns or enforce the countdown in the UI.
- Rejoin currently uses the same room code and player name. Use unique names in each room; production version should use a secure reconnect link/session.
- Public join is enabled even after a game starts. GM should decide whether late joiners are eligible for a turn.
- Real-time updates use 2.5-second polling rather than WebSockets to keep deployment simple.
- Caught reports are only allowed against the currently active player and each reporter can report a given active turn once.
- Completion requires GM confirmation after pending caught reports are resolved. This is a safety checkpoint to prevent a caught mission receiving a point.
