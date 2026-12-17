"""Reset the deployed demo to a clean scenario. Standard library only.

    python scripts/reset_demo.py <ApiBaseUrl> [--scenario winter-night|empty]

The demo key is read from the DEMO_RESET_KEY environment variable, or asked
for without echoing. It is never written to disk.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base_url")
    ap.add_argument("--scenario", choices=["winter-night", "empty"], default="winter-night")
    args = ap.parse_args()
    key = os.environ.get("DEMO_RESET_KEY") or getpass.getpass("Demo reset key: ")
    req = urllib.request.Request(
        args.base_url.rstrip("/") + "/admin/reset",
        data=json.dumps({"scenario": args.scenario}).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "X-Demo-Key": key},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            print(json.dumps(json.loads(res.read()), indent=2))
            return 0
    except urllib.error.HTTPError as err:
        print(f"HTTP {err.code}: {err.read().decode()}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
