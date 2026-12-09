'''Command line entry point for cronlint.'''
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import Issue, lint_file


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='cronlint',
        description='Lint crontab files for invalid fields and overlapping schedules.',
    )
    parser.add_argument('path', type=Path, help='crontab file to read')
    parser.add_argument('--window', type=int, default=60, metavar='MINUTES', help='overlap window in minutes (default: 60)')
    parser.add_argument('--horizon', type=int, default=62, metavar='DAYS', help='lookahead for overlap checks (default: 62)')
    parser.add_argument('--json', action='store_true', help='emit issues as JSON')
    return parser


def _format(issue: Issue) -> str:
    where = f'line {issue.line_no}' if issue.line_no else 'file'
    return f'{where}: {issue.code}: {issue.message}'


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.window < 0:
        parser.error('--window must be zero or greater')
    if args.horizon < 1:
        parser.error('--horizon must be at least one day')
    try:
        issues = lint_file(args.path, args.window, args.horizon)
    except OSError as exc:
        print(f'cronlint: {exc}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([issue.as_dict() for issue in issues], indent=2))
    else:
        for issue in issues:
            print(_format(issue))
    return 1 if issues else 0


if __name__ == '__main__':
    raise SystemExit(main())
