"""Download a Warsaw admission file with a normal browser (manual use only).

Default mode: the admission plan XLSX from the plan page. With `--points`: the
"Minimalna liczba punktow" PDF from the city's article that links it. One visit
to the page and one file download, with a regular (visible-to-the-site, not
disguised) Playwright Chromium. Never run this in CI or in a loop. The terms of
reuse of the files are not confirmed; keep the files outside the repository.

Disabled by default: the terms of reuse are not confirmed, so the script refuses
to run without the explicit flag `--terms-confirmed`, which means the operator
has confirmed the terms (or uses the file locally only, owner decision of
14 Dec 2026). It also writes `OUTPUT.meta.json` (`source_url` = the downloaded file,
`retrieved_at`) that `warsaw_plan.py` and `warsaw_thresholds.py` read.

Usage: fetch_warsaw_files.py --terms-confirmed [--points] OUTPUT
"""
import datetime
import json
import sys
from urllib.parse import unquote_plus, urlsplit

PAGE_URL = "https://edukacja.um.warszawa.pl/plan-naboru"
POINTS_PAGE_URL = "https://edukacja.um.warszawa.pl/-/minimalna-liczba-punktow-1"
POINTS_TITLE = "minimalna liczba punkt"
NOTICE = (
    "Jedna wizyta na %s i jeden plik. Warunki ponownego uzycia plikow Warszawy "
    "nie sa potwierdzone: nie umieszczaj pobranego pliku w repozytorium. "
    "Nie uruchamiaj w petli ani w CI."
)


# The pages link their files on the city's own document CDN, not on the page host.
ALLOWED_HOSTS = (urlsplit(PAGE_URL).hostname, "cdn.um.warszawa.pl")


def is_allowed_url(url):
    """True only for https URLs on the page host or the official document CDN (links and redirects)."""
    parts = urlsplit(url or "")
    return parts.scheme == "https" and parts.hostname in ALLOWED_HOSTS


def has_extension(url, extension):
    """True when a path segment ends with the extension (the CDN adds a uuid segment after the name)."""
    return any(s.lower().endswith(extension) for s in urlsplit(url).path.split("/"))


def pick_xlsx_links(hrefs):
    """Return the distinct absolute https XLSX URLs on the page host, in page order."""
    found = []
    for href in hrefs:
        if not href:
            continue
        if is_allowed_url(href) and has_extension(href, ".xlsx") and href not in found:
            found.append(href)
    return found


def pick_points_links(anchors):
    """Return the distinct allowed PDF URLs titled "Minimalna liczba punktow", in page order.

    ``anchors`` are (href, link text) pairs; the title may be in the text or in the file name.
    """
    found = []
    for href, text in anchors:
        if not href or not is_allowed_url(href) or not has_extension(href, ".pdf"):
            continue
        title = " ".join(((text or "") + " " + unquote_plus(urlsplit(href).path)).lower().split())
        if POINTS_TITLE in title and href not in found:
            found.append(href)
    return found


def parse_args(argv):
    """Return (output path, points mode); exit with a message unless --terms-confirmed is given."""
    flags = {"--terms-confirmed", "--points"}
    args = [a for a in argv[1:] if a not in flags]
    if len(args) != 1 or "--terms-confirmed" not in argv[1:]:
        sys.exit(
            "usage: fetch_warsaw_files.py --terms-confirmed [--points] OUTPUT\n"
            "Refusing to download: the terms of reuse of the Warsaw files are not "
            "confirmed. Pass --terms-confirmed only after confirming them."
        )
    return args[0], "--points" in argv[1:]


def main(argv):
    output, points = parse_args(argv)
    page_url = POINTS_PAGE_URL if points else PAGE_URL
    print(NOTICE % page_url)
    from playwright.sync_api import sync_playwright  # see requirements-fetch.txt

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            accept_downloads=True, locale="pl-PL",
            extra_http_headers={"Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5"},
        )
        # Navigations (including redirects and the download itself) off the allowed hosts are blocked.
        context.route(
            "**/*",
            lambda route: route.continue_()
            if not route.request.is_navigation_request() or is_allowed_url(route.request.url)
            else route.abort(),
        )
        page = context.new_page()
        response = page.goto(page_url, wait_until="load")
        if response is None or response.status != 200:
            status = response.status if response else None
            headers = response.headers if response else {}
            browser.close()
            sys.exit("page returned HTTP %s (not retried, not worked around); headers: %s" % (status, headers))
        anchors = page.eval_on_selector_all("a[href]", "els => els.map(e => [e.href, e.textContent])")
        links = pick_points_links(anchors) if points else pick_xlsx_links([a[0] for a in anchors])
        if len(links) != 1:
            browser.close()
            sys.exit("expected exactly one %s link, found %d: %s" % ("points PDF" if points else "XLSX", len(links), links))
        with page.expect_download() as info:
            # Same tab: a link opened in a new tab would raise the download on another page.
            page.evaluate(
                "url => { const e = [...document.querySelectorAll('a[href]')].find(e => e.href === url);"
                " e.removeAttribute('target'); e.click(); }",
                links[0],
            )
        download = info.value
        if not is_allowed_url(download.url):
            browser.close()
            sys.exit("download URL is not an https URL on the allowed hosts: refusing to save")
        download.save_as(output)
        browser.close()
    with open(output + ".meta.json", "w", encoding="utf-8") as meta:
        json.dump({
            "source_url": download.url,
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, meta)
    print("saved", output)


if __name__ == "__main__":
    main(sys.argv)
