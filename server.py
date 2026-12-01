"""Between Us: account-free, two-player relationship game. Python standard library only."""
import json
import gzip
import os
import random
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).parent
DB = Path(os.environ.get('DATABASE_PATH', '/tmp/between-us.sqlite3'))
DB.parent.mkdir(parents=True, exist_ok=True)
LOCK = threading.RLock()
CHANGED = threading.Condition(LOCK)
WATCH_TIMEOUT = 18
QUESTIONS = json.loads((ROOT / 'questions.json').read_text(encoding='utf-8'))
PUZZLES = json.loads((ROOT / 'puzzle_data.json').read_text(encoding='utf-8'))
with sqlite3.connect(DB) as db:
    db.execute('CREATE TABLE IF NOT EXISTS rooms (code TEXT PRIMARY KEY, data TEXT NOT NULL, updated INTEGER NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS puzzle_rooms (code TEXT PRIMARY KEY, data TEXT NOT NULL, updated INTEGER NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS hangman_rooms (code TEXT PRIMARY KEY, data TEXT NOT NULL, updated INTEGER NOT NULL)')


def store(code, room):
    room["revision"] = room.get("revision", 0) + 1
    with sqlite3.connect(DB) as db:
        db.execute('INSERT OR REPLACE INTO rooms VALUES (?, ?, ?)', (code, json.dumps(room), int(time.time())))


    CHANGED.notify_all()


def load(code):
    with sqlite3.connect(DB) as db:
        row = db.execute('SELECT data, updated FROM rooms WHERE code=?', (code,)).fetchone()
    if not row or time.time() - row[1] > 7 * 24 * 3600:
        raise ValueError('This room has expired or does not exist. Create a new room.')
    return json.loads(row[0])


def public(room, player):
    return {
        'players': room['players'], 'me': player, 'used': room['used'],
        'turn': room['turn'], 'active': room['active'], 'answers': room['answers'],
        'plans': room['plans'], 'question': room['board'][room['active']] if room['active'] is not None else None,
        'round': room['round'], 'revision': room.get('revision', 0),
    }


def puzzle_store(code, room):
    room["revision"] = room.get("revision", 0) + 1
    with sqlite3.connect(DB) as db:
        db.execute('INSERT OR REPLACE INTO puzzle_rooms VALUES (?, ?, ?)', (code, json.dumps(room), int(time.time())))


    CHANGED.notify_all()


def puzzle_load(code):
    with sqlite3.connect(DB) as db:
        row = db.execute('SELECT data, updated FROM puzzle_rooms WHERE code=?', (code,)).fetchone()
    if not row or time.time() - row[1] > 7 * 86400:
        raise ValueError('Puzzle room expired or not found. Create a new room.')
    return json.loads(row[0])


def puzzle_public(room, me):
    level = room['level']
    challenge = PUZZLES[level] if level < len(PUZZLES) else None
    return {
        'players': room['players'], 'me': me, 'level': level,
        'puzzle': {'title': challenge['title'], 'scene': challenge['scene'],
                   'clue': challenge['clues'][me]} if challenge else None,
        'messages': room['messages'][-50:], 'hint': room['hint'],
        'feedback': room['feedback'], 'revision': room.get('revision', 0),
    }


def puzzle_action(request):
    action = request.get('action')
    name = str(request.get('name', '')).strip()[:32]
    if action == 'create':
        if not name:
            raise ValueError('Please enter your nickname.')
        code, token = secrets.token_urlsafe(18), secrets.token_urlsafe(32)
        room = {'players': [name], 'tokens': [token], 'level': 0,
                'messages': [], 'hint': '', 'feedback': ''}
        puzzle_store(code, room)
        return {'code': code, 'token': token, 'state': puzzle_public(room, 0)}
    code = request.get('code')
    if not isinstance(code, str) or not 12 <= len(code) <= 64:
        raise ValueError('Invalid puzzle invitation link.')
    room = puzzle_load(code)
    if action == 'join':
        if len(room['players']) >= 2:
            raise ValueError('This puzzle room already has two players.')
        if not name:
            raise ValueError('Please enter your nickname.')
        token = secrets.token_urlsafe(32)
        room['players'].append(name)
        room['tokens'].append(token)
        puzzle_store(code, room)
        return {'code': code, 'token': token, 'state': puzzle_public(room, 1)}
    token = request.get('token')
    if not isinstance(token, str) or token not in room['tokens']:
        raise ValueError('Player session not recognized. Please use your original browser tab.')
    me = room['tokens'].index(token)
    if action == 'state':
        return puzzle_public(room, me)
    if action == 'chat':
        message = str(request.get('message', '')).strip()[:300]
        if not message:
            raise ValueError('Enter a message.')
        room['messages'].append({'by': room['players'][me], 'text': message})
        room['messages'] = room['messages'][-50:]
    elif action in ('solve', 'hint'):
        if len(room['players']) < 2 or room['level'] >= len(PUZZLES):
            raise ValueError('Both players must join before solving puzzles.')
        challenge = PUZZLES[room['level']]
        if action == 'hint':
            room['hint'] = challenge['hint']
        else:
            answer = str(request.get('answer', '')).strip().upper()
            normalized = ''.join(c for c in answer if c.isalnum() and c.isascii())
            if not normalized:
                raise ValueError('Enter your solution.')
            if normalized == challenge['answer']:
                room['level'] += 1
                room['feedback'] = 'Unlocked! Great teamwork. ♡' if room['level'] < len(PUZZLES) else 'Congratulations! You solved every mystery together.'
                room['hint'] = ''
            else:
                room['feedback'] = 'Not quite — combine both clues and try again!'
    elif action == 'restart':
        if len(room['players']) < 2 or room['level'] < len(PUZZLES):
            raise ValueError('Complete your current adventure first.')
        room['level'] = 0
        room['messages'] = []
        room['hint'] = ''
        room['feedback'] = ''
    else:
        raise ValueError('Unknown puzzle action.')
    puzzle_store(code, room)
    return puzzle_public(room, me)


# Hangman: secret words never leave the server until the round finishes.
HANGMAN_MAX_MISSES = 6

def hang_store(code, room):
    room["revision"] = room.get("revision", 0) + 1
    with sqlite3.connect(DB) as db:
        db.execute('INSERT OR REPLACE INTO hangman_rooms VALUES (?, ?, ?)', (code, json.dumps(room), int(time.time())))

    CHANGED.notify_all()


def hang_load(code):
    with sqlite3.connect(DB) as db:
        row = db.execute('SELECT data, updated FROM hangman_rooms WHERE code=?', (code,)).fetchone()
    if not row or time.time()-row[1] > 7*86400:
        raise ValueError('Hangman room not found or expired.')
    return json.loads(row[0])

def hang_public(room, me):
    word, guesses, result = room['word'], room['guesses'], room['result']
    mask = ''.join(c if not c.isalpha() or c in guesses or result else '_' for c in word)
    return {'players':room['players'], 'me':me, 'setter':room['setter'], 'guesser':1-room['setter'],
            'round':room['round'], 'phase':'waiting' if len(room['players'])<2 else ('setting' if not word else 'playing' if not result else 'finished'),
            'masked':mask if word else '', 'letters':guesses, 'misses':room['misses'],
            'maxMisses':HANGMAN_MAX_MISSES, 'result':result, 'word':word if result else None,
            'hint':room['hint'] if word and (room.get('hint_used', False) or bool(result)) else '',
            'hintAvailable': bool(word and not result and room['misses']==HANGMAN_MAX_MISSES-1 and not room.get('hint_used', False)),
            'hintUsed':room.get('hint_used', False),
            'reward':room.get('reward', '') if result else '',
            'scores':room['scores'], 'revision':room.get('revision', 0)}

def hang_action(req):
    action = req.get('action')
    name = str(req.get('name','')).strip()[:32]
    if action == 'create':
        if not name: raise ValueError('Enter your nickname.')
        code,token=secrets.token_urlsafe(18),secrets.token_urlsafe(32)
        room={'players':[name],'tokens':[token],'setter':0,'word':'','hint':'','guesses':[],
              'misses':0,'result':'','round':1,'scores':[0,0], 'hint_used':False,'reward':''}
        hang_store(code,room)
        return {'code':code,'token':token,'state':hang_public(room,0)}
    code=req.get('code')
    if not isinstance(code,str) or not 12<=len(code)<=64: raise ValueError('Invalid invitation link.')
    room=hang_load(code)
    if action=='join':
        if len(room['players'])>=2: raise ValueError('This room already has two players.')
        if not name: raise ValueError('Enter your nickname.')
        token=secrets.token_urlsafe(32)
        room['players'].append(name);room['tokens'].append(token)
        hang_store(code,room)
        return {'code':code,'token':token,'state':hang_public(room,1)}
    token=req.get('token')
    if not isinstance(token,str) or token not in room['tokens']: raise ValueError('Player session not recognized.')
    me=room['tokens'].index(token)
    if action=='state': return hang_public(room,me)
    if len(room['players'])!=2: raise ValueError('Waiting for your partner to join.')
    if action=='set':
        if me!=room['setter'] or room['word']: raise ValueError('You cannot set a word right now.')
        word=str(req.get('word','')).strip().upper()
        if not 2<=len(word)<=24 or not all(c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ -' for c in word) or not any(c.isalpha() for c in word):
            raise ValueError('Use 2–24 characters: English letters, spaces and hyphens.')
        hint=str(req.get('hint','')).strip()[:100]
        if not hint:
            raise ValueError('Add a short hint so your partner can request it on their final chance.')
        room.update(word=word,hint=hint,guesses=[],misses=0,result='',hint_used=False,reward='')
    elif action=='request_hint':
        if me==room['setter'] or not room['word'] or room['result']:
            raise ValueError('Only the guesser can request a hint during an active round.')
        if room['misses'] != HANGMAN_MAX_MISSES - 1 or room.get('hint_used', False):
            raise ValueError('You can request one hint only when exactly one chance remains.')
        room['hint_used'] = True
    elif action=='guess':
        if me==room['setter'] or not room['word'] or room['result']: raise ValueError('Only the guesser can pick letters.')
        letter=str(req.get('letter','')).upper()
        if len(letter)!=1 or letter not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ': raise ValueError('Choose one letter A–Z.')
        if letter in room['guesses']: raise ValueError('This letter was already picked.')
        room['guesses'].append(letter)
        if letter not in room['word']: room['misses']+=1
        if all(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' or c in room['guesses'] for c in room['word']):
            room['result']='won'
            points = 1 if room.get('hint_used', False) else 2
            room['scores'][me] += points
            room['reward'] = '🏅 Clue Catcher · +1 heart point' if room.get('hint_used', False) else '🏆 Word Wizard · +2 heart points'
        elif room['misses']>=HANGMAN_MAX_MISSES:
            room['result']='lost'
            room['scores'][room['setter']]+=1
            room['reward']='🏆 Secret Keeper · +1 heart point'
    elif action=='next':
        if not room['result']: raise ValueError('Complete this round first.')
        room.update(setter=1-room['setter'],word='',hint='',guesses=[],misses=0,result='',hint_used=False,reward='',round=room['round']+1)
    else: raise ValueError('Unknown action.')
    hang_store(code,room)
    return hang_public(room,me)


# Long-polling: a player waits for a change instead of requesting the full room every second.
# Condition.wait_for releases LOCK while waiting, so other players can make moves.
def watch_room(path, request):
    code, token = request.get('code'), request.get('token')
    if not isinstance(code, str) or not 12 <= len(code) <= 64:
        raise ValueError('Invalid room invitation.')
    if not isinstance(token, str):
        raise ValueError('Player session not recognized.')
    load_fn, public_fn = {
        '/api': (load, public),
        '/puzzle-api': (puzzle_load, puzzle_public),
        '/hangman-api': (hang_load, hang_public),
    }[path]
    with CHANGED:
        room = load_fn(code)
        if token not in room['tokens']:
            raise ValueError('Player session not recognized.')
        rev = request.get('revision')
        if type(rev) is not int:
            rev = -1
        def changed():
            return load_fn(code).get('revision', 0) != rev
        if not changed():
            CHANGED.wait_for(changed, timeout=WATCH_TIMEOUT)
        room = load_fn(code)
        return public_fn(room, room['tokens'].index(token))

class Handler(BaseHTTPRequestHandler):
    def respond(self, payload, status=200, content_type='application/json'):
        data = json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode('utf-8') if content_type == 'application/json' else payload
        can_gzip = 'gzip' in self.headers.get('Accept-Encoding', '').lower() and len(data) >= 700
        if can_gzip:
            data = gzip.compress(data, compresslevel=5)
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'private, max-age=300' if content_type.startswith('text/html') else 'no-store')
        if can_gzip:
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('Vary', 'Accept-Encoding')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'self'")
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The browser may cancel a pending watch on tab close.

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/hangman':
            return self.respond((ROOT / 'hangman.html').read_bytes(), content_type='text/html; charset=utf-8')
        if path == '/puzzle':
            return self.respond((ROOT / 'puzzle.html').read_bytes(), content_type='text/html; charset=utf-8')
        if path == '/health':
            return self.respond({'ok': True})
        if path == '/':
            return self.respond((ROOT / 'index.html').read_bytes(), content_type='text/html; charset=utf-8')
        return self.respond({'error': 'Not found'}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ('/api', '/puzzle-api', '/hangman-api'):
            return self.respond({'error': 'Not found'}, 404)
        try:
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                return self.respond({'error': 'JSON requests only'}, 415)
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 8192:
                return self.respond({'error': 'Invalid request size'}, 413)
            request = json.loads(self.rfile.read(length))
            action = request.get('action')
            name = str(request.get('name', '')).strip()[:32]
            if action == 'watch':
                return self.respond(watch_room(path, request))
            with LOCK:
                if path == '/puzzle-api':
                    return self.respond(puzzle_action(request))
                if path == '/hangman-api':
                    return self.respond(hang_action(request))
                if action == 'create':
                    if not name:
                        raise ValueError('Please enter a nickname.')
                    code, token = secrets.token_urlsafe(16), secrets.token_urlsafe(32)
                    room = {'players': [name], 'tokens': [token], 'board': random.sample(QUESTIONS, 25),
                            'used': [], 'turn': 0, 'active': None, 'answers': [], 'plans': [], 'round': 1}
                    store(code, room)
                    return self.respond({'code': code, 'token': token, 'state': public(room, 0)})

                code = request.get('code')
                if not isinstance(code, str) or not 12 <= len(code) <= 64:
                    raise ValueError('Invalid invitation link.')
                room = load(code)
                if action == 'join':
                    if len(room['players']) >= 2:
                        raise ValueError('This room already has two players.')
                    if not name:
                        raise ValueError('Please enter a nickname.')
                    token = secrets.token_urlsafe(32)
                    room['players'].append(name)
                    room['tokens'].append(token)
                    store(code, room)
                    return self.respond({'code': code, 'token': token, 'state': public(room, 1)})

                token = request.get('token')
                if not isinstance(token, str) or token not in room['tokens']:
                    raise ValueError('This player session is invalid. Rejoin using a new invitation.')
                me = room['tokens'].index(token)
                active = room['active']
                if action == 'pick':
                    number = request.get('number')
                    if (len(room['players']) != 2 or me != room['turn'] or active is not None or
                            type(number) is not int or not 0 <= number < 25 or number in room['used']):
                        raise ValueError('You cannot choose this number right now.')
                    room['active'] = number
                elif action in ('answer', 'skip'):
                    if active is None or len(room['players']) != 2 or me != room['turn']:
                        raise ValueError('It is not your question to answer.')
                    answer = str(request.get('answer', '')).strip()[:2000]
                    if action == 'answer' and not answer:
                        raise ValueError('Write an answer or choose Answered aloud.')
                    room['answers'].append({'question': room['board'][active], 'answer': answer if action == 'answer' else 'Skipped', 'player': room['players'][me]})
                    room['used'].append(active)
                    room['active'] = None
                    room['turn'] = 1 - me
                elif action == 'save':
                    plan = str(request.get('plan', '')).strip()[:300]
                    if not plan:
                        raise ValueError('Describe your adventure first.')
                    room['plans'].append({'text': plan, 'by': room['players'][me]})
                elif action == 'reset':
                    if active is not None or len(room['players']) < 2:
                        raise ValueError('Finish the current question first.')
                    room['board'] = random.sample(QUESTIONS, 25)
                    room['used'] = []
                    room['turn'] = 0
                    room['round'] += 1
                elif action != 'state':
                    raise ValueError('Unknown action.')
                if action != 'state':
                    store(code, room)
                return self.respond(public(room, me))
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            return self.respond({'error': str(error)}, 400)
        except Exception:
            return self.respond({'error': 'Server error. Please try again.'}, 500)

    def log_message(self, format, *args):
        return


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', '8000'))), Handler).serve_forever()
