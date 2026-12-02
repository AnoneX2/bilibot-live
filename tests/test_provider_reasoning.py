"""Request payload compatibility tests for reasoning controls."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from src.ai.provider import DeepSeekProvider


class ProviderReasoningPayloadTests(unittest.TestCase):
    def _provider(self, **overrides):
        llm = SimpleNamespace(
            vision=False,
            model="deepseek-flash",
            temperature=1.0,
            max_tokens=1024,
            reasoning_effort=overrides.pop("reasoning_effort", "high"),
            thinking=overrides.pop("thinking", "auto"),
            extra_body=overrides.pop("extra_body", {}),
        )
        llm.__dict__.update(overrides)
        provider = object.__new__(DeepSeekProvider)
        provider._cfg = SimpleNamespace(llm=llm)
        provider._use_json_mode = True
        return provider

    def test_default_sends_reasoning_effort_without_vendor_thinking_extension(self):
        payload = self._provider()._payload("system", "user", None)
        self.assertEqual(payload["reasoning_effort"], "high")
        self.assertNotIn("thinking", payload)

    def test_auto_effort_omits_effort_but_explicit_vendor_toggle_is_preserved(self):
        payload = self._provider(reasoning_effort="auto", thinking="enabled")._payload(
            "system", "user", None
        )
        self.assertNotIn("reasoning_effort", payload)
        self.assertEqual(payload["thinking"], {"type": "enabled"})


if __name__ == "__main__":
    unittest.main()
