# cronlint-cli

Crontab linter for broken fields and schedules that fire too close together. Stdlib Python, no daemon, no network calls.

## Quick start

```sh
python -m cronlint crontab.txt --window 60
```

Sample `crontab.txt`:

```cron
*/15 * * * * /usr/local/bin/poll-webhooks
5 * * * * /usr/local/bin/retry-payloads
0 2 * * * /usr/local/bin/rotate-hook-secrets
61 * * * * /usr/local/bin/broken
```

Text output:

```text
line 4: field: minute value 61 outside 0..59
line 1: overlap: line 1 overlaps line 2 within 60 minutes
```

## Flags

| Flag | Default | Meaning |
| --- | --- | --- |
| `path` | required | crontab file to read |
| `--window MINUTES` | `60` | report schedules within this many minutes |
| `--horizon DAYS` | `62` | lookahead used for overlap detection |
| `--json` | off | emit issue objects instead of text |

JSON output is a list of objects with `line`, `code`, and `message`.

## Parsing rules

- Blank lines and lines starting with `#` are skipped.
- `NAME=value` environment lines are skipped.
- `@daily` style macros are reported as unsupported.
- Five fields are required: minute, hour, day-of-month, month, day-of-week.
- Names such as `jan` and `mon` are accepted in month and weekday fields.
- Day-of-month and day-of-week follow the usual cron OR rule when both are restricted.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | no issues found |
| `1` | issues found |
| `2` | file could not be read or a flag was invalid |

## Tests

```sh
python -m unittest discover -s tests -v
```

The linter reads one file and exits. It does not install cron jobs or touch the system crontab.
