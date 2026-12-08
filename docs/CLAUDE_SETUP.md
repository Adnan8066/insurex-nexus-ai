# Claude Code setup for InsureX Nexus AI

How the Claude Code setup on this project is organised, and how a teammate gets the same
setup on their machine.

## The structure

```
InsureX Nexus AI/                      (in git: everyone gets these with git pull)
├── CLAUDE.md                          Project context Claude reads every session:
│                                      US auto scope, "answer from the project" rule,
│                                      synthetic-data caveat, layout, commands, git rules
├── .claude/
│   └── launch.json                    Dev servers for the app's Browser pane:
│                                      backend (Django, port 8000), frontend (Vite, 3000)
└── docs/CLAUDE_SETUP.md               This file

C:\Users\<you>\.claude\                (personal: NOT in git, each person has their own)
├── projects\<project>\memory\         Claude's memory for this project (MEMORY.md + notes)
├── skills\synced\                     Skills synced from the claude.ai organization
└── plugins\                           Plugins enabled for the account (e.g. GitHub)
```

What lives where:

| Part | Shared via git? | How a teammate gets it |
|---|---|---|
| `CLAUDE.md` (project rules and context) | Yes | `git pull` |
| `.claude/launch.json` (run backend/frontend) | Yes | `git pull`; needs the venv and `npm install` below |
| Memory (`MEMORY.md` + notes) | No | Not needed: everything team-relevant from it is in `CLAUDE.md` |
| Skills (docx, pdf, pptx, xlsx, docs, browser, deep-research, …) | No | Sign in to Claude with the same organization; they sync automatically |
| GitHub plugin | No | Enable it in Claude, and sign in to GitHub (`gh auth login`) |

The project has no custom skills or slash commands of its own; the skills in use are
the organization's standard ones.

## Setup on a new machine

1. Get the code and the latest changes:
   ```powershell
   git clone https://github.com/Adnan8066/insurex-nexus-ai.git "D:\InsureX Nexus AI"
   cd "D:\InsureX Nexus AI"; git pull origin main
   ```
2. Backend venv (the path `launch.json` expects):
   ```powershell
   cd backend\django_backend
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   copy .env.example .env
   .\.venv\Scripts\python.exe manage.py migrate
   .\.venv\Scripts\python.exe manage.py load_demo --reset
   ```
3. Frontend:
   ```powershell
   cd ..\..\frontend; npm install
   ```
4. Open the folder in the Claude desktop app (Code tab), signed in with the same
   organization. Claude reads `CLAUDE.md` on its own, and asking it to "run the app"
   uses `.claude/launch.json`.
5. Optional: `gh auth login` so Claude can work with GitHub (pull requests, issues).

## Not in git (copy separately if needed)

- `backend/data/us/lumora_full` — full Lumora data for retraining and `benchmark_triage`.
  Regenerate it with the vendored generator in `backend/data/us/`, or copy the folder.
- `db.sqlite3` and `.env` — each machine has its own.
