"""Fetch Markdown from an explicitly approved public URL using Firecrawl Cloud."""
import argparse
import ipaddress
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--allowed-host", required=True, help="approved exact public hostname")
    parser.add_argument("--execute", action="store_true", help="send URL to Firecrawl Cloud")
    args = parser.parse_args()
    url = urlsplit(args.url)
    host = (url.hostname or "").lower()
    if url.scheme != "https" or not host or host != args.allowed_host.lower():
        parser.error("URL must use HTTPS and match the approved hostname")
    if url.username or url.password or url.port not in (None, 443) or "." not in host:
        parser.error("use a public hostname without credentials or a custom port")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        parser.error("IP addresses are not accepted")
    if not args.execute:
        print("Dry run. No request sent. Add --execute to call Firecrawl Cloud.")
        return 0
    key = os.environ.get("FIRECRAWL_API_KEY", "").strip()
    if not key:
        parser.error("FIRECRAWL_API_KEY is required")
    request = Request(
        "https://api.firecrawl.dev/v2/scrape",
        data=json.dumps({"url": args.url, "formats": ["markdown"]}).encode(),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=90) as response:
            payload = json.load(response)
        if not payload.get("success"):
            raise ValueError("unsuccessful response")
        print(payload["data"]["markdown"])
    except (HTTPError, URLError, ValueError, KeyError):
        print("Firecrawl request failed; check service status and configuration.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
