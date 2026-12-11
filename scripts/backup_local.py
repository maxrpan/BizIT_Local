"""Create a consistent local SQLite snapshot without stopping the server."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser();p.add_argument('--demo',action='store_true');p.add_argument('--db',type=Path,help='Explicit path for a custom SQLite database');args=p.parse_args()
    if args.demo and args.db:p.error('Choose --demo or --db')
    source=(args.db or (ROOT/'.local/demo.db' if args.demo else ROOT/'bizit.db')).resolve()
    if not source.is_file():p.error(f'Database not found: {source}')
    target_dir=ROOT/'.local/backups';target_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    target=target_dir/f'{source.stem}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.db'
    with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Backup integrity check failed')
    target.chmod(0o600);print(target)
if __name__=='__main__':main()
