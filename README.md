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

## Hangman ♡ (new)
Visit `/hangman`. Create a private room, share the invitation link, and wait for the second player. One player enters a secret word and optional hint; the other guesses letters. Matching letters reveal all positions; wrong guesses add body parts to the drawing. After six incorrect letters the setter wins; after revealing every letter the guesser wins. Click **Switch roles & play again** to alternate who picks the word. No login required.

Hangman API endpoint: `/hangman-api`. Game state is stored in the same temporary SQLite database as the other modes. Rooms will not survive loss of Render's ephemeral disk.

## Low-bandwidth optimization

This version uses **server-side long polling** (up to 18 seconds per request) instead of fixed 1–1.4-second polling. A waiting request returns as soon as the other player makes a move, providing near-immediate synchronized updates when both are connected. This cuts idle request frequency from roughly 43–60 requests/minute per player to around 3–4 requests/minute. It also compresses larger responses with gzip, stops checking while the browser tab is hidden, and needs no external JS/CSS dependencies.

Keep a **single Python server instance** while using SQLite and an in-process change notification. Persistent storage and multi-instance synchronization would require a dedicated database/message broker if the project grows. Render's free tier can spin down after inactivity; application optimizations cannot eliminate the resulting cold-start delay. To avoid cold starts later, use an always-on hosting plan and persistent database.
