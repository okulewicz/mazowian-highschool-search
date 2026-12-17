// Turns `git describe --tags --long [--dirty]` output into a footer label; commits after the tag mark a local pre-release.
export function formatVersion(describe: string | undefined): string {
  const match = /^v?(\d+\.\d+\.\d+[^\s]*?)-(\d+)-g([0-9a-f]{4,40})(-dirty)?$/.exec(describe?.trim() ?? "");
  if (!match) return describe?.trim() || "dev";
  const [, tag, ahead, sha, dirty] = match;
  return ahead === "0" && !dirty ? tag : `${tag}+${ahead} (${sha}${dirty ? ", zmiany lokalne" : ""})`;
}
