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
    async def test_kill_wait_timeout_does_not_block_retry_forever(self):
        cfg = types.SimpleNamespace(
            stream=types.SimpleNamespace(stall_timeout_sec=0.01),
            bili=types.SimpleNamespace(user_agent="test-agent"),
        )
        puller = AudioPuller(cfg, 123, lambda: asyncio.sleep(0, result="url"), lambda *_: None)
        puller.PROCESS_EXIT_TIMEOUT_SEC = 0.01

        class UnresponsiveProcess:
            returncode = None
            killed = False

            def terminate(self):
                pass

            def kill(self):
                self.killed = True

            async def wait(self):
                await asyncio.Event().wait()

        process = UnresponsiveProcess()
        await asyncio.wait_for(puller._terminate(process), timeout=0.2)
        self.assertTrue(process.killed)

    async def test_ensure_running_restarts_task_that_exited_with_exception(self):
        cfg = types.SimpleNamespace(
            stream=types.SimpleNamespace(stall_timeout_sec=0.01),
            bili=types.SimpleNamespace(user_agent="test-agent"),
        )
        puller = AudioPuller(cfg, 123, lambda: asyncio.sleep(0, result="url"), lambda *_: None)
        attempts = 0

        async def crash_once():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("simulated pull loop failure")
            await asyncio.Event().wait()

        puller._run = crash_once
        puller._task = asyncio.create_task(puller._run())
        await asyncio.sleep(0)
        self.assertTrue(puller._task.done())
        self.assertTrue(await puller.ensure_running())
        await asyncio.sleep(0)
        self.assertEqual(attempts, 2)
        await puller.stop()

    async def test_restart_cancels_and_relaunches_stalled_loop(self):
        cfg = types.SimpleNamespace(
            stream=types.SimpleNamespace(stall_timeout_sec=0.01),
            bili=types.SimpleNamespace(user_agent="test-agent"),
        )
        puller = AudioPuller(cfg, 123, lambda: asyncio.sleep(0, result="url"), lambda *_: None)
        started = asyncio.Event()

        async def blocked_loop():
            started.set()
            await asyncio.Event().wait()

        puller._run = blocked_loop
        await puller.start()
        await started.wait()
        await puller.restart()
        self.assertIsNotNone(puller._task)
        self.assertFalse(puller._task.done())
        await puller.stop()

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
