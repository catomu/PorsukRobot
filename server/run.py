"""PorsukRobot sunucusunu baslatmak icin giris noktasi: python -m server.run"""

from __future__ import annotations

import socket

import uvicorn

from server.config import get_settings


def detect_lan_ip() -> str:
    """Bilgisayarin o anki gercek yerel ag (Wi-Fi / Ethernet) IPv4 adresini bulur."""
    for target in (("192.168.1.1", 80), ("8.8.8.8", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            pass
        finally:
            sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def main() -> None:
    cfg = get_settings()
    lan_ip = detect_lan_ip()
    print("=" * 60)
    print("  PorsukRobot (ROB-24) - Kontrol Sunucusu")
    print("=" * 60)
    print(f"  PC tarayici    : http://127.0.0.1:{cfg.server_port}")
    print(f"  Telefon (Wi-Fi): http://{lan_ip}:{cfg.server_port}")
    print("  Kapatmak icin  : Ctrl + C (veya pencereyi kapatin)")
    print("=" * 60)
    print()

    uvicorn.run(
        "server.app:app",
        host=cfg.server_host,
        port=cfg.server_port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
