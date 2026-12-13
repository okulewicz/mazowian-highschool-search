"""Create a tiny, synthetic OSM/GTFS snapshot for offline integration tests."""

import csv
import hashlib
import io
import json
import struct
import zipfile
from pathlib import Path


def varint(number):
    output = bytearray()
    while number > 127:
        output.append((number & 127) | 128)
        number >>= 7
    output.append(number)
    return bytes(output)


def integer(field, value):
    return varint(field << 3) + varint(value)


def signed(field, value):
    return integer(field, (value << 1) ^ (value >> 63))


def zigzag(value):
    return varint((value << 1) ^ (value >> 63))


def data(field, value):
    return varint((field << 3) | 2) + varint(len(value)) + value


def block(kind, payload):
    blob = data(1, payload)
    header = data(1, kind.encode()) + integer(3, len(blob))
    return struct.pack(">I", len(header)) + header + blob


def osm_fixture():
    bbox = signed(1, 20990000000) + signed(2, 21020000000)
    bbox += signed(3, 52240000000) + signed(4, 52220000000)
    header = data(1, bbox) + data(4, b"OsmSchema-V0.6") + data(4, b"DenseNodes")
    strings = b"".join(data(1, item) for item in (
        b"", b"highway", b"residential", b"place", b"city", b"name", "Łąki".encode(),
                b"bus_stop", b"amenity", b"school", b"Przystanek Testowy", "Szkoła Testowa".encode(),
    ))
    nodes = data(1, b"".join(zigzag(value) for value in (1, 1, 1, 1, 1)))
    nodes += data(8, b"".join(zigzag(value) for value in (522300000, 0, 0, 1000, 0)))
    nodes += data(9, b"".join(zigzag(value) for value in (210000000, 50000, 50000, 20000, 20000)))
    nodes += data(10, b"".join(varint(value) for value in (3, 4, 5, 6, 0, 0, 0, 1, 7, 5, 10, 0, 8, 9, 5, 11, 0)))
    way = integer(1, 10) + data(2, varint(1)) + data(3, varint(2))
    way += data(8, b"".join(varint(2) for _ in range(3)))
    primitive = data(1, strings) + data(2, data(2, nodes)) + data(2, data(3, way))
    return block("OSMHeader", header) + block("OSMData", primitive)


def gtfs_fixture(path, name, route_type, departure, arrival):
    files = {
        "agency.txt": [["agency_id", "agency_name", "agency_url", "agency_timezone"],
                       ["test", name, "https://example.test", "Europe/Warsaw"]],
        "stops.txt": [["stop_id", "stop_name", "stop_lat", "stop_lon"],
                      ["a", "Start", "52.23", "21.0"], ["b", "End", "52.23", "21.01"]],
        "routes.txt": [["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"],
                       ["r", "test", name, "Fixture route", str(route_type)]],
        "trips.txt": [["route_id", "service_id", "trip_id"], ["r", "daily", "trip"]],
        "stop_times.txt": [["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
                           ["trip", departure, departure, "a", "1"],
                           ["trip", arrival, arrival, "b", "2"]],
        "calendar.txt": [["service_id", "monday", "tuesday", "wednesday", "thursday",
                          "friday", "saturday", "sunday", "start_date", "end_date"],
                         ["daily", "1", "1", "1", "1", "1", "1", "1", "20200101", "20351231"]],
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, rows in files.items():
            contents = io.StringIO(newline="")
            csv.writer(contents).writerows(rows)
            archive.writestr(name, contents.getvalue())


def main():
    root = Path("/data/transport")
    snapshot = root / "snapshots" / ("f" * 32)
    snapshot.mkdir(parents=True)
    osm = snapshot / "mazowieckie.osm.pbf"
    osm.write_bytes(osm_fixture())
    wkd = snapshot / "fixture-wkd.gtfs.zip"
    city = snapshot / "fixture-city.gtfs.zip"
    gtfs_fixture(wkd, "RAIL", 2, "08:00:00", "08:02:00")
    gtfs_fixture(city, "BUS", 3, "09:00:00", "09:02:00")
    sources = []
    for path, kind, identifier in ((osm, "osm", "fixture-osm"), (wkd, "static-gtfs", "fixture-wkd"),
                                   (city, "static-gtfs", "fixture-city")):
        entry = {"kind": kind, "id": identifier,
                 "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                 "source_url": "https://example.test/fixture",
                 "retrieved_at": "2026-01-01T00:00:00Z"}
        if kind == "static-gtfs":
            entry["service_valid_to"] = "2035-12-31"
        if identifier == "fixture-city":
            entry["feed_attributions"] = "Fixture Transit\nFixture Author\n"
        sources.append(entry)
    (snapshot / "manifest.json").write_text(json.dumps({
        "schema_version": 1, "snapshot_id": "f" * 32, "sources": sources,
    }))
    (root / "current").symlink_to(snapshot.relative_to(root))


if __name__ == "__main__":
    main()
