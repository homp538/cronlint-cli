import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cronlint.cli import main
from cronlint.core import CronError, FieldSpec, find_overlaps, parse_crontab, parse_expression, parse_field


class FieldParsingTest(unittest.TestCase):
    def test_star_expands_range(self):
        self.assertEqual(parse_field('*', FieldSpec('minute', 0, 59)), frozenset(range(60)))

    def test_step_and_list(self):
        self.assertEqual(parse_field('*/15,7', FieldSpec('minute', 0, 59)), frozenset({0, 7, 15, 30, 45}))

    def test_names_and_sunday_alias(self):
        month = parse_field('jan,mar', FieldSpec('month', 1, 12, {'jan': 1, 'mar': 3}))
        self.assertEqual(month, frozenset({1, 3}))
        self.assertEqual(parse_field('7', FieldSpec('day-of-week', 0, 7, {})), frozenset({0}))

    def test_out_of_range_rejected(self):
        with self.assertRaises(CronError):
            parse_field('61', FieldSpec('minute', 0, 59))


class CrontabParsingTest(unittest.TestCase):
    def test_reads_comments_env_and_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'crontab.txt'
            path.write_text(
                '# webhook jobs\n'
                'SHELL=/bin/bash\n'
                '*/5 * * * * /usr/local/bin/poll-webhooks\n'
                '61 * * * * /usr/local/bin/broken\n',
                encoding='utf-8',
            )
            schedules, issues = parse_crontab(path)
        self.assertEqual(len(schedules), 1)
        self.assertEqual(schedules[0].command, '/usr/local/bin/poll-webhooks')
        self.assertEqual(len(issues), 1)
        self.assertIn('outside', issues[0].message)


class OverlapTest(unittest.TestCase):
    def test_reports_schedules_within_window(self):
        first = parse_expression('*/5 * * * *', 'poll', 1)
        second = parse_expression('2 * * * *', 'retry', 2)
        issues = find_overlaps([first, second], window=60)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, 'overlap')

    def test_ignores_wide_gap(self):
        first = parse_expression('0 1 * * *', 'a', 1)
        second = parse_expression('0 3 * * *', 'b', 2)
        self.assertEqual(find_overlaps([first, second], window=60), [])


class CliTest(unittest.TestCase):
    def test_json_output_and_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'crontab.txt'
            path.write_text('61 * * * * /usr/local/bin/broken\n', encoding='utf-8')
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([str(path), '--json'])
        self.assertEqual(code, 1)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload[0]['code'], 'field')


if __name__ == '__main__':
    unittest.main()
