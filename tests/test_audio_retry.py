"""Regression tests for audio URL rotation after stalled ffmpeg output."""
from __future__ import annotations

import asyncio
import types
import unittest
from unittest.mock import patch

from src.live.audio import AudioPuller


class _StdoutAfterOneChunk:
    def __init__(self):
        self.read_count = 0
        self.blocker = asyncio.Event()

    async def read(self, _size: int) -> bytes:
        self.read_count += 1
        if self.read_count == 1:
            return b"pcm"
        await self.blocker.wait()
        return b""


class _EmptyStderr:
    async def readline(self) -> bytes:
        return b""


class _FakeProcess:
    def __init__(self):
        self.stdout = _StdoutAfterOneChunk()
        self.stderr = _EmptyStderr()
        self.returncode = None

    def terminate(self) -> None:
        self.returncode = -15

    def kill(self) -> None:
        self.returncode = -9

    async def wait(self) -> int:
        return int(self.returncode or 0)


class AudioPullerRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_stall_after_audio_started_marks_current_url_bad(self):
        url = "https://cdn.example/live.m3u8"
        process = _FakeProcess()
        bad_urls: list[str] = []
        pcm_chunks: list[bytes] = []
        cfg = types.SimpleNamespace(
            stream=types.SimpleNamespace(stall_timeout_sec=0.01),
            bili=types.SimpleNamespace(user_agent="test-agent"),
        )

        async def get_url() -> str:
            return url

        async def spawn(*_args, **_kwargs):
            return process

        puller = AudioPuller(
            cfg,
            123,
            get_url,
            lambda chunk, _ts: pcm_chunks.append(chunk),
            bad_urls.append,
        )

        async def stop_after_retry(_delay: float) -> None:
            puller._stopping = True

        with patch("src.live.audio.asyncio.create_subprocess_exec", spawn), patch(
            "src.live.audio.asyncio.sleep", stop_after_retry
        ):
            await puller._run()

        self.assertEqual(pcm_chunks, [b"pcm"])
        self.assertEqual(bad_urls, [url])
        self.assertEqual(puller.restarts, 1)


if __name__ == "__main__":
    unittest.main()
