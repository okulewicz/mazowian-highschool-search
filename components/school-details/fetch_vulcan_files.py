"""Download one VULCAN Nabor style offer page for an area (manual use only).

One plain HTTPS GET of the area's base URL with an honest User-Agent: no
Playwright, no disguise. A 403/429 or any redirect off the area host stops the
script; nothing is retried or bypassed (no CAPTCHA/login handling). Never run
this in CI or in a loop. Only official public sources are configured (see
``vulcan_nabor.SOURCE_KIND``). Keep the output outside the repository.

Disabled by default: the terms of reuse are not confirmed, so the script refuses
to run without `--terms-confirmed`, which means the operator has confirmed them.
It also writes `OUTPUT.meta.json` (`source_url`, `retrieved_at`) that
`vulcan_nabor.py` reads.

Usage: fetch_vulcan_files.py --terms-confirmed AREA OUTPUT.html
"""
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import vulcan_nabor

USER_AGENT = "mazowian-highschool-search/1.0 (manual single-page read; contact: repository owner)"
MAX_BYTES = 5_000_000
NOTICE = (
    "Jedna wizyta i jedna strona. Warunki ponownego uzycia danych obszaru nie sa "
    "potwierdzone: nie umieszczaj pobranego pliku w repozytorium. "
    "Nie uruchamiaj w petli ani w CI."
)


def is_allowed_url(url, base_url):
    """True only for https URLs on the host of ``base_url`` (links and redirects)."""
    parts = urlsplit(url or "")
    return parts.scheme == "https" and parts.hostname == urlsplit(base_url).hostname


def parse_args(argv):
    """Return (area, output); exit unless --terms-confirmed, a known area and an output are given."""
    args = [a for a in argv[1:] if a != "--terms-confirmed"]
    if len(args) != 2 or len(argv) - 1 == len(args):
        sys.exit(
            "usage: fetch_vulcan_files.py --terms-confirmed AREA OUTPUT.html\n"
            "Refusing to download: the terms of reuse are not confirmed. Pass "
            "--terms-confirmed only after confirming them. Areas: %s" % ", ".join(vulcan_nabor.AREAS)
        )
    try:
        vulcan_nabor.get_area(args[0])
    except ValueError as error:
        sys.exit(str(error))
    if not vulcan_nabor.AREAS[args[0]]["base_url"]:
        sys.exit("area %s has no resolved official source yet: nothing to fetch" % args[0])
    return args[0], args[1]


def repo_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while not os.path.exists(os.path.join(here, ".git")):
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent
    return here


def check_output_outside_repo(output):
    root = repo_root()
    path = os.path.realpath(output)
    if root is not None and os.path.commonpath([os.path.realpath(root), path]) == os.path.realpath(root):
        sys.exit("output must be outside the repository: %s" % path)


def check_status(status):
    if status in (401, 403, 429):
        sys.exit("HTTP %d: the site refuses automated reading; not bypassing it" % status)
    if status != 200:
        sys.exit("unexpected HTTP status %d" % status)


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, base_url):
        self.base_url = base_url

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_allowed_url(newurl, self.base_url):
            sys.exit("redirect off the area host or off https: refusing")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def main(argv):
    area_key, output = parse_args(argv)
    check_output_outside_repo(output)
    base_url = vulcan_nabor.AREAS[area_key]["base_url"]
    print(NOTICE)
    opener = urllib.request.build_opener(_SameHostRedirect(base_url))
    request = urllib.request.Request(base_url, headers={"User-Agent": USER_AGENT})
    try:
        with opener.open(request, timeout=30) as response:
            check_status(response.status)
            if not is_allowed_url(response.geturl(), base_url):
                sys.exit("final URL is not an https URL on the area host: refusing to save")
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        check_status(error.code)
        raise
    if len(body) > MAX_BYTES:
        sys.exit("page larger than %d bytes: refusing to save" % MAX_BYTES)
    with open(output, "wb") as f:
        f.write(body)
    with open(output + ".meta.json", "w", encoding="utf-8") as meta:
        json.dump({
            "source_url": base_url,
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, meta)
    print("saved", output)


if __name__ == "__main__":
    main(sys.argv)
