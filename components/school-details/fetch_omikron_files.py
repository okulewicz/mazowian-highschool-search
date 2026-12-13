"""Save the rendered Omikron offer page of one area with a normal browser (manual use only).

One visit to the area page (Omikron needs JavaScript), no link following. A 403 or
any other error status stops the run: it is never retried or bypassed (no
CAPTCHA/login handling). Never run this in CI or in a loop. The terms of reuse are
not confirmed, so the script refuses to run without `--terms-confirmed`. Only
official public sources are configured (see ``omikron_offer.OmikronArea``). The
output must be outside the repository; `OUTPUT.html.meta.json` (`source_url`,
`retrieved_at`) is written next to it and read by ``omikron_offer.py``.

Usage: fetch_omikron_files.py --terms-confirmed AREA OUTPUT.html
"""
import datetime
import json
import os
import sys

from omikron_offer import AREAS, is_allowed_url

REPO_ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def is_outside_repo(path):
    full = os.path.realpath(path)
    try:
        return os.path.commonpath([full, REPO_ROOT]) != REPO_ROOT
    except ValueError:  # different drives
        return True


def check_status(status):
    """Stop on any non-success status; 403 and similar are not bypassed."""
    if status is None or not 200 <= status < 300:
        sys.exit("page returned status %s: stopping, not retrying or bypassing" % status)


def parse_args(argv):
    """Return (area, output path); exit unless --terms-confirmed and valid arguments are given."""
    args = [a for a in argv[1:] if a != "--terms-confirmed"]
    usage = "usage: fetch_omikron_files.py --terms-confirmed AREA(%s) OUTPUT.html" % "|".join(AREAS)
    if len(args) != 2 or len(argv) - 1 == len(args):
        sys.exit(usage + "\nRefusing to download: the terms of reuse are not confirmed. "
                 "Pass --terms-confirmed only after confirming them.")
    if args[0] not in AREAS:
        sys.exit(usage)
    return AREAS[args[0]], args[1]


def main(argv):
    area, output = parse_args(argv)
    if not is_outside_repo(output):
        sys.exit("output must be outside the repository")
    print("Jedna wizyta na %s. Warunki ponownego uzycia nie sa potwierdzone: "
          "nie umieszczaj pliku w repozytorium. Nie uruchamiaj w petli ani w CI." % area.page_url)
    from playwright.sync_api import sync_playwright  # see requirements-fetch.txt

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context()
        # Every request (including scripts, styles and XHR) must stay on the area host.
        context.route(
            "**/*",
            lambda route: route.continue_() if is_allowed_url(area, route.request.url) else route.abort(),
        )
        page = context.new_page()
        response = page.goto(area.page_url, wait_until="networkidle")
        status = response.status if response else None
        if status is not None and not 200 <= status < 300:
            browser.close()
        check_status(status)
        if not is_allowed_url(area, page.url):
            browser.close()
            sys.exit("final URL is not an https URL on the area host: refusing to save")
        html = page.content()
        browser.close()
    with open(output, "w", encoding="utf-8") as f:
        f.write(html)
    with open(output + ".meta.json", "w", encoding="utf-8") as meta:
        json.dump({
            "source_url": area.page_url,
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, meta)
    print("saved", output)


if __name__ == "__main__":
    main(sys.argv)
