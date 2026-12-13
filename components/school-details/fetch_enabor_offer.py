"""Download the public offer page of an eNabor (ZETO) portal (manual use only).

One GET of the area's public page with an honest User-Agent, no retries, no
login. A 403, CAPTCHA or any other error stops the script; nothing is bypassed.
Redirects are followed only to https on the same host. Disabled by default: the
terms of reuse are not confirmed, so it refuses to run without `--terms-confirmed`
(the operator has confirmed them). The output must lie outside the repository.
Never run this in CI or in a loop. It also writes `OUTPUT.html.meta.json`
(`source_url`, `retrieved_at`) that `enabor_offer.py` reads.

Usage: fetch_enabor_offer.py --terms-confirmed AREA OUTPUT.html   (AREA: radomski)
"""
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import enabor_offer

REPO_ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
MAX_BYTES = 5 * 1024 * 1024
TIMEOUT = 30
USER_AGENT = "mazowian-highschool-search/0.1 (manual single visit)"


def is_allowed_url(url, page_url):
    """True only for https URLs on the host of ``page_url`` (links and redirects)."""
    parts = urlsplit(url or "")
    return parts.scheme == "https" and parts.hostname == urlsplit(page_url).hostname


def is_inside_repo(path):
    real = os.path.realpath(path)
    return os.path.commonpath([real, REPO_ROOT]) == REPO_ROOT


def parse_args(argv):
    """Return (area, output); exit unless --terms-confirmed, a known area and an outside path are given."""
    args = [a for a in argv[1:] if a != "--terms-confirmed"]
    usage = "usage: fetch_enabor_offer.py --terms-confirmed {%s} OUTPUT.html" % "|".join(enabor_offer.AREAS)
    if len(args) != 2 or len(argv) - 1 == len(args):
        sys.exit(usage + "\nRefusing to download: the terms of reuse are not confirmed. "
                 "Pass --terms-confirmed only after confirming them.")
    area, output = args
    if area not in enabor_offer.AREAS:
        sys.exit(usage)
    if is_inside_repo(output):
        sys.exit("output must be outside the repository")
    return area, output


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, page_url):
        self.page_url = page_url

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_allowed_url(newurl, self.page_url):
            raise urllib.error.HTTPError(newurl, code, "redirect off the source host refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def main(argv):
    area, output = parse_args(argv)
    url = enabor_offer.AREAS[area]["url"]
    print("Jedna wizyta na %s. Warunki ponownego uzycia nie sa potwierdzone: nie umieszczaj "
          "pliku w repozytorium. Nie uruchamiaj w petli ani w CI." % url)
    opener = urllib.request.build_opener(_SameHostRedirect(url))
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener.open(request, timeout=TIMEOUT) as response:
        if not is_allowed_url(response.geturl(), url):
            sys.exit("final URL is not an https URL on the source host: refusing to save")
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        sys.exit("response too large: refusing to save")
    with open(output, "wb") as f:
        f.write(body)
    with open(output + ".meta.json", "w", encoding="utf-8") as meta:
        json.dump({
            "source_url": url,
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, meta)
    print("saved", output)


if __name__ == "__main__":
    main(sys.argv)
