"""Unified Local-First FastAPI Boot Entrypoint for PROJECT J.A.R.V.I.S. (127.0.0.1:8000).

Run locally on Windows/WSL2:
    python -m backend.main
or:
    uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

from typing import Any

from backend.interface import JarvisAppConfig, create_fastapi_app


def create_app() -> Any:
    """FastAPI factory wired to local .env configuration on 127.0.0.1."""
    cfg = JarvisAppConfig.from_env()
    return create_fastapi_app(cfg)


def main() -> None:
    import uvicorn

    cfg = JarvisAppConfig.from_env()
    uvicorn.run(
        create_fastapi_app(cfg),
        host="127.0.0.1",
        port=cfg.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
