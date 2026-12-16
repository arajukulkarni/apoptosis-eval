#!/usr/bin/env python3
"""Read-only: print the authenticated Jira user (for default-assignee resolution).

Usage: python3 whoami.py
"""

import json

from jira_client import whoami


def main() -> None:
    print(json.dumps(whoami(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
