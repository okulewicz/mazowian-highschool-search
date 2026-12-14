import json
import os
import tempfile
import unittest

import warsaw_thresholds as wt

SAMPLE = """Lp Dzielnica Nazwa szkoły Nazwa oddziału / grupy rekrutacyjnej Typ oddziału
Min. liczba
punktów
Max. liczba
punktów
Mediana
punktów
1 Bemowo Testowe Liceum Ogólnokształcące im. Jana- Kowalskiego 1AH - (O) - geo, his, ang (ang - hisz) ogólnodostępny 135,85 165,25 143,25
2 Bemowo Testowe Liceum Ogólnokształcące im. Jana- Kowalskiego 1C - (O) - biol, chem, ang (ang - niem) ogólnodostępny 153,55 Laureat 160,05
3 Białołęka Przykładowe Liceum 1C - (I/o) - biz, geo, ang (ang - hisz, niem)
integracyjny -
część
ogólnodostępna
139,90 157,60 144,30
4 Żoliborz Przykładowe Liceum z Oddziałami Dwujęzycznymi 1DF1 - (D) - biol, chem, ang (fr*D - ang (K)) dwujęzyczny 150,55 197,80 163,53
5 Wola Technikum Testowe 1T - (T) - technik programista ogólnodostępny 120,00 130,00 125,00
6 Mokotów
Technikum Przykładowe w Zespole Szkół nr \n1 \n1ap - (O) - Technik programista - mat (ang - niem) ogólnodostępny 97,30 165,35 118,45
7 Praga Południe Liceum im. Jana Nowaka-
Jeziorańskiego 1A PŁ - pływanie - (S) - biol, geo, ang (ang - niem) sportowy 120,00 250,50 140,00
8 Praga Północ Technikum Budowlane nr 5 kt1 kt2 - (O) - Technik budownictwa - mat, fiz (ang - niem) ogólnodostępny 90,00 120,00 100,00
9 Wola LXIX Liceum Ogólnokształcące im. Bohaterów Powstania Warszawskiego 1944 1/1 - (O) - mat, fiz, inf (ang - niem) ogólnodostępny 150,00 170,00 160,00
10 Wola Branżowa Szkoła I Stopnia nr 9 1Aw - (O) - Wielozawodowa - ang (P), ros (P) ogólnodostępny 40,00 80,00 60,00
11 Ochota CII Liceum Ogólnokształcące A - (I/o) - pol, his, ang (ang - fr) integracyjny - część ogólnodostępna 130,00 150,00 140,00
12 Bielany Szkoła Mistrzostwa Sportowego 1 LB/pływ. - (MS) - biol, geo (ang - niem) mistrzostwa sportowego 100,00 180,00 150,00
 Minimalna liczba punktów, z jaką kandydaci zostali zakwalifikowani do przyjęcia na rok szk. 2026/2027
Data przygotowania raportu: 20.07.2026
"""


class ParseTextTest(unittest.TestCase):
    def setUp(self):
        self.records, self.unparsed = wt.parse_text(SAMPLE)

    def test_parses_all_rows_and_skips_header(self):
        self.assertEqual([r["lp"] for r in self.records], list(range(1, 13)))
        self.assertEqual(self.unparsed, [])

    def test_class_fields_and_points(self):
        first = self.records[0]
        self.assertEqual(first["school"], "Testowe Liceum Ogólnokształcące im. Jana- Kowalskiego")
        self.assertEqual(first["class_code"], "1AH")
        self.assertEqual(first["extended_subjects"], ["geo", "his", "ang"])
        self.assertEqual(first["languages"], "ang - hisz")
        self.assertEqual(first["class_type"], "ogólnodostępny")
        self.assertEqual(
            (first["min_points"], first["max_points"], first["median_points"]), (135.85, 165.25, 143.25)
        )

    def test_laureate_is_not_a_number(self):
        second = self.records[1]
        self.assertIsNone(second["max_points"])
        self.assertEqual(second["special"], {"max": "Laureat"})

    def test_wrapped_class_type_and_nested_brackets(self):
        self.assertEqual(self.records[2]["class_type"], "integracyjny - część ogólnodostępna")
        self.assertEqual(self.records[3]["languages"], "fr*D - ang (K)")
        self.assertEqual(self.records[3]["class_type"], "dwujęzyczny")

    def test_unrecognised_layout_keeps_raw_label_without_guessing(self):
        vocational = self.records[4]
        self.assertEqual(vocational["class_label"], "1T - (T) - technik programista ogólnodostępny")
        self.assertIsNone(vocational["extended_subjects"])
        self.assertEqual(vocational["class_type"], "ogólnodostępny")

    def test_unknown_trailing_word_without_brackets_is_not_a_class_type(self):
        self.assertEqual(wt.split_label("1T - (T) - technik programista"), (None, None, None, None))

    def test_metadata_keeps_admission_cycle_and_report_date(self):
        self.assertEqual(
            wt.extract_metadata(SAMPLE),
            {"admission_cycles": ["2026/2027"], "report_dates": ["2026-07-20"]},
        )

    def test_vocational_label_keeps_profession_apart_from_subjects(self):
        technikum = self.records[5]
        self.assertEqual(technikum["district"], "Mokotów")
        self.assertEqual(technikum["school"], "Technikum Przykładowe w Zespole Szkół nr 1")
        self.assertEqual(technikum["profession"], "Technik programista")
        self.assertEqual(technikum["extended_subjects"], ["mat"])
        self.assertEqual(technikum["languages"], "ang - niem")
        self.assertEqual(technikum["class_type"], "ogólnodostępny")
        self.assertEqual(technikum["median_points"], 118.45)

    def test_district_with_space_starts_a_row_and_is_normalised(self):
        self.assertEqual([r["district"] for r in self.records[6:8]], ["Praga-Południe", "Praga-Północ"])

    def test_line_wrapped_hyphen_is_joined(self):
        self.assertEqual(self.records[6]["school"], "Liceum im. Jana Nowaka-Jeziorańskiego")

    def test_multi_word_class_codes(self):
        codes = [(r["school"], r["class_code"]) for r in self.records[6:]]
        self.assertEqual(codes, [
            ("Liceum im. Jana Nowaka-Jeziorańskiego", "1A PŁ"),
            ("Technikum Budowlane nr 5", "kt1 kt2"),
            ("LXIX Liceum Ogólnokształcące im. Bohaterów Powstania Warszawskiego 1944", "1/1"),
            ("Branżowa Szkoła I Stopnia nr 9", "1Aw"),
            ("CII Liceum Ogólnokształcące", "A"),
            ("Szkoła Mistrzostwa Sportowego", "1 LB/pływ."),
        ])
        self.assertEqual([r["class_kind"] for r in self.records[6:]], ["S", "O", "O", "O", "I/o", "MS"])
        self.assertEqual(self.records[6]["extended_subjects"], ["biol", "geo", "ang"])
        self.assertEqual(self.records[11]["class_type"], "mistrzostwa sportowego")

    def test_code_words_left_in_the_school_name_are_moved_to_the_code(self):
        text = (
            "1 Wola Liceum im. Narcyzy Testowej 0W - (W) - fra (fr (P) - fr (P)) wstępna 156,60 192,88 170,63\n"
            "2 Wola Liceum im. Narcyzy Testowej A 1 - (O) - pol, his (ang - fr) ogólnodostępny 160,95 170,00 163,85\n"
            "3 Wola Liceum im. Narcyzy Testowej L S - (D) - biol, chem (fr*D - ang (K)) dwujęzyczny 169,05 186,90 176,85\n"
            "4 Targówek Technikum nr 30 im. Mieszka I I TD - (O) - mat (Technik drzewny - ang) ogólnodostępny 83,50 159,95 107,40\n"
            "5 Targówek Branżowa Szkoła nr 41 im. Mieszka I 1F - (O) - Fryzjer - ang ogólnodostępny 44,20 114,70 60,05\n"
        )
        records, unparsed = wt.parse_text(text)
        self.assertEqual(unparsed, [])
        self.assertEqual([(r["school"], r["class_code"]) for r in records], [
            ("Liceum im. Narcyzy Testowej", "0W"),
            ("Liceum im. Narcyzy Testowej", "A 1"),
            ("Liceum im. Narcyzy Testowej", "L S"),
            ("Technikum nr 30 im. Mieszka I", "I TD"),
            ("Branżowa Szkoła nr 41 im. Mieszka I", "1F"),
        ])
        self.assertEqual(records[1]["extended_subjects"], ["pol", "his"])

    def test_profession_never_lands_in_languages(self):
        cases = {
            "1ai - (O) - mat (Technik informatyk - ang - niem) ogólnodostępny":
                (["mat"], "ang - niem", "ogólnodostępny", "Technik informatyk"),
            "1AE1 - (O) - ang (Technik ekonomista - ang (K) - ros (P)) ogólnodostępny":
                (["ang"], "ang (K) - ros (P)", "ogólnodostępny", "Technik ekonomista"),
            "1A - (O) - ang (Technik żywienia i usług gastronomicznych - ang - hisz, wł) ogólnodostępny":
                (["ang"], "ang - hisz, wł", "ogólnodostępny", "Technik żywienia i usług gastronomicznych"),
            "1 A - (O) - Technik informatyk - ang ogólnodostępny":
                (None, None, "ogólnodostępny", "Technik informatyk"),
            "1A - (O) - Kucharz - ang ogólnodostępny": (None, None, "ogólnodostępny", "Kucharz"),
            "1X - (O) - Technik A - mat (Technik B - ang) ogólnodostępny": (None, None, "ogólnodostępny", None),
        }
        for label, expected in cases.items():
            self.assertEqual(wt.split_label(label), expected, label)

    def test_unbalanced_language_note_is_not_guessed(self):
        branch = self.records[9]
        self.assertEqual(branch["profession"], "Wielozawodowa")
        self.assertIsNone(branch["extended_subjects"])
        self.assertIsNone(branch["languages"])

    def test_malformed_row_is_reported(self):
        records, unparsed = wt.parse_text("7 Wola Brak liczb w wierszu\n")
        self.assertEqual(records, [])
        self.assertEqual(len(unparsed), 1)


class DocumentTest(unittest.TestCase):
    def test_provenance_comes_from_the_download_sidecar(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "points.pdf")
            self.assertIsNone(wt.build_document(SAMPLE, path)["metadata"]["source_url"])
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://example.test/minimalna", "retrieved_at": "2026-12-14T20:00:00Z"}, f)
            document = wt.build_document(SAMPLE, path)
        metadata = document["metadata"]
        self.assertEqual((metadata["source_url"], metadata["retrieved_at"]), ("https://example.test/minimalna", "2026-12-14T20:00:00Z"))
        self.assertEqual((metadata["source_file"], metadata["admission_cycles"]), ("points.pdf", ["2026/2027"]))
        self.assertEqual(len(document["records"]), 12)


if __name__ == "__main__":
    unittest.main()
