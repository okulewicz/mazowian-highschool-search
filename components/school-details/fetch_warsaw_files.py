"""Download the Warsaw admission plan XLSX with a normal browser (manual use only).

One visit to the admission plan page and one file download, with a regular
(visible-to-the-site, not disguised) Playwright Chromium. Never run this in CI
or in a loop. The terms of reuse of the file are not confirmed; keep the file
outside the repository.

Usage: fetch_warsaw_files.py OUTPUT.xlsx
"""
import sys

PAGE_URL = "https://edukacja.um.warszawa.pl/plan-naboru"
NOTICE = (
    "Jedna wizyta na %s i jeden plik. Warunki ponownego uzycia plikow Warszawy "
    "nie sa potwierdzone: nie umieszczaj pobranego pliku w repozytorium. "
    "Nie uruchamiaj w petli ani w CI." % PAGE_URL
)


def pick_xlsx_links(hrefs):
    """Return the distinct hrefs that point to an XLSX file, in page order."""
    found = []
    for href in hrefs:
        if href and ".xlsx" in href.lower().split("?")[0] and href not in found:
            found.append(href)
    return found


def main(argv):
    if len(argv) != 2:
        sys.exit("usage: fetch_warsaw_files.py OUTPUT.xlsx")
    print(NOTICE)
    from playwright.sync_api import sync_playwright  # see requirements-fetch.txt

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(accept_downloads=True).new_page()
        page.goto(PAGE_URL, wait_until="load")
        hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
        links = pick_xlsx_links(hrefs)
        if len(links) != 1:
            browser.close()
            sys.exit("expected exactly one XLSX link, found %d: %s" % (len(links), links))
        selector = 'a[href="%s"]' % links[0].replace('"', '%22')
        with page.expect_download() as info:
            page.eval_on_selector(selector, "e => e.click()")
        info.value.save_as(argv[1])
        browser.close()
    print("saved", argv[1])


if __name__ == "__main__":
    main(sys.argv)
