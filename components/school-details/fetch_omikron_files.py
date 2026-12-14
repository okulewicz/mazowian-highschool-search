"""Save the rendered Omikron offer page of one area with a normal browser (manual use only).

One visit to the area page (Omikron needs JavaScript), no link following. A 403 or
any other error status stops the run: it is never retried or bypassed (no
CAPTCHA/login handling). Never run this in CI or in a loop. The terms of reuse are
not confirmed, so the script refuses to run without `--terms-confirmed`. Only
official public sources are configured (see ``omikron_offer.OmikronArea``). The
output must be outside the repository; `OUTPUT.html.meta.json` (`source_url`,
`retrieved_at`) is written next to it and read by ``omikron_offer.py``.

Usage: fetch_omikron_files.py --terms-confirmed AREA OUTPUT.html
       fetch_omikron_files.py --terms-confirmed --offer-api AREA OUTPUT_DIR   (real Omikron layout)

Real layout (checked on powiat piaseczynski, 14 Dec 2026): the page is a Nuxt app without an
offer table. The search button calls ``/omikron-public/api/offer/searchSubmit`` and opening a
school calls ``.../schoolDetails``; ``--offer-api`` saves those answers from one browser session.
"""
import datetime
import json
import os
import sys
from urllib.parse import urlsplit

from omikron_offer import AREAS, is_allowed_url

OFFER_SEARCH_PATH = "/omikron-public/offer/search"
PAUSE_MS = 3000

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


def parse_offer_api_args(argv):
    """Return (area, output directory) of the ``--offer-api`` mode; exit unless --terms-confirmed is given."""
    args = [a for a in argv[1:] if a not in ("--terms-confirmed", "--offer-api")]
    usage = "usage: fetch_omikron_files.py --terms-confirmed --offer-api AREA(%s) OUTPUT_DIR" % "|".join(AREAS)
    if len(args) != 2 or "--terms-confirmed" not in argv:
        sys.exit(usage + "\nRefusing to download: the terms of reuse are not confirmed. "
                 "Pass --terms-confirmed only after confirming them.")
    if args[0] not in AREAS:
        sys.exit(usage)
    return AREAS[args[0]], args[1]


def main_offer_api(argv):
    """One browser session: open the offer search, press the search button, then open each school once.

    The pages call their own JSON API with a token the page itself obtains, so the answers are taken from
    the page's own requests (never replayed outside the page). Schools are opened one after another with a
    pause; any 403/429 or other error status of the API stops the run (no retry, no bypass)."""
    area, output = parse_offer_api_args(argv)
    if not is_outside_repo(output):
        sys.exit("output must be outside the repository")
    os.makedirs(output, exist_ok=True)
    start_url = area.page_url.rstrip("/") + OFFER_SEARCH_PATH
    print("Jedna sesja na %s (wyszukanie + otwarcie kazdej szkoly, z pauzami). Warunki ponownego uzycia nie sa "
          "potwierdzone: nie umieszczaj plikow w repozytorium. Nie uruchamiaj w petli ani w CI." % area.page_url)
    from playwright.sync_api import sync_playwright  # see requirements-fetch.txt

    answers, failed = {}, []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1700, "height": 1300}, locale="pl-PL",
            extra_http_headers={"Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5"},
        )
        # Nothing leaves the area host: map tiles and any other outside request are aborted.
        context.route("**/*", lambda route: route.continue_() if is_allowed_url(area, route.request.url) else route.abort())

        def on_response(response):
            if not is_allowed_url(area, response.url) or "/api/" not in response.url:
                return
            if response.status >= 400:
                failed.append(response.status)
                return
            name = response.url.rsplit("/", 1)[-1]
            if name in ("searchSubmit", "schoolDetails") and "json" in response.headers.get("content-type", ""):
                body = response.request.post_data_json or {}
                answers[(name, body.get("schoolId"))] = response.text()

        context.on("response", on_response)
        page = context.new_page()
        status = page.goto(start_url, wait_until="networkidle").status
        check_status(status)
        page.wait_for_timeout(PAUSE_MS)
        page.get_by_role("button", name="Wyszukaj").click()
        page.wait_for_timeout(PAUSE_MS)
        page.wait_for_load_state("networkidle")
        if failed:
            browser.close()
            sys.exit("API returned status %s: stopping, not retrying or bypassing" % failed[0])
        search = answers.get(("searchSubmit", None))
        if search is None:
            browser.close()
            sys.exit("no search answer: the page layout differs from the adapter's assumptions")
        schools = json.loads(search)["schoolOfferList"]
        cards = page.locator("div[data-active]")
        if cards.count() != len(schools):
            browser.close()
            sys.exit("the page lists %d schools but the search answer has %d: layout changed" % (cards.count(), len(schools)))
        for index, entry in enumerate(schools):
            school_id = entry["schoolShort"]["id"]
            cards.nth(index).click()
            page.wait_for_timeout(PAUSE_MS)
            if ("schoolDetails", school_id) not in answers:
                details = page.locator("button:visible", has_text="Szczegóły")
                if details.count():
                    details.first.click()
                    page.wait_for_timeout(PAUSE_MS)
            page.wait_for_load_state("networkidle")
            if failed:
                break
            if ("schoolDetails", school_id) not in answers:
                failed.append("no details answer for school %s" % school_id)
                break
            print("school", school_id, "ok")
        browser.close()
    if failed:
        sys.exit("stopped (%s): not retrying or bypassing; partial answers are not written" % failed[0])
    with open(os.path.join(output, "search.json"), "w", encoding="utf-8") as f:
        f.write(search)
    for (name, school_id), text in answers.items():
        if name == "schoolDetails":
            with open(os.path.join(output, "school-%s.json" % school_id), "w", encoding="utf-8") as f:
                f.write(text)
    with open(os.path.join(output, "offer.meta.json"), "w", encoding="utf-8") as meta:
        json.dump({
            "source_url": start_url,
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, meta)
    print("saved", len(schools), "schools to", output)


def main(argv):
    if "--offer-api" in argv:
        return main_offer_api(argv)
    area, output = parse_args(argv)
    if not is_outside_repo(output):
        sys.exit("output must be outside the repository")
    print("Jedna wizyta na %s. Warunki ponownego uzycia nie sa potwierdzone: "
          "nie umieszczaj pliku w repozytorium. Nie uruchamiaj w petli ani w CI." % area.page_url)
    from playwright.sync_api import sync_playwright  # see requirements-fetch.txt

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            locale="pl-PL", extra_http_headers={"Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5"},
        )
        # Navigations (including redirects) off the area host are blocked; the page's own scripts,
        # styles and data requests may come from its CDN or API hosts, which are only listed below.
        hosts = set()

        def guard(route):
            request = route.request
            hosts.add(urlsplit(request.url).hostname)
            if request.is_navigation_request() and not is_allowed_url(area, request.url):
                route.abort()
            else:
                route.continue_()

        context.route("**/*", guard)
        page = context.new_page()
        response = page.goto(area.page_url, wait_until="networkidle")
        status = response.status if response else None
        print("status %s, headers %s" % (status, json.dumps(response.headers if response else {})))
        print("request hosts:", ", ".join(sorted(h for h in hosts if h)))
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
