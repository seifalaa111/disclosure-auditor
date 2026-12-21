"""Start the API: `python -m app` (from backend/).

Uvicorn's own forwarded-header handling is turned off so that app.api.identity.client_address, which honours
X-Forwarded-For only from TRUSTED_PROXIES, is the only place that decides a client's address."""
from __future__ import annotations

import uvicorn

from .config import get_settings


def main() -> None:
    s = get_settings()
    uvicorn.run("app.main:app", host=s.api_host, port=s.api_port, proxy_headers=False, forwarded_allow_ips="", log_level="info")


if __name__ == "__main__":
    main()
