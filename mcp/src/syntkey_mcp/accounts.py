"""Invitation-only beta accounts, one Master credential per account, durable OAuth."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from pathlib import Path


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Accounts:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path)
        os.chmod(path, 0o600)
        self.db.executescript('''
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, login TEXT UNIQUE NOT NULL,
                salt TEXT NOT NULL, password TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS invitations(hash TEXT PRIMARY KEY, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, user TEXT NOT NULL REFERENCES users(id), expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS pairing(hash TEXT PRIMARY KEY, user TEXT NOT NULL REFERENCES users(id), expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS devices(hash TEXT PRIMARY KEY, user TEXT UNIQUE NOT NULL REFERENCES users(id));
            CREATE TABLE IF NOT EXISTS oauth(kind TEXT NOT NULL, key TEXT NOT NULL, body TEXT NOT NULL,
                expires REAL, PRIMARY KEY(kind,key));
            CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY, count INTEGER NOT NULL, expires REAL NOT NULL);
        ''')

    @staticmethod
    def password_hash(password: str, salt: str) -> str:
        return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()

    def limited(self, key: str, limit: int, period: int = 60) -> bool:
        now = time.time()
        self.db.execute('DELETE FROM attempts WHERE expires <= ?', (now,))
        key = digest(key)
        self.db.execute('INSERT INTO attempts VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1', (key, now + period))
        count = self.db.execute('SELECT count FROM attempts WHERE key=?', (key,)).fetchone()[0]
        self.db.commit()
        return count > limit

    def invite(self) -> str:
        token = secrets.token_urlsafe(32)
        self.db.execute('DELETE FROM invitations WHERE expires <= ?', (time.time(),))
        self.db.execute('INSERT INTO invitations VALUES (?,?)', (digest(token), time.time() + 7 * 86400))
        self.db.commit()
        return token

    def join(self, invite: str, login: str, password: str) -> str:
        login = login.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{2,47}', login):
            raise ValueError('Use 3–48 letters, numbers, dots, underscores or hyphens for your username.')
        if not 12 <= len(password) <= 256:
            raise ValueError('Use a password with 12–256 characters.')
        if not self.db.execute('SELECT 1 FROM invitations WHERE hash=? AND expires>?', (digest(invite), time.time())).fetchone():
            raise ValueError('Invitation expired or already used. Request a new invitation.')
        user, salt = str(uuid.uuid4()), secrets.token_hex(16)
        encoded = self.password_hash(password, salt)
        try:
            with self.db:
                self.db.execute('INSERT INTO users(id,login,salt,password) VALUES (?,?,?,?)', (user, login, salt, encoded))
                self.db.execute('DELETE FROM invitations WHERE hash=?', (digest(invite),))
        except sqlite3.IntegrityError:
            raise ValueError('Choose a different username.') from None
        return user

    def authenticate(self, login: str, password: str) -> str | None:
        login = login.strip().lower()
        if self.limited('login:' + login, 10, 300) or len(password) > 256:
            return None
        row = self.db.execute('SELECT id,salt,password,active FROM users WHERE login=?', (login,)).fetchone()
        salt = row[1] if row else '00' * 16
        encoded = self.password_hash(password, salt)
        if row and row[3] and hmac.compare_digest(encoded, row[2]):
            return row[0]
        return None

    def active(self, user: str) -> bool:
        return bool(self.db.execute('SELECT 1 FROM users WHERE id=? AND active=1', (user,)).fetchone())

    def session(self, user: str) -> str:
        token = secrets.token_urlsafe(32)
        self.db.execute('DELETE FROM sessions WHERE expires<=?', (time.time(),))
        self.db.execute('INSERT INTO sessions VALUES (?,?,?)', (digest(token), user, time.time() + 43200))
        self.db.commit()
        return token

    def session_user(self, token: str) -> str | None:
        row = self.db.execute('SELECT user FROM sessions WHERE hash=? AND expires>?', (digest(token), time.time())).fetchone()
        return row[0] if row and self.active(row[0]) else None

    def logout(self, token: str):
        self.db.execute('DELETE FROM sessions WHERE hash=?', (digest(token),))
        self.db.commit()

    def pairing_code(self, user: str) -> str:
        code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(10))
        self.db.execute('DELETE FROM pairing WHERE user=? OR expires<=?', (user, time.time()))
        self.db.execute('INSERT INTO pairing VALUES (?,?,?)', (digest(code), user, time.time() + 600))
        self.db.commit()
        return code

    def claim(self, code: str) -> tuple[str, str]:
        code = code.replace('-', '').replace(' ', '').upper()
        row = self.db.execute('SELECT user FROM pairing WHERE hash=? AND expires>?', (digest(code), time.time())).fetchone()
        if not row or not self.active(row[0]):
            raise ValueError('Code expired or already used. Generate a new code in your SyntKey account.')
        user = row[0]
        key = secrets.token_urlsafe(32)
        with self.db:
            self.db.execute('DELETE FROM pairing WHERE user=?', (user,))
            self.db.execute('DELETE FROM devices WHERE user=?', (user,))
            self.db.execute('INSERT INTO devices VALUES (?,?)', (digest(key), user))
        return user, key

    def device_user(self, key: str) -> str | None:
        row = self.db.execute('SELECT user FROM devices WHERE hash=?', (digest(key),)).fetchone()
        return row[0] if row and self.active(row[0]) else None

    def revoke_device(self, user: str):
        self.db.execute('DELETE FROM devices WHERE user=?', (user,))
        self.db.execute('DELETE FROM pairing WHERE user=?', (user,))
        self.db.commit()

    def manage_user(self, login: str, *, password: str | None = None, disable: bool = False):
        row = self.db.execute('SELECT id FROM users WHERE login=?', (login.strip().lower(),)).fetchone()
        if not row:
            raise ValueError('Unknown username.')
        user = row[0]
        if password is not None and not 12 <= len(password) <= 256:
            raise ValueError('Use a password with 12–256 characters.')
        with self.db:
            if password is not None:
                salt = secrets.token_hex(16)
                self.db.execute('UPDATE users SET salt=?,password=? WHERE id=?',
                    (salt, self.password_hash(password, salt), user))
            if disable:
                self.db.execute('UPDATE users SET active=0 WHERE id=?', (user,))
            for table in ('sessions', 'pairing', 'devices'):
                self.db.execute(f'DELETE FROM {table} WHERE user=?', (user,))
            self.db.execute("DELETE FROM oauth WHERE kind IN ('access','refresh') AND json_extract(body, '$.subject')=?", (user,))

    def oauth_put(self, kind: str, key: str, body: dict, expires: float | None = None):
        self.db.execute('INSERT OR REPLACE INTO oauth VALUES (?,?,?,?)', (kind, digest(key), json.dumps(body), expires))
        self.db.commit()

    def oauth_get(self, kind: str, key: str, *, consume: bool = False) -> dict | None:
        row = self.db.execute('SELECT body,expires FROM oauth WHERE kind=? AND key=?', (kind, digest(key))).fetchone()
        if consume or (row and row[1] is not None and row[1] <= time.time()):
            self.oauth_delete(kind, key)
        return json.loads(row[0]) if row and (row[1] is None or row[1] > time.time()) else None

    def oauth_delete(self, kind: str, key: str):
        self.db.execute('DELETE FROM oauth WHERE kind=? AND key=?', (kind, digest(key)))
        self.db.commit()

    def oauth_count(self, kind: str) -> int:
        self.db.execute('DELETE FROM oauth WHERE expires IS NOT NULL AND expires<=?', (time.time(),))
        self.db.commit()
        return self.db.execute('SELECT COUNT(*) FROM oauth WHERE kind=?', (kind,)).fetchone()[0]

    def close(self):
        self.db.close()
