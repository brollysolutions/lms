"""Update the existing Docker Compose deployment for student.digitalbrolly.com."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from getpass import getpass
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen


DOMAIN = 'student.digitalbrolly.com'
PORT = '3840'
BACKUP = '''
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory

source_uri = Path(os.environ['DJANGO_DB_PATH']).resolve().as_uri() + '?mode=ro'
with TemporaryDirectory() as directory:
    snapshot = Path(directory) / 'db.sqlite3'
    with closing(sqlite3.connect(source_uri, uri=True, timeout=30)) as source, closing(sqlite3.connect(snapshot)) as target:
        source.backup(target)
        if target.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise RuntimeError('SQLite backup failed its integrity check.')
    with snapshot.open('rb') as stream:
        shutil.copyfileobj(stream, sys.stdout.buffer)
'''
ADMIN_SETUP = '''
import json
import os
import sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

import django
django.setup()

from accounts.models import User
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.validators import validate_email
from django.db import transaction

data = json.load(sys.stdin)
email = data['email']
pin = data['pin']
validate_email(email)
with transaction.atomic():
    admin = User.objects.select_for_update().get(role='admin', is_active=True)
    if User.objects.exclude(pk=admin.pk).filter(email__iexact=email).exists():
        raise SystemExit('The new admin email already belongs to another account.')
    if data['update']:
        if not check_password(pin, settings.LMS_ADMIN_PIN_HASH):
            raise SystemExit('The running API did not load the new admin PIN hash.')
        admin.email = email
        admin.set_unusable_password()
        admin.save(update_fields=['email', 'password'])
    else:
        print(make_password(pin))
'''


def output(*command):
    return subprocess.check_output(command, text=True).strip()


def student_project(root):
    template = (
        '{{index .Config.Labels "com.docker.compose.project"}}\t'
        '{{index .Config.Labels "com.docker.compose.project.working_dir"}}\t'
        '{{json .NetworkSettings.Ports}}'
    )
    candidates = output('docker', 'ps', '-q', '--filter', 'label=com.docker.compose.service=web')
    for container in candidates.splitlines():
        project, directory, bindings = output('docker', 'inspect', '--format', template, container).split('\t')
        if any(entry['HostIp'] == '127.0.0.1' and entry['HostPort'] == PORT
               for entry in (json.loads(bindings).get('8080/tcp') or [])):
            if not project or Path(directory).resolve() != root:
                raise SystemExit(f'Run this script in the existing student stack checkout: {directory}')
            return project
    raise SystemExit(f'Could not find the existing student stack on 127.0.0.1:{PORT}.')


def backup_database(compose, root):
    directory = root / 'backups'
    directory.mkdir(mode=0o700, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    snapshot = directory / f'student-before-deploy-{timestamp}.sqlite3'
    pending = tempfile.NamedTemporaryFile(dir=directory, suffix='.sqlite3', delete=False)
    temporary = Path(pending.name)
    try:
        with pending:
            subprocess.run([*compose, 'exec', '-T', 'api', 'python', '-c', BACKUP],
                           stdout=pending, check=True)
        with closing(sqlite3.connect(temporary.as_uri() + '?mode=ro', uri=True)) as db:
            if db.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise RuntimeError('The copied SQLite backup failed its integrity check.')
        temporary.replace(snapshot)
    finally:
        temporary.unlink(missing_ok=True)
    return snapshot


def verify(base, headers=None):
    with urlopen(Request(base + '/api/health/', headers=headers or {}), timeout=15) as response:
        if json.load(response).get('status') != 'ok':
            raise RuntimeError(f'API health check failed at {base}.')
    with urlopen(Request(base + '/admin', headers=headers or {}), timeout=15) as response:
        if 'noindex' not in response.headers.get('X-Robots-Tag', '') or b'id="root"' not in response.read():
            raise RuntimeError(f'Admin workspace check failed at {base}/admin.')


def read_admin_credentials():
    if not sys.stdin.isatty():
        raise SystemExit('Run --update-admin in an interactive server terminal.')
    email = input('New admin email: ').strip().lower()
    pin = getpass('New admin PIN: ')
    if not pin.isascii() or not pin.isdigit() or not 5 <= len(pin) <= 32:
        raise SystemExit('Enter a PIN with 5 to 32 digits.')
    if pin != getpass('Confirm new admin PIN: '):
        raise SystemExit('The PINs did not match.')
    return {'email': email, 'pin': pin}


def admin_setup(compose, credentials, *, update):
    result = subprocess.run([*compose, 'exec', '-T', 'api', 'python', '-c', ADMIN_SETUP],
                            input=json.dumps({**credentials, 'update': update}), text=True,
                            stdout=subprocess.PIPE, check=True)
    return result.stdout.strip()


def store_admin_hash(path, encoded):
    if not encoded.startswith('pbkdf2_sha256$') or any(char in encoded for char in "'\r\n"):
        raise RuntimeError('The API returned an unexpected PIN hash.')
    content = path.read_bytes()
    lines = [line for line in content.splitlines(keepends=True)
             if line.partition(b'=')[0].strip().removeprefix(b'export ').strip() != b'LMS_ADMIN_PIN_HASH']
    pending = tempfile.NamedTemporaryFile(dir=path.parent, prefix='.env.admin-', delete=False)
    temporary = Path(pending.name)
    try:
        with pending:
            pending.write(b''.join(lines).rstrip(b'\r\n') + b"\nLMS_ADMIN_PIN_HASH='" + encoded.encode('ascii') + b"'\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def verify_admin(credentials):
    request = Request(f'http://127.0.0.1:{PORT}/api/auth/login/',
                      data=json.dumps(credentials).encode('utf-8'),
                      headers={'Host': DOMAIN, 'Content-Type': 'application/json'})
    with urlopen(request, timeout=15) as response:
        user = json.load(response)['user']
    if user['email'] != credentials['email'] or user['role'] != 'admin':
        raise RuntimeError('The new credentials did not open the admin account.')


def deploy(root, update_admin=False):
    if output('git', 'branch', '--show-current') != 'main':
        raise SystemExit('The server checkout must be on main.')
    if output('git', 'status', '--porcelain', '--untracked-files=no'):
        raise SystemExit('The checkout has tracked changes. Resolve them before deploying.')
    if not (root / '.env').is_file():
        raise SystemExit('The existing server .env is missing from the checkout.')
    project = student_project(root)
    os.environ['SKILLFORGE_HTTP_PORT'] = PORT
    compose = ['docker', 'compose', '-p', project, '-f', 'docker-compose.yml',
               '-f', 'docker-compose.student.yml']
    credentials = read_admin_credentials() if update_admin else None

    subprocess.run(['git', 'pull', '--ff-only', 'origin', 'main'], check=True)
    subprocess.run([*compose, 'config', '--quiet'], check=True)
    subprocess.run([*compose, 'build', 'api', 'web'], check=True)
    snapshot = backup_database(compose, root)
    print(f'Database backup saved to {snapshot}', flush=True)
    if credentials:
        store_admin_hash(root / '.env', admin_setup(compose, credentials, update=False))
    subprocess.run([*compose, 'up', '-d', '--no-build', '--wait', '--wait-timeout', '180', 'api', 'web'],
                   check=True)
    if credentials:
        admin_setup(compose, credentials, update=True)
        verify_admin(credentials)
        print('Updated the server admin and verified the new sign-in.', flush=True)
    verify(f'http://127.0.0.1:{PORT}', {'Host': DOMAIN})
    print('Local gateway and API checks passed.', flush=True)
    verify(f'https://{DOMAIN}')
    print(f'Deployed {output("git", "rev-parse", "--short", "HEAD")}. Admin: https://{DOMAIN}/admin')


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog='Run from the existing server Git checkout.')
    parser.add_argument('--update-admin', action='store_true', help='Prompt for a new admin email and PIN during deployment.')
    args = parser.parse_args()
    root = Path.cwd().resolve()
    if not (root / 'docker-compose.student.yml').is_file():
        raise SystemExit('Run this script from the existing student LMS Git checkout.')
    try:
        deploy(root, update_admin=args.update_admin)
    except (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as error:
        raise SystemExit(f'Deployment stopped: {error}') from error


if __name__ == '__main__':
    main()
