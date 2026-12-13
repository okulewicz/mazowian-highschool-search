import unittest

import warsaw_plan as wp

TITLE = ("Plan naboru do klas pierwszych szkol ponadpodstawowych na rok szkolny 2026/2027",) + (None,) * 7
HEADER = ("Dzielnica", "Typ      szkoły", "Nazwa szkoły", "Ulica", "Typ     oddziału", "Zawód lub język", "Plan naboru", None)
HEADER2 = (None, "typ", None, None, None, None, "Liczba oddziałów", "liczba miejsc")
LEGEND = (None, None, "Typy oddziałów:", None, None, None, None, None)


def sheet(*data):
    return [TITLE, HEADER, HEADER2] + list(data) + [(None,) * 8, LEGEND]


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
        self.assertEqual(meta["note_rows_skipped"], 1)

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
        ))
        r = records[0]
        self.assertEqual(r["class_type"], "dwujezyczny")
        self.assertEqual(r["language_track_raw"], "ang. - niem.")
        self.assertIsNone(r["profession_raw"])
        self.assertIsNone(r["street"])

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


if __name__ == "__main__":
    unittest.main()
