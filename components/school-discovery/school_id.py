"""Shared school identity function (school-discovery, owner decisions of issue #41).

An id is created once from district and normalized name and then frozen: it is kept
in ``schools.json`` and loaded back into the registry, never recomputed. Rules (see
the school-discovery and school-data-format briefs):

* same district and name, both street and school type known and equal: the same school;
* same key but a different known street or school type: a new id with a numeric suffix;
* same key but the street or type of either side unknown: a single such candidate is
  the same school (name fallback); two or more are flagged ``ambiguous_key`` for
  review and the first is kept (never merged silently);
* a name missing from a non-empty registry: a new id flagged ``possible_rename``;
* aliases (former names) of an existing school resolve to its id.

Source adapters must call this function instead of inventing their own scheme.
"""
import re
import unicodedata
from dataclasses import dataclass, field

EXTRA_LETTERS = str.maketrans({"ł": "l", "Ł": "L", "ø": "o", "đ": "d"})


def ascii_fold(text):
    text = unicodedata.normalize("NFKD", str(text).translate(EXTRA_LETTERS))
    return "".join(c for c in text if not unicodedata.combining(c))


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", ascii_fold(text).lower()).strip("-")


def name_key(text):
    """Comparison key: no diacritics, lower case, punctuation and spacing collapsed."""
    return re.sub(r"[^a-z0-9]+", " ", ascii_fold(text or "").lower()).strip()


def base_id(district, name):
    return "-".join(part for part in (slugify(district), slugify(name)) if part)


@dataclass
class Resolution:
    school_id: str
    flags: list = field(default_factory=list)
    created: bool = False
    candidates: list = field(default_factory=list)


class IdRegistry:
    """Known schools (previous ``schools.json`` records) plus the ones added by ``resolve``."""

    def __init__(self, existing=(), flag_unknown_names=None):
        self.entries = []
        for record in existing:
            names = [record.get("name")] + list(record.get("aliases") or [])
            self._add(record["school_id"], record.get("district"), names, record.get("street"), record.get("school_type"))
        self.flag_unknown_names = bool(self.entries) if flag_unknown_names is None else flag_unknown_names

    def _add(self, school_id, district, names, street, school_type):
        self.entries.append({
            "id": school_id, "district": name_key(district), "names": {name_key(n) for n in names if n},
            "street": name_key(street) or None, "type": school_type or None,
        })

    def _free_id(self, base):
        taken = {e["id"] for e in self.entries}
        candidate, number = base, 2
        while candidate in taken:
            candidate = "%s-%d" % (base, number)
            number += 1
        return candidate

    def _create(self, district, name, street, school_type, flags):
        school_id = self._free_id(base_id(district, name))
        self._add(school_id, district, [name], street, school_type)
        return Resolution(school_id, flags, created=True)

    def resolve(self, district, name, street=None, school_type=None):
        district_key, key, street_key = name_key(district), name_key(name), name_key(street) or None
        same_key = [e for e in self.entries if e["district"] == district_key and key in e["names"]]
        if not same_key:
            return self._create(district, name, street, school_type, ["possible_rename"] if self.flag_unknown_names else [])
        uncertain = []
        for entry in same_key:
            if entry["street"] == street_key and entry["type"] == (school_type or None):
                return Resolution(entry["id"])
            street_known = street_key and entry["street"]
            type_known = school_type and entry["type"]
            if (street_known and street_key != entry["street"]) or (type_known and school_type != entry["type"]):
                continue
            if street_known and type_known:
                return Resolution(entry["id"])
            uncertain.append(entry["id"])
        if len(uncertain) == 1:
            return Resolution(uncertain[0])
        if uncertain:
            return Resolution(uncertain[0], ["ambiguous_key"], candidates=uncertain)
        return self._create(district, name, street, school_type, [])
