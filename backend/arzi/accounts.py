"""Officer accounts (v0.5): a login with a role and an office, instead of one shared token.

Passwords are stored only as PBKDF2-SHA256 hashes with a random salt (Python's hashlib, no extra dependency). A login
returns a signed session token that expires after ARZI_SESSION_HOURS (12 by default); the secret that signs it is
ARZI_SESSION_SECRET, or a random key kept in the cache folder. Roles:
  district  the district grievance cell (nodal officer): every office, routes complaints in review, may view any desk
  desk      one office: sees and changes only its own issues; its desk comes from the account, not from a choice
  admin     as district
Demo accounts (password arzi-demo) are created on first start unless ARZI_DEMO_ACCOUNTS=0, and are marked as demo
wherever they appear. Add real ones with: python -m arzi.accounts add USERNAME --name "..." --role desk --office ID
Citizens never log in, and other systems use API keys."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

ITERATIONS = 200_000
ROLES = ('district', 'desk', 'admin')
DEMO_PASSWORD = 'arzi-demo'
DEMO = [('nodal', 'Nodal officer (demo)', 'district', None),
        ('mvvnl', 'MVVNL desk officer (demo)', 'desk', 'mvvnl_lko'),
        ('jalkal', 'Jal Kal desk officer (demo)', 'desk', 'jalkal_lko'),
        ('nagarnigam', 'Nagar Nigam engineering desk officer (demo)', 'desk', 'nn_lko_engineering')]


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, ITERATIONS)
    return f'pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}'


def check_password(password: str, stored: str) -> bool:
    try:
        _algo, iterations, salt, dk = stored.split('$')
        calc = hashlib.pbkdf2_hmac('sha256', password.encode(), base64.b64decode(salt), int(iterations))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


_DUMMY: list[str] = []


def check_unknown_user(password: str) -> bool:
    """Spend the same time on an unknown username as on a known one, so login timing does not reveal usernames."""
    if not _DUMMY:
        _DUMMY.append(hash_password(secrets.token_hex(8)))
    check_password(password, _DUMMY[0])
    return False


class Sessions:
    """Signed, expiring session tokens: base64(json{u, iat, exp}).hex(hmac-sha256). Logging out sets the officer's
    sessions_from, which ends every token issued before it."""

    def __init__(self, secret: bytes, hours: float = 12.0):
        self.secret, self.hours = secret, hours

    def _sign(self, body: str) -> str:
        return hmac.new(self.secret, body.encode(), hashlib.sha256).hexdigest()

    def issue(self, username: str) -> tuple[str, int]:
        t = time.time()
        exp = int(t + self.hours * 3600)
        body = base64.urlsafe_b64encode(json.dumps({'u': username, 'iat': t, 'exp': exp}).encode()).decode().rstrip('=')
        return f'{body}.{self._sign(body)}', exp

    def verify(self, token: str | None) -> dict | None:
        """The token's contents if its signature is right and it has not expired, else None."""
        body, _, sig = (token or '').rpartition('.')
        if not body or not hmac.compare_digest(self._sign(body), sig):
            return None
        try:
            data = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))
        except ValueError:
            return None
        return data if isinstance(data, dict) and data.get('exp', 0) > time.time() and data.get('u') else None


def main() -> None:
    import argparse
    from .config import Settings
    from .service import ArziService
    ap = argparse.ArgumentParser(description='Manage officer accounts')
    sub = ap.add_subparsers(dest='cmd', required=True)
    add = sub.add_parser('add')
    add.add_argument('username')
    add.add_argument('--name', required=True)
    add.add_argument('--role', choices=ROLES, required=True)
    add.add_argument('--office', default=None, help='office_id, required for a desk')
    sub.add_parser('list')
    pw_cmd = sub.add_parser('passwd', help='set a new password (this also ends the account\'s sessions)')
    pw_cmd.add_argument('username')
    off = sub.add_parser('disable', help='turn an account off (for example, the demo accounts)')
    off.add_argument('username')
    a = ap.parse_args()
    svc = ArziService(Settings())
    import getpass
    if a.cmd == 'add':
        print(svc.add_account(a.username, a.name, a.role, a.office, getpass.getpass('Password (at least 10 characters): ')))
    elif a.cmd == 'passwd':
        print(svc.set_password(a.username, getpass.getpass('New password (at least 10 characters): ')))
    elif a.cmd == 'disable':
        print(svc.disable_account(a.username))
    else:
        for acc in svc.list_accounts():
            print(acc)


if __name__ == '__main__':
    main()
