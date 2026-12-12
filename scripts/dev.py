"""Local-first launcher. Only loopback; no Docker, no paid calls on startup."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser(description='BizIT local development')
    parser.add_argument('--demo', action='store_true', help='Separate synthetic database, no AI calls')
    parser.add_argument('--test', action='store_true', help='Run offline tests instead of server')
    parser.add_argument('--setup', action='store_true', help='Install dependencies only')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if sys.version_info[:2] not in {(3, 12), (3, 13), (3, 14)}:
        parser.error('Use Python 3.12, 3.13 or 3.14')
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be 1024–65535')
    if sum((args.demo, args.test, args.setup)) > 1:
        parser.error('Choose at most one mode')
    os.chdir(ROOT)
    local = ROOT / '.local'
    local.mkdir(exist_ok=True, mode=0o700)
    env_path = ROOT / '.env'
    if not env_path.exists():
        shutil.copyfile(ROOT / '.env.example', env_path)
        env_path.chmod(0o600)
        print('Created .env from .env.example; no API key required for demo.')
    py = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not py.exists():
        venv.EnvBuilder(with_pip=True).create(ROOT / '.venv')
    fingerprint = hashlib.sha256((ROOT / 'requirements.txt').read_bytes()).hexdigest()
    stamp = ROOT / '.venv' / 'bizit-requirements.sha256'
    if not stamp.exists() or stamp.read_text() != fingerprint:
        subprocess.run([str(py), '-m', 'pip', 'install', '-r', 'requirements.txt'], check=True)
        stamp.write_text(fingerprint)
    if args.setup:
        return 0
    env = os.environ.copy()
    env['COOKIE_SECURE'] = 'false'
    env['APP_ENV'] = 'development'
    if args.demo:
        env.update(DATABASE_URL='sqlite:///' + (local / 'demo.db').as_posix(), POLZA_API_KEY='', AI_SYNTHETIC_ONLY_ACK='false', BIZIT_LOCAL_DEMO='true')
        subprocess.run([str(py), '-m', 'scripts.seed_demo'], env=env, check=True)
    else:
        env['BIZIT_LOCAL_DEMO'] = 'false'
    if args.test:
        return subprocess.call([str(py), '-m', 'pytest', '-q'], env=env)
    env['BIZIT_TELEGRAM_RUN_LOCAL'] = 'false' if args.demo else 'true'
    env['BIZIT_TELEGRAM_LOOPBACK_URL'] = f'http://127.0.0.1:{args.port}'
    print(f'BizIT: http://127.0.0.1:{args.port} | API: http://127.0.0.1:{args.port}/docs', flush=True)
    print('Ctrl+C to stop; Python auto-reloads, refresh browser for UI changes.', flush=True)
    try:
        return subprocess.call([str(py), '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(args.port), '--reload', '--reload-dir', 'app'], env=env)
    except KeyboardInterrupt:
        return 0

if __name__ == '__main__':
    sys.exit(main())
