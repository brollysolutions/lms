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
from django.contrib.auth.password_validation import validate_password
from django.core.validators import validate_email
from django.db import transaction

data = json.load(sys.stdin)
email = data['email']
password = data['password']
validate_email(email)
with transaction.atomic():
    admin = User.objects.select_for_update().get(role='admin', is_active=True)
    if User.objects.exclude(pk=admin.pk).filter(email__iexact=email).exists():
        raise SystemExit('The new admin email already belongs to another account.')
    admin.email = email
    validate_password(password, admin)
    admin.set_password(password)
    admin.failed_login_attempts = 0
    admin.login_locked_until = None
    admin.save(update_fields=['email', 'password', 'failed_login_attempts', 'login_locked_until'])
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
    password = getpass('New admin password: ')
    if not 10 <= len(password) <= 128:
        raise SystemExit('Enter a password with 10 to 128 characters.')
    if password != getpass('Confirm new admin password: '):
        raise SystemExit('The passwords did not match.')
    return {'email': email, 'password': password}


def admin_setup(compose, credentials):
    subprocess.run([*compose, 'exec', '-T', 'api', 'python', '-c', ADMIN_SETUP],
                   input=json.dumps(credentials), text=True, check=True)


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
    subprocess.run([*compose, 'up', '-d', '--no-build', '--wait', '--wait-timeout', '180', 'api', 'web'],
                   check=True)
    if credentials:
        admin_setup(compose, credentials)
        verify_admin(credentials)
        print('Updated the server admin and verified the new sign-in.', flush=True)
    verify(f'http://127.0.0.1:{PORT}', {'Host': DOMAIN})
    print('Local gateway and API checks passed.', flush=True)
    verify(f'https://{DOMAIN}')
    print(f'Deployed {output("git", "rev-parse", "--short", "HEAD")}. Admin: https://{DOMAIN}/admin')


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog='Run from the existing server Git checkout.')
    parser.add_argument('--update-admin', action='store_true', help='Prompt for a new admin email and password during deployment.')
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
