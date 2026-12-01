# Between Us ♡ — Two games for two people

**Pick a Number:** `/` · **Puzzle Quest:** `/puzzle`

Both games support two players with invitation links, no email registration, and separate rooms. Puzzle Quest includes five cooperative stages, private split clues, shared chat, hints and synchronized progress.

## Run locally

```bash
python server.py
```

Open `http://localhost:8000/puzzle` and invite another browser session. For a local self-test, use a second incognito/private window so each player has an independent session token.

## Render settings

Keep the existing Render Python Web Service:
- Build: `python -m compileall -q .`
- Start: `python server.py`
- No extra dependencies

The service auto-deploys new commits to `main`. All six files should be in the repository ROOT: `server.py`, `index.html`, `questions.json`, `README.md`, `puzzle.html`, `puzzle_data.json`.

### Limitations
Rooms expire after 7 days without activity, and SQLite lives in `/tmp`. Render free hosting uses **ephemeral storage**, so rooms may be lost after a restart or redeploy. Invite links must be kept private. Anyone with the join link can occupy the second player slot. This is a private-link game, not a password-secured chat.
