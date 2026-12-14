"""Download the Warsaw admission plan XLSX with a normal browser (manual use only).

One visit to the admission plan page and one file download, with a regular
(visible-to-the-site, not disguised) Playwright Chromium. Never run this in CI
or in a loop. The terms of reuse of the file are not confirmed; keep the file
outside the repository.

Disabled by default: the terms of reuse are not confirmed, so the script refuses
to run without the explicit flag `--terms-confirmed`, which means the operator
has confirmed the terms. It also writes `OUTPUT.xlsx.meta.json` (`source_url`,
`retrieved_at`) that `warsaw_plan.py` reads.

Usage: fetch_warsaw_files.py --terms-confirmed OUTPUT.xlsx
"""
import datetime
import json
import sys
from urllib.parse import urlsplit

PAGE_URL = "https://edukacja.um.warszawa.pl/plan-naboru"
NOTICE = (
    "Jedna wizyta na %s i jeden plik. Warunki ponownego uzycia plikow Warszawy "
    "nie sa potwierdzone: nie umieszczaj pobranego pliku w repozytorium. "
    "Nie uruchamiaj w petli ani w CI." % PAGE_URL
)


# The page links its files on the city's own document CDN, not on the page host.
ALLOWED_HOSTS = (urlsplit(PAGE_URL).hostname, "cdn.um.warszawa.pl")


def is_allowed_url(url):
    """True only for https URLs on the page host or the official document CDN (links and redirects)."""
    parts = urlsplit(url or "")
    return parts.scheme == "https" and parts.hostname in ALLOWED_HOSTS


def pick_xlsx_links(hrefs):
    """Return the distinct absolute https XLSX URLs on the page host, in page order."""
    found = []
    for href in hrefs:
        if not href:
            continue
        if is_allowed_url(href) and any(s.lower().endswith(".xlsx") for s in urlsplit(href).path.split("/")) and href not in found:
            found.append(href)
    return found


def parse_args(argv):
    """Return the output path; exit with a message unless --terms-confirmed is given."""
    args = [a for a in argv[1:] if a != "--terms-confirmed"]
    if len(args) != 1 or len(argv) - 1 == len(args):
        sys.exit(
            "usage: fetch_warsaw_files.py --terms-confirmed OUTPUT.xlsx\n"
            "Refusing to download: the terms of reuse of the Warsaw files are not "
            "confirmed. Pass --terms-confirmed only after confirming them."
        )
    return args[0]


def main(argv):
    output = parse_args(argv)
    print(NOTICE)
    from playwright.sync_api import sync_playwright  # see requirements-fetch.txt

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            accept_downloads=True, locale="pl-PL",
            extra_http_headers={"Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5"},
        )
        # Navigations (including redirects and the download itself) off the page host are blocked.
        context.route(
            "**/*",
            lambda route: route.continue_()
            if not route.request.is_navigation_request() or is_allowed_url(route.request.url)
            else route.abort(),
        )
        page = context.new_page()
        page.goto(PAGE_URL, wait_until="load")
        hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
        links = pick_xlsx_links(hrefs)
        if len(links) != 1:
            browser.close()
            sys.exit("expected exactly one XLSX link, found %d: %s" % (len(links), links))
        with page.expect_download() as info:
            page.evaluate(
                "url => [...document.querySelectorAll('a[href]')].find(e => e.href === url).click()",
                links[0],
            )
        if not is_allowed_url(info.value.url):
            browser.close()
            sys.exit("download URL is not an https URL on the page host: refusing to save")
        info.value.save_as(output)
        browser.close()
    with open(output + ".meta.json", "w", encoding="utf-8") as meta:
        json.dump({
            "source_url": PAGE_URL,
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, meta)
    print("saved", output)


if __name__ == "__main__":
    main(sys.argv)
