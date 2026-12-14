import unittest

import school_id as sid


class NormalizeTest(unittest.TestCase):
    def test_slug_drops_diacritics_case_and_punctuation(self):
        self.assertEqual(sid.slugify("  Żółć, im. Łukasza  Gołębiowskiego "), "zolc-im-lukasza-golebiowskiego")

    def test_name_key_ignores_spacing_and_case(self):
        self.assertEqual(sid.name_key("Liceum  Nr 1"), sid.name_key("liceum nr 1"))

    def test_base_id_has_district_and_name(self):
        self.assertEqual(sid.base_id("Śródmieście", "Liceum Nr 5"), "srodmiescie-liceum-nr-5")


class ResolveTest(unittest.TestCase):
    def test_first_school_gets_a_plain_id_and_no_flags(self):
        registry = sid.IdRegistry()
        result = registry.resolve("Wola", "Testowe Liceum nr 1", street="Przykladowa", school_type="LO")
        self.assertEqual(result.school_id, "wola-testowe-liceum-nr-1")
        self.assertEqual(result.flags, [])
        self.assertTrue(result.created)

    def test_same_school_resolves_to_the_same_id(self):
        registry = sid.IdRegistry()
        first = registry.resolve("Wola", "Testowe Liceum nr 1", street="Przykladowa", school_type="LO")
        again = registry.resolve("Wola", "testowe  liceum Nr 1", street="Przykladowa", school_type="LO")
        self.assertEqual(again.school_id, first.school_id)
        self.assertFalse(again.created)
        self.assertEqual(again.flags, [])

    def test_different_street_or_type_gets_numeric_suffix(self):
        registry = sid.IdRegistry()
        a = registry.resolve("Wola", "Zespol Szkol nr 2", street="Jedna", school_type="LO")
        b = registry.resolve("Wola", "Zespol Szkol nr 2", street="Druga", school_type="LO")
        c = registry.resolve("Wola", "Zespol Szkol nr 2", street="Jedna", school_type="technikum")
        self.assertEqual([a.school_id, b.school_id, c.school_id],
                         ["wola-zespol-szkol-nr-2", "wola-zespol-szkol-nr-2-2", "wola-zespol-szkol-nr-2-3"])
        self.assertTrue(b.created and c.created)
        self.assertEqual(b.flags, [])

    def test_unknown_address_with_one_candidate_falls_back_to_name_without_flag(self):
        registry = sid.IdRegistry()
        known = registry.resolve("Wola", "Testowe Liceum nr 1", street="Przykladowa", school_type="LO")
        points_only = registry.resolve("Wola", "Testowe Liceum nr 1")
        self.assertEqual(points_only.school_id, known.school_id)
        self.assertEqual(points_only.flags, [])
        self.assertFalse(points_only.created)

    def test_unknown_address_with_two_candidates_is_flagged_not_guessed_silently(self):
        registry = sid.IdRegistry()
        a = registry.resolve("Wola", "Zespol nr 2", street="Jedna", school_type="LO")
        registry.resolve("Wola", "Zespol nr 2", street="Druga", school_type="LO")
        result = registry.resolve("Wola", "Zespol nr 2")
        self.assertEqual(result.school_id, a.school_id)
        self.assertEqual(result.flags, ["ambiguous_key"])
        self.assertEqual(result.candidates, ["wola-zespol-nr-2", "wola-zespol-nr-2-2"])

    def test_repeating_the_same_unknown_address_is_not_flagged(self):
        registry = sid.IdRegistry()
        first = registry.resolve("Wola", "Liceum bez adresu")
        again = registry.resolve("Wola", "Liceum bez adresu")
        self.assertEqual((again.school_id, again.flags), (first.school_id, []))

    def test_same_name_in_another_district_is_another_school(self):
        registry = sid.IdRegistry()
        a = registry.resolve("Wola", "Liceum nr 1", street="A", school_type="LO")
        b = registry.resolve("Ochota", "Liceum nr 1", street="A", school_type="LO")
        self.assertNotEqual(a.school_id, b.school_id)

    def test_new_name_in_a_loaded_registry_is_flagged_possible_rename(self):
        registry = sid.IdRegistry([{"school_id": "wola-stara-nazwa", "name": "Stara Nazwa", "district": "Wola",
                                    "street": "A", "school_type": "LO", "aliases": []}])
        result = registry.resolve("Wola", "Nowa Nazwa", street="A", school_type="LO")
        self.assertEqual(result.school_id, "wola-nowa-nazwa")
        self.assertEqual(result.flags, ["possible_rename"])

    def test_empty_registry_does_not_flag_rename_noise(self):
        self.assertEqual(sid.IdRegistry().resolve("Wola", "X", street="A", school_type="LO").flags, [])

    def test_existing_ids_are_frozen_and_aliases_match(self):
        registry = sid.IdRegistry([{"school_id": "wola-stara-nazwa", "name": "Nowa Nazwa", "district": "Wola",
                                    "street": "A", "school_type": "LO", "aliases": ["Stara Nazwa"]}])
        by_alias = registry.resolve("Wola", "Stara Nazwa", street="A", school_type="LO")
        by_name = registry.resolve("Wola", "Nowa Nazwa", street="A", school_type="LO")
        self.assertEqual(by_alias.school_id, "wola-stara-nazwa")
        self.assertEqual(by_name.school_id, "wola-stara-nazwa")
        self.assertEqual(by_alias.flags, [])

    def test_ids_are_stable_across_repeated_runs(self):
        rows = [("Wola", "A Liceum", "X", "LO"), ("Wola", "B Liceum", "Y", "LO"), ("Ochota", "A Liceum", "X", "LO")]
        first = sid.IdRegistry()
        ids = [first.resolve(d, n, street=s, school_type=t).school_id for d, n, s, t in rows]
        second = sid.IdRegistry([{"school_id": i, "name": n, "district": d, "street": s, "school_type": t, "aliases": []}
                                 for i, (d, n, s, t) in zip(ids, rows)])
        again = [second.resolve(d, n, street=s, school_type=t) for d, n, s, t in rows]
        self.assertEqual([r.school_id for r in again], ids)
        self.assertTrue(all(not r.created and not r.flags for r in again))


if __name__ == "__main__":
    unittest.main()
