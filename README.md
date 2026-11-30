# Between Us ♡

A lightweight, account-free, two-person game using the Python standard library.

## Run locally

```bash
python server.py
```

Open `http://localhost:8000` on a device, create a room, then open the invitation link in a private browser window to test the second player. The second person clicks **Accept invitation**, and the board unlocks for both people.

## Render deployment

- Runtime: **Python**
- Build command: `python -m compileall -q .`
- Start command: `python server.py`
- Health check: `/health`
- Set `WEB_CONCURRENCY=1` if offered (this is a single-process SQLite app).

This prototype uses a local SQLite database at `/tmp/between-us.sqlite3`. The free hosting instance may restart or sleep, and its local data may be lost on restart or redeployment. For long-term persistence, use a managed database. No player email or password is required.

Room links are bearer invitations; only share them with intended players. The first two participants occupy the only available player slots.
