import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import fetch_warsaw_files as fetch
import warsaw_plan as wp

TITLE = ("Plan naboru do klas pierwszych szkol ponadpodstawowych na rok szkolny 2026/2027",) + (None,) * 7
HEADER = (
    "Dzielnica", "Typ      szkoły", "Nazwa szkoły", "Ulica", "Typ     oddziału",
    "Zawód lub język w oddziałach dwujęzycznych", "Plan naboru   na rok szkolny 2026/2027", None,
)
HEADER2 = (None, "typ", None, None, None, None, "Liczba oddziałów", "liczba miejsc")
LEGEND = (None, None, "Typy oddziałów:", None, None, None, None, None)
LEGEND2 = (None, None, "O -  oddz. ogólnodostępny", "S - oddz. sportowy", None, None, None, None)


def sheet(*data):
    return [TITLE, HEADER, HEADER2] + list(data) + [(None,) * 8, LEGEND, LEGEND2]


class ParseRowsTest(unittest.TestCase):
    def test_plain_lo_with_empty_cells_and_half_group(self):
        records, unparsed, meta = wp.parse_rows(sheet(
            ("Wola ", "LO", "Testowe  Liceum nr 1", "Przykladowa", "O", None, 0.5, 16),
        ))
        self.assertEqual(unparsed, [])
        r = records[0]
        self.assertEqual(r["district"], "Wola")
        self.assertEqual(r["name"], "Testowe Liceum nr 1")
        self.assertEqual(r["school_type"], "LO")
        self.assertEqual(r["class_type"], "ogolnodostepny")
        self.assertEqual(r["groups_count"], 0.5)
        self.assertEqual(r["seats"], 16)
        self.assertIsNone(r["profession_raw"])
        self.assertIsNone(r["language_track_raw"])
        self.assertEqual(r["school_year"], "2026/2027")
        self.assertEqual(r["source_row"], 4)
        self.assertEqual(meta["legend_rows_skipped"], 2)

    def test_technikum_keeps_raw_profession(self):
        records, unparsed, _ = wp.parse_rows(sheet(
            ("Bemowo", "T", "Technikum Testowe", "Wymyslona", "I", "technik  programista", 1, 30),
        ))
        self.assertEqual(unparsed, [])
        self.assertEqual(records[0]["school_type"], "technikum")
        self.assertEqual(records[0]["profession_raw"], "technik programista")
        self.assertEqual(records[0]["class_type"], "integracyjny")

    def test_bilingual_keeps_raw_language(self):
        records, _, _ = wp.parse_rows(sheet(
            ("Ochota", "LO", "Liceum Dwujezyczne", None, "D", "ang. - niem.", 2, 56),
            ("Ochota", "T", "Technikum Dwujezyczne", None, "D", "ang.", 1, 28),
        ))
        r = records[0]
        self.assertEqual(r["class_type"], "dwujezyczny")
        self.assertEqual(r["language_track_raw"], "ang. - niem.")
        self.assertIsNone(r["profession_raw"])
        self.assertIsNone(r["street"])
        self.assertEqual(records[1]["language_track_raw"], "ang.")
        self.assertIsNone(records[1]["profession_raw"])

    def test_data_beyond_column_eight_goes_to_unparsed(self):
        records, unparsed, _ = wp.parse_rows(sheet(
            ("Wola", "LO", "Szkola", "Ulica", "O", None, 1, 30, "nowa kolumna"),
        ))
        self.assertEqual(records, [])
        self.assertEqual(unparsed[0]["reason"], "data beyond column eight")

    def test_missing_numbers_are_null_not_zero(self):
        records, _, _ = wp.parse_rows(sheet(
            ("Ursus", "BS I st.", "Branzowa Testowa", "Ulica", "O", "kucharz", None, None),
        ))
        self.assertEqual(records[0]["school_type"], "branzowa I stopnia")
        self.assertIsNone(records[0]["groups_count"])
        self.assertIsNone(records[0]["seats"])

    def test_damaged_rows_go_to_unparsed(self):
        records, unparsed, _ = wp.parse_rows(sheet(
            ("Wola", "XX", "Szkola", "Ulica", "O", None, 1, 30),
            ("Wola", "LO", "Szkola", "Ulica", "Z", None, 1, 30),
            ("Wola", "LO", "Szkola", "Ulica", "O", None, "abc", 30),
            ("Wola", "LO", None, "Ulica", "O", None, 1, 30),
            ("Wola", "LO", "Dobra", "Ulica", "O", None, 1, 30),
        ))
        self.assertEqual(len(records), 1)
        self.assertEqual([u["row"] for u in unparsed], [4, 5, 6, 7])
        self.assertEqual(unparsed[0]["reason"], "unknown school type")

    def test_metadata_cycle(self):
        _, _, meta = wp.parse_rows(sheet())
        self.assertEqual(meta["admission_cycle"], "2026/2027")
        self.assertIsNone(wp.extract_cycle("2025/2026 oraz 2026/2027"))
        self.assertIsNone(wp.extract_cycle(None))

    def test_changed_layout_raises(self):
        with self.assertRaises(ValueError):
            wp.parse_rows([TITLE, ("Inne", "kolumny")])
        with self.assertRaises(ValueError):
            wp.parse_rows([TITLE, ("Dzielnica", "Nazwa", "Typ", "Ulica", "Typ oddziału")])

    def test_every_header_column_is_validated(self):
        for column in range(8):
            if column == 0:
                continue
            bad = list(HEADER)
            bad[column] = "Inna kolumna" if bad[column] is None else bad[column] + " x"
            with self.assertRaises(ValueError, msg="first header column %d" % column):
                wp.parse_rows([TITLE, tuple(bad), HEADER2])
        for column in range(1, 8):
            bad = list(HEADER2)
            bad[column] = "x" if bad[column] is None else bad[column] + " x"
            with self.assertRaises(ValueError, msg="second header column %d" % column):
                wp.parse_rows([TITLE, HEADER, tuple(bad)])
        with self.assertRaises(ValueError):
            wp.parse_rows([TITLE, HEADER])

    def test_only_blank_and_legend_rows_are_skipped(self):
        stray = (None, None, "Dopisek redakcji", None, None, None, None, None)
        half = (None, None, None, None, None, "zawod", None, None)
        records, unparsed, meta = wp.parse_rows(sheet(
            ("Wola", "LO", "Szkola", "Ulica", "O", None, 1, 30), stray, half,
        ))
        self.assertEqual(len(records), 1)
        self.assertEqual([u["row"] for u in unparsed], [5, 6])
        self.assertEqual(meta["legend_rows_skipped"], 2)

    def test_sidecar_gives_source_url_and_retrieval_time(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "plan.xlsx")
            self.assertEqual(wp.read_sidecar(path), (None, None))
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://example.test/plan", "retrieved_at": "2026-12-13T10:00:00Z"}, f)
            self.assertEqual(wp.read_sidecar(path), ("https://example.test/plan", "2026-12-13T10:00:00Z"))
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                f.write("[1]")
            self.assertEqual(wp.read_sidecar(path), (None, None))

    def test_invalid_retrieval_time_is_dropped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "plan.xlsx")
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://example.test/plan", "retrieved_at": "wczoraj"}, f)
            self.assertEqual(wp.read_sidecar(path), ("https://example.test/plan", None))

    def test_extra_header_column_raises(self):
        with self.assertRaises(ValueError):
            wp.parse_rows([TITLE, HEADER + ("Nowa kolumna",), HEADER2])
        with self.assertRaises(ValueError):
            wp.parse_rows([TITLE, HEADER, HEADER2 + ("x",)])

    def test_fractional_seats_go_to_unparsed(self):
        records, unparsed, _ = wp.parse_rows(sheet(
            ("Wola", "LO", "Szkola", "Ulica", "O", None, 0.5, 30.5),
        ))
        self.assertEqual(records, [])
        self.assertEqual(unparsed[0]["reason"], "seats must be a whole number")


class FetchGuardTest(unittest.TestCase):
    def test_sidecar_records_actual_download_url(self):
        playwright = MagicMock()
        browser = playwright.sync_playwright.return_value.__enter__.return_value.chromium.launch.return_value
        page = browser.new_context.return_value.new_page.return_value
        page.goto.return_value.status = 200
        linked_url = fetch.PAGE_URL + "/plan.xlsx"
        page.eval_on_selector_all.return_value = [(linked_url, "Plan naboru")]
        download = page.expect_download.return_value.__enter__.return_value.value
        download.url = "https://cdn.um.warszawa.pl/documents/1/Plan+naboru.xlsx/uuid?t=42"

        with tempfile.TemporaryDirectory() as folder, patch.dict("sys.modules", {"playwright.sync_api": playwright}):
            output = os.path.join(folder, "plan.xlsx")
            fetch.main(["fetch", "--terms-confirmed", output])
            download.save_as.assert_called_once_with(output)
            self.assertEqual(wp.read_sidecar(output)[0], download.url)

    def test_only_absolute_https_xlsx_on_page_host_are_picked(self):
        host = "https://edukacja.um.warszawa.pl"
        links = fetch.pick_xlsx_links([
            host + "/a/plan.xlsx?x=1", host + "/a/plan.xlsx?x=1", "https://evil.test/p.xlsx",
            "http://edukacja.um.warszawa.pl/p.xlsx", "/relative.xlsx", "file:///c:/p.xlsx",
            host + "/doc.pdf", None, "https://cdn.um.warszawa.pl/documents/1/Plan+naboru.xlsx/uuid?t=1",
        ])
        self.assertEqual(links, [host + "/a/plan.xlsx?x=1", "https://cdn.um.warszawa.pl/documents/1/Plan+naboru.xlsx/uuid?t=1"])

    def test_redirect_targets_must_be_https_on_page_host(self):
        self.assertTrue(fetch.is_allowed_url("https://edukacja.um.warszawa.pl/x"))
        self.assertTrue(fetch.is_allowed_url("https://cdn.um.warszawa.pl/documents/1/plan.xlsx"))
        for url in ("https://evil.test/x", "https://cdn.um.warszawa.pl.evil.test/x", "http://cdn.um.warszawa.pl/x", "http://edukacja.um.warszawa.pl/x", "https://127.0.0.1/x", None):
            self.assertFalse(fetch.is_allowed_url(url))

    def test_refuses_without_terms_flag(self):
        with self.assertRaises(SystemExit) as raised:
            fetch.parse_args(["fetch", "out.xlsx"])
        self.assertIn("not confirmed", str(raised.exception))
        with self.assertRaises(SystemExit):
            fetch.parse_args(["fetch", "--terms-confirmed"])

    def test_accepts_flag_with_output_path(self):
        self.assertEqual(fetch.parse_args(["fetch", "--terms-confirmed", "out.xlsx"]), ("out.xlsx", False))
        self.assertEqual(fetch.parse_args(["fetch", "--points", "--terms-confirmed", "p.pdf"]), ("p.pdf", True))
        with self.assertRaises(SystemExit):
            fetch.parse_args(["fetch", "--points", "p.pdf"])

    def test_points_mode_picks_only_the_titled_pdf_on_allowed_hosts(self):
        cdn = "https://cdn.um.warszawa.pl/documents/1/2/"
        pdf = cdn + "Minimalna+liczba+punkt%C3%B3w++2026+.pdf/uuid?t=1"
        links = fetch.pick_points_links([
            (pdf, " Minimalna liczba punktów 2026 (PDF, 2.1 MB) "), (pdf, "again"),
            (cdn + "Minimalna+liczba+punkt%C3%B3w++2026+.xlsx/uuid?t=1", "Minimalna liczba punktów 2026 (excel)"),
            (cdn + "Jak+policzy%C4%87+punkty.pdf/uuid", "Jak policzyć punkty"),
            ("https://evil.test/Minimalna+liczba+punktow.pdf", "Minimalna liczba punktów"),
            ("http://cdn.um.warszawa.pl/documents/x.pdf", "Minimalna liczba punktów"),
            (cdn + "raport.pdf/uuid", "Minimalna\n liczba  punktów 2026"), (None, "Minimalna liczba punktów"),
        ])
        self.assertEqual(links, [pdf, cdn + "raport.pdf/uuid"])


if __name__ == "__main__":
    unittest.main()
