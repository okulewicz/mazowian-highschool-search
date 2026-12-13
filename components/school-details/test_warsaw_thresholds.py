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
 Minimalna liczba punktów, z jaką kandydaci zostali zakwalifikowani do przyjęcia na rok szk. 2026/2027
Data przygotowania raportu: 20.07.2026
"""


class ParseTextTest(unittest.TestCase):
    def setUp(self):
        self.records, self.unparsed = wt.parse_text(SAMPLE)

    def test_parses_all_rows_and_skips_header(self):
        self.assertEqual([r["lp"] for r in self.records], [1, 2, 3, 4, 5, 6])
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
        self.assertEqual(wt.split_label("1T - (T) - technik programista"), (None, None, None))

    def test_metadata_keeps_admission_cycle_and_report_date(self):
        self.assertEqual(
            wt.extract_metadata(SAMPLE),
            {"admission_cycles": ["2026/2027"], "report_dates": ["2026-07-20"]},
        )

    def test_vocational_label_with_profession_is_not_split_into_subjects(self):
        technikum = self.records[5]
        self.assertEqual(technikum["district"], "Mokotów")
        self.assertEqual(technikum["school"], "Technikum Przykładowe w Zespole Szkół nr 1")
        self.assertIsNone(technikum["extended_subjects"])
        self.assertIsNone(technikum["languages"])
        self.assertEqual(technikum["class_type"], "ogólnodostępny")
        self.assertEqual(technikum["median_points"], 118.45)

    def test_malformed_row_is_reported(self):
        records, unparsed = wt.parse_text("7 Wola Brak liczb w wierszu\n")
        self.assertEqual(records, [])
        self.assertEqual(len(unparsed), 1)


if __name__ == "__main__":
    unittest.main()
