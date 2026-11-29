# -*- coding: utf-8 -*-
"""Generic Pterodactyl/container entry point for the bilibot control panel.

Recognizes PORT, SERVER_PORT, BILIBOT_PORT; defaults to 8765.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import secrets
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

MODEL_DIR = ROOT / "data" / "models" / "xasr" / "chunk-1920ms-model"
MODEL_BASE_URL = (
    "https://huggingface.co/GilgameshWind/X-ASR-zh-en/resolve/main/"
    "deployment/models/chunk-1920ms-model"
)
MODEL_FILES = {
    "tokens.txt": (58806, "8ab5e8e441ec0c2028fa05b200ad1514d19b134e", "git-sha1"),
    "decoder-1920ms.onnx": (11309084, "3658368d274a5d5fd39a7ac20c46bed0ad9cfea1f0feddef30d5d89797c1f499", "sha256"),
    "encoder-1920ms.onnx": (592958528, "4b631cb46ae8d9210e84887d71970bc149eddd49b7bc59a32dba57bc229c9bc5", "sha256"),
    "joiner-1920ms.onnx": (10260467, "03781c98165a2385024c9cecdd2b6b13310d81db23a62c7da420782c2915cf81", "sha256"),
}


def _digest(algorithm: str, size: int):
    value = hashlib.sha1() if algorithm == "git-sha1" else hashlib.sha256()
    if algorithm == "git-sha1":
        value.update(f"blob {size}".encode("ascii") + bytes([0]))
    return value


def _valid(path: Path, size: int, expected: str, algorithm: str) -> bool:
    if not path.is_file() or path.stat().st_size != size:
        return False
    digest = _digest(algorithm, size)
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest() == expected


def ensure_xasr_model() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    pending = [
        name for name, (size, digest, algorithm) in MODEL_FILES.items()
        if not _valid(MODEL_DIR / name, size, digest, algorithm)
    ]
    if not pending:
        print(f"X-ASR 1920ms model verified at {MODEL_DIR}", flush=True)
        return
    size_total = sum(MODEL_FILES[name][0] for name in pending)
    print(f"Downloading X-ASR 1920ms model ({size_total / 1024**2:.1f} MiB) to {MODEL_DIR}", flush=True)
    for name in pending:
        size, expected, algorithm = MODEL_FILES[name]
        temp = MODEL_DIR / (name + ".download")
        digest = _digest(algorithm, size)
        received = 0
        url = f"{MODEL_BASE_URL}/{name}"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "bilibot-container/1.0"})
            with urllib.request.urlopen(request, timeout=60) as response, temp.open("wb") as out:
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    received += len(block)
                    if received > size:
                        raise RuntimeError(f"Unexpected oversized model file: {name}")
                    out.write(block)
                    digest.update(block)
                    if name.startswith("encoder-") and received % (64 * 1024 * 1024) < len(block):
                        print(f"Downloaded {name}: {received / 1024**2:.0f} MiB", flush=True)
                out.flush()
                os.fsync(out.fileno())
            if received != size or digest.hexdigest() != expected:
                raise RuntimeError(f"Model integrity check failed for {name}")
            os.replace(temp, MODEL_DIR / name)
            print(f"Verified {name}", flush=True)
        except Exception:
            temp.unlink(missing_ok=True)
            raise


def ensure_config() -> None:
    config = ROOT / "config.yaml"
    if not config.exists():
        shutil.copyfile(ROOT / "config.example.yaml", config)
        try:
            config.chmod(0o600)
        except OSError:
            pass
        print("Created config.yaml from config.example.yaml", flush=True)


def ensure_setup_token() -> None:
    auth_dir = ROOT / ".bilibot-panel"
    auth_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    token_file = auth_dir / "setup_token"
    if (auth_dir / "panel_auth.json").is_file():
        token_file.unlink(missing_ok=True)
        return
    token = os.environ.get("BILIBOT_PANEL_SETUP_TOKEN", "").strip()
    if token:
        fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(token + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    elif token_file.exists():
        token = token_file.read_text(encoding="utf-8").strip()
    else:
        token = secrets.token_urlsafe(32)
        fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(token + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    print("=" * 72, flush=True)
    print("ONE-TIME PANEL SETUP TOKEN (copy and enter on first setup):", flush=True)
    print(token, flush=True)
    print("The token is single-use and removed after successful setup.", flush=True)
    print("=" * 72, flush=True)


def main() -> None:
    ensure_config()
    ensure_setup_token()
    if os.environ.get("BILIBOT_AUTO_DOWNLOAD_XASR", "1").strip().lower() not in {"0", "false", "no", "off"}:
        ensure_xasr_model()
    else:
        print("Skipping automatic X-ASR model download (BILIBOT_AUTO_DOWNLOAD_XASR=0)", flush=True)

    from src.panel.server import run_panel

    port = int(os.environ.get("PORT") or os.environ.get("SERVER_PORT") or os.environ.get("BILIBOT_PORT") or "8765")
    host = os.environ.get("BILIBOT_HOST", "0.0.0.0")
    asyncio.run(run_panel(
        host=host, port=port, config_path=str(ROOT / "config.yaml"),
        open_browser=False, strict_port=True,
    ))


if __name__ == "__main__":
    main()
