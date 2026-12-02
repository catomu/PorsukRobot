"""PorsukRobot sunucusunu baslatmak icin giris noktasi: python -m server.run"""

from __future__ import annotations

import uvicorn

from server.config import get_settings


def main() -> None:
    cfg = get_settings()
    uvicorn.run(
        "server.app:app",
        host=cfg.server_host,
        port=cfg.server_port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
