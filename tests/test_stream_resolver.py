"""Regression tests for CDN avoidance and stream candidate fallback."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from src.live.stream import StreamResolver, pick_best
from src.bili.api import StreamCandidate


def candidate(host: str, protocol="http_hls", fmt="fmp4", codec="avc"):
    return StreamCandidate(
        protocol=protocol,
        format=fmt,
        codec=codec,
        url=f"https://{host}/live.m3u8",
        qn=10000,
    )


class PickBestTests(unittest.TestCase):
    def test_all_avoided_hosts_rotates_instead_of_reselecting_same_preferred(self):
        hosts = [candidate(f"cdn-{i}.example") for i in range(3)]
        avoid = {f"cdn-{i}.example" for i in range(3)}
        first = pick_best(hosts, avoid, last_bad_host="cdn-2.example", fallback_cursor=0)
        second = pick_best(hosts, avoid, last_bad_host="cdn-2.example", fallback_cursor=1)
        third = pick_best(hosts, avoid, last_bad_host="cdn-2.example", fallback_cursor=2)
        self.assertEqual(
            [first, second, third],
            [hosts[0], hosts[1], hosts[0]],
        )

    def test_all_avoided_hosts_falls_back_to_other_host_before_last_bad_host(self):
        bad = candidate("d1--ov-gotcha207b.bilivideo.com")
        other = candidate("d1--ov-gotcha105.bilivideo.com")
        result = pick_best([bad, other], {"d1--ov-gotcha207b.bilivideo.com", "d1--ov-gotcha105.bilivideo.com"}, "d1--ov-gotcha207b.bilivideo.com")
        self.assertIs(result, other)

    def test_avoided_preferred_host_does_not_hide_available_other_format(self):
        bad_preferred = candidate("bad.example", "http_hls", "fmp4", "avc")
        good_fallback = candidate("good.example", "http_hls", "ts", "avc")
        result = pick_best([bad_preferred, good_fallback], {"bad.example"}, "bad.example")
        self.assertIs(result, good_fallback)

    def test_single_host_can_be_reused_as_last_resort(self):
        only = candidate("only.example")
        self.assertIs(pick_best([only], {"only.example"}, "only.example"), only)


class ResolverTests(unittest.IsolatedAsyncioTestCase):
    async def test_status_identifies_role_requested_and_actual_quality(self):
        class API:
            async def playurl(self, _room_id, qn):
                return [candidate("quality.example")]

        cfg = SimpleNamespace(stream=SimpleNamespace(qn=250, refresh_sec=1800))
        resolver = StreamResolver(API(), cfg, 123, qn=80, role="音频")
        self.assertIn("未解析", resolver.status)
        await resolver.get()
        self.assertIn("音频:请求80/实际10000", resolver.status)
        self.assertIn("quality.example", resolver.status)

    async def test_uses_explicit_quality_override(self):
        selected_qn = []

        class API:
            async def playurl(self, _room_id, qn):
                selected_qn.append(qn)
                return [candidate("quality.example")]

        cfg = SimpleNamespace(stream=SimpleNamespace(qn=250, refresh_sec=1800))
        resolver = StreamResolver(API(), cfg, 123, qn=80)
        await resolver.get()
        self.assertEqual(selected_qn, [80])

    async def test_refreshes_rotate_when_api_returns_only_avoided_hosts(self):
        hosts = [candidate(f"d1--ov-gotcha{i}.bilivideo.com") for i in (207, 105, 107)]

        class API:
            async def playurl(self, _room_id, qn):
                return hosts

        cfg = SimpleNamespace(stream=SimpleNamespace(qn=10000, refresh_sec=1800))
        resolver = StreamResolver(API(), cfg, 1952677380)
        selected = []
        for index in range(4):
            if index == 0:
                resolver.mark_bad(hosts[0].url)
            else:
                resolver.mark_bad(selected[-1].url)
            selected.append(await resolver.get())
        self.assertEqual(
            [item.url for item in selected],
            [hosts[1].url, hosts[2].url, hosts[0].url, hosts[1].url],
        )

    async def test_mark_bad_and_refresh_selects_different_candidate_when_all_avoided(self):
        bad = candidate("d1--ov-gotcha207b.bilivideo.com")
        other = candidate("d1--ov-gotcha105.bilivideo.com")

        class API:
            async def playurl(self, _room_id, qn):
                return [bad, other]

        cfg = SimpleNamespace(stream=SimpleNamespace(qn=10000, refresh_sec=1800))
        resolver = StreamResolver(API(), cfg, 1952677380)
        self.assertIs(await resolver.get(force=True), bad)
        resolver.mark_bad(bad.url, ttl=900)
        refreshed = await resolver.get()
        self.assertIs(refreshed, other)


if __name__ == "__main__":
    unittest.main()
