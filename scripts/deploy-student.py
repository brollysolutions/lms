"""Update the existing Docker Compose deployment for student.digitalbrolly.com."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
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


def deploy(root):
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

    subprocess.run(['git', 'pull', '--ff-only', 'origin', 'main'], check=True)
    subprocess.run([*compose, 'config', '--quiet'], check=True)
    subprocess.run([*compose, 'build', 'api', 'web'], check=True)
    snapshot = backup_database(compose, root)
    print(f'Database backup saved to {snapshot}', flush=True)
    subprocess.run([*compose, 'up', '-d', '--no-build', '--wait', '--wait-timeout', '180', 'api', 'web'],
                   check=True)
    verify(f'http://127.0.0.1:{PORT}', {'Host': DOMAIN})
    print('Local gateway and API checks passed.', flush=True)
    verify(f'https://{DOMAIN}')
    print(f'Deployed {output("git", "rev-parse", "--short", "HEAD")}. Admin: https://{DOMAIN}/admin')


def main():
    argparse.ArgumentParser(description=__doc__, epilog='Run from the existing server Git checkout.').parse_args()
    root = Path.cwd().resolve()
    if not (root / 'docker-compose.student.yml').is_file():
        raise SystemExit('Run this script from the existing student LMS Git checkout.')
    try:
        deploy(root)
    except (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as error:
        raise SystemExit(f'Deployment stopped: {error}') from error


if __name__ == '__main__':
    main()
