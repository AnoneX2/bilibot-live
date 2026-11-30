"""Timezone display must be fixed UTC+8 regardless of host TZ."""
from __future__ import annotations

import logging
import unittest
from datetime import datetime, timezone

from src.util.timezone import UTC8, format_now, format_timestamp, localtime, logging_converter


class UTC8Tests(unittest.TestCase):
    def test_timestamp_format_is_fixed_utc_plus_eight(self):
        # Unix epoch is 1970-01-01 08:00:00 in UTC+8.
        self.assertEqual(format_timestamp(0, "%Y-%m-%d %H:%M:%S"), "1970-01-01 08:00:00")
        self.assertEqual(localtime(0).tm_hour, 8)

    def test_logging_formatter_converter_is_fixed_utc_plus_eight(self):
        record = logging.LogRecord("test", logging.INFO, "", 0, "message", (), None)
        record.created = 0
        formatter = logging.Formatter("%(asctime)s", "%Y-%m-%d %H:%M:%S")
        formatter.converter = logging_converter
        self.assertEqual(formatter.format(record), "1970-01-01 08:00:00")

    def test_timezone_object_has_eight_hour_offset(self):
        self.assertEqual(datetime.fromtimestamp(0, UTC8).utcoffset().total_seconds(), 28800)
        self.assertEqual(len(format_now("%H:%M:%S")), 8)


if __name__ == "__main__":
    unittest.main()
