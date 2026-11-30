"""Tests for Bilibili mobile app-room audio-only playurl requests."""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock

from src.bili.api import AUDIO_PLAYURL_URL, BiliAPI


class AudioOnlyPlayurlTests(unittest.IsolatedAsyncioTestCase):
    async def test_audio_only_uses_app_room_endpoint_and_strips_video_tag_param(self):
        api = object.__new__(BiliAPI)
        payload = {
            "data": {
                "playurl_info": {
                    "playurl": {
                        "stream": [
                            {
                                "protocol_name": "http_stream",
                                "format": [
                                    {
                                        "format_name": "flv",
                                        "codec": [
                                            {
                                                "codec_name": "avc",
                                                "current_qn": 10000,
                                                "accept_qn": [10000],
                                                "is_pushing": True,
                                                "base_url": "/live-bvc/test/live.flv?",
                                                "url_info": [
                                                    {
                                                        "host": "http://cdn.example",
                                                        "extra": "ptype=1&info_source=origin",
                                                    }
                                                ],
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                }
            }
        }
        api._get = AsyncMock(return_value=payload)

        result = await api.playurl(1234, qn=80, audio_only=True)

        api._get.assert_awaited_once()
        args, kwargs = api._get.await_args
        self.assertEqual(args[0], AUDIO_PLAYURL_URL)
        params = args[1]
        self.assertEqual(params["room_id"], 1234)
        self.assertEqual(params["qn"], 80)
        self.assertEqual(params["only_audio"], 1)
        self.assertEqual(params["only_video"], 0)
        self.assertEqual(params["platform"], "android")
        self.assertEqual(params["mobi_app"], "android")
        self.assertEqual(params["codec"], "0,1")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].qn, 10000)
        self.assertEqual(
            result[0].url,
            "http://cdn.example/live-bvc/test/live.flv?ptype=1&info_source=origin",
        )

    async def test_audio_only_discards_candidates_without_ptype_marker(self):
        api = object.__new__(BiliAPI)
        payload = {
            "data": {
                "playurl_info": {
                    "playurl": {
                        "stream": [
                            {
                                "protocol_name": "http_stream",
                                "format": [
                                    {
                                        "format_name": "flv",
                                        "codec": [
                                            {
                                                "codec_name": "avc",
                                                "current_qn": 10000,
                                                "base_url": "/live-bvc/muxed.flv?",
                                                "url_info": [{"host": "https://cdn.example", "extra": "qn=10000"}],
                                            },
                                            {
                                                "codec_name": "avc",
                                                "current_qn": 10000,
                                                "base_url": "/live-bvc/audio.flv?",
                                                "url_info": [{"host": "https://cdn.example", "extra": "ptype=1&qn=10000"}],
                                            },
                                        ],
                                    }
                                ],
                            },
                            {
                                "protocol_name": "http_hls",
                                "format": [
                                    {
                                        "format_name": "ts",
                                        "codec": [
                                            {
                                                "codec_name": "avc",
                                                "current_qn": 10000,
                                                "base_url": "/live-bvc/video.m3u8?",
                                                "url_info": [{"host": "https://cdn.example", "extra": "ptype=1"}],
                                            }
                                        ],
                                    }
                                ],
                            },
                        ]
                    }
                }
            }
        }
        api._get = AsyncMock(return_value=payload)

        result = await api.playurl(1234, audio_only=True)

        self.assertEqual(len(result), 1)
        self.assertIn("audio.flv?ptype=1", result[0].url)

    async def test_regular_playurl_keeps_web_endpoint_and_does_not_set_audio_only(self):
        api = object.__new__(BiliAPI)
        api._get = AsyncMock(return_value={"data": {"playurl_info": {"playurl": {"stream": []}}}})

        result = await api.playurl(5678, qn=250)

        args, _kwargs = api._get.await_args
        self.assertEqual(args[0], "https://api.live.bilibili.com/xlive/web-room/v2/index/getRoomPlayInfo")
        self.assertEqual(args[1]["platform"], "web")
        self.assertNotIn("media_type", args[1])
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
