import { validPoint } from "./route.ts";
import type { SchoolType } from "./school-classes.ts";

export type MapSchool = {
  id: string; name: string; detail: string; schoolType: SchoolType | null;
  latitude: number | null; longitude: number | null; locationKey: string | null; precision: string | null;
};
export type MapSchoolType = SchoolType | "unknown";
export const MAP_SCHOOL_TYPES: readonly MapSchoolType[] = ["liceum", "technikum", "branzowa", "unknown"];

export function groupMapSchools(schools: MapSchool[]) {
  const groups = new Map<string, MapSchool[]>();
  for (const school of schools) {
    const key = school.locationKey ? `address:${school.locationKey}` : `school:${school.id}`;
    const group = groups.get(key) ?? [];
    group.push(school);
    groups.set(key, group);
  }
  return [...groups.values()].flatMap((items) => {
    const located = items.filter((item) => item.latitude !== null && item.longitude !== null &&
      validPoint({ latitude: item.latitude, longitude: item.longitude }))
      .sort((a, b) => Number(!["poi", "source"].includes(a.precision ?? "")) -
        Number(!["poi", "source"].includes(b.precision ?? "")) || a.id.localeCompare(b.id));
    if (!located.length) return [];
    const types = MAP_SCHOOL_TYPES.filter((type) => items.some((item) => (item.schoolType ?? "unknown") === type));
    return [{ items, types, latitude: located[0].latitude!, longitude: located[0].longitude! }];
  });
}
