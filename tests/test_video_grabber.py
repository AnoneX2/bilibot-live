"""Regression tests for frame capture retries and URL health reporting."""
from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.live.video import FrameGrabber


class FakeProcess:
    def __init__(self, communicate_result=None, communicate_error=None):
        self._result = communicate_result
        self._error = communicate_error
        self.returncode = None
        self.killed = False
        self.waited = False

    async def communicate(self):
        if self._error:
            raise self._error
        self.returncode = 0
        return self._result

    def kill(self):
        self.killed = True
        self.returncode = -9

    async def wait(self):
        self.waited = True
        return self.returncode


class FrameGrabberTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cfg = SimpleNamespace(
            bili=SimpleNamespace(user_agent="test-agent"),
            llm=SimpleNamespace(image_max_side=1280),
        )
        self.url = "https://bad-cdn.example/live.m3u8"

    async def test_timeout_kills_process_and_marks_url_bad(self):
        proc = FakeProcess(communicate_error=asyncio.TimeoutError())
        dead_urls = []
        grabber = FrameGrabber(
            self.cfg, 123, lambda: _return(self.url), on_dead_url=dead_urls.append
        )

        with patch("src.live.video.asyncio.create_subprocess_exec", return_value=proc):
            result = await grabber.grab(timeout=0.01)

        self.assertIsNone(result)
        self.assertTrue(proc.killed)
        self.assertTrue(proc.waited)
        self.assertEqual(dead_urls, [self.url])
        self.assertEqual(grabber.failures, 1)

    async def test_successful_capture_does_not_mark_url_bad(self):
        proc = FakeProcess(communicate_result=(b"not-a-real-jpeg", b""))
        dead_urls = []
        grabber = FrameGrabber(
            self.cfg, 123, lambda: _return(self.url), on_dead_url=dead_urls.append
        )

        with patch("src.live.video.asyncio.create_subprocess_exec", return_value=proc):
            frame = await grabber.grab()

        self.assertIsNotNone(frame)
        self.assertEqual(frame.jpeg, b"not-a-real-jpeg")
        self.assertEqual(dead_urls, [])
        self.assertEqual(grabber.successes, 1)

    async def test_empty_output_marks_url_bad(self):
        proc = FakeProcess(communicate_result=(b"", b"decode failure"))
        dead_urls = []
        grabber = FrameGrabber(
            self.cfg, 123, lambda: _return(self.url), on_dead_url=dead_urls.append
        )

        with patch("src.live.video.asyncio.create_subprocess_exec", return_value=proc):
            result = await grabber.grab()

        self.assertIsNone(result)
        self.assertEqual(dead_urls, [self.url])
        self.assertEqual(grabber.failures, 1)


async def _return(value):
    return value


if __name__ == "__main__":
    unittest.main()
