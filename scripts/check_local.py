"""Read-only health check of the locally running BizIT server."""
import argparse
import json
from urllib.request import urlopen
from urllib.error import URLError

def main():
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8000);args=p.parse_args()
    try:
        with urlopen(f'http://127.0.0.1:{args.port}/api/health',timeout=5) as r:
            print(json.dumps(json.load(r),ensure_ascii=False,indent=2))
        print('HTTP server reachable; AI configured does not mean AI tested.')
        return 0
    except (OSError,URLError,ValueError) as e:
        print('Local server not reachable:',e);return 1
if __name__=='__main__':raise SystemExit(main())
