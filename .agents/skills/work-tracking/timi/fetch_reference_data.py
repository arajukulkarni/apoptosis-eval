#!/usr/bin/env python3
"""Read-only: fetch Timi projects, services (types of work), and clients so we
can figure out the mapping rules before creating any entries.

Usage: python3 fetch_reference_data.py
"""

import json

from timi_client import get


def main() -> None:
    for label, path in [
        ("CLIENTS", "/clients.json"),
        ("PROJECTS", "/projects.json"),
        ("SERVICES (types of work)", "/services.json"),
    ]:
        print(f"\n=== {label} ({path}) ===")
        data = get(path)
        print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
