import asyncio
import json

from src.panel.auth import PanelAuth


def test_password_setup_login_change_and_permissions(tmp_path):
    auth = PanelAuth(lambda: tmp_path)
    assert not auth.configured()
    assert asyncio.run(auth.setup("short"))
    password = "a-strong-panel-password"
    assert asyncio.run(auth.setup(password)) is None
    assert auth.configured()
    assert asyncio.run(auth.setup("another-strong-password"))
    stored = json.loads(auth.path.read_text())
    assert password not in json.dumps(stored)
    assert auth.path.stat().st_mode & 0o077 == 0
    assert asyncio.run(auth.login("127.0.0.1", "wrong-password")) == "密码错误"
    assert asyncio.run(auth.login("127.0.0.1", password)) is None
    assert asyncio.run(auth.change_password("wrong-password", "new-strong-panel-password"))
    assert asyncio.run(auth.change_password(password, "new-strong-panel-password")) is None
    assert asyncio.run(auth.login("127.0.0.1", password)) == "密码错误"
    assert asyncio.run(auth.login("127.0.0.1", "new-strong-panel-password")) is None


def test_login_attempts_are_throttled(tmp_path):
    auth = PanelAuth(lambda: tmp_path)
    asyncio.run(auth.setup("a-strong-panel-password"))
    for _ in range(5):
        asyncio.run(auth.login("192.0.2.10", "wrong-password"))
    assert asyncio.run(auth.login("192.0.2.10", "a-strong-panel-password")) == "登录尝试过多，请稍后再试"
