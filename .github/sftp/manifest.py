import hashlib
from pathlib import Path
import re
import subprocess
import sys

branch, work = sys.argv[1:]
out = Path(work)
assert re.fullmatch(r"[a-z0-9-]+", branch)
rows = subprocess.check_output(["git", "ls-tree", "-r", "-z", "HEAD"]).split(b"\0")
root_fixed = {
    ".htaccess", "BingSiteAuth.xml", "robots.txt", "sitemap.xml", "styles.css",
    "679736c47e4f401aab1415553b4edf90.txt", "oITVsuQ3OIRCTLjjeUu9uwcfHguW5PAY.txt",
    "BingIndexNowKey/679736c47e4f401aab1415553b4edf90.txt",
}
patterns = [
    r"(?:es/)?[A-Za-z0-9][A-Za-z0-9_-]*\.html",
    r"assets/css/[A-Za-z0-9][A-Za-z0-9_-]*\.css",
    r"js/[A-Za-z0-9][A-Za-z0-9_-]*\.js",
    r"images/[A-Za-z0-9][A-Za-z0-9_-]*\.(?:jpe?g|png|webp|gif|ico|svg|mp4)",
]
selected = []
for row in filter(None, rows):
    meta, raw = row.split(b"\t", 1)
    path = raw.decode()
    allowed = path in root_fixed or any(re.fullmatch(p, path, re.I) for p in patterns)
    if not allowed:
        continue
    mode, kind, oid = meta.decode().split()
    if mode not in ("100644", "100755") or kind != "blob":
        raise SystemExit("Refusing a non-regular entry in the public manifest.")
    data = subprocess.check_output(["git", "cat-file", "blob", oid])
    if path.endswith(".html") and re.search(rb"<meta[^>]+\bnoindex\b", data, re.I):
        raise SystemExit("A noindex page made it into the public manifest: " + path)
    selected.append((path, len(data), hashlib.sha256(data).hexdigest()))
assert len({row[0] for row in selected}) == len(selected)
names = {row[0] for row in selected}
expected = {"index.html", "es/index.html", "FedoraLinks.html", "es/FedoraLinks.html", "sitemap.xml"}
assert expected <= names and root_fixed <= names
assert not any(p.startswith(("Test/", "Research/", "sources/", "outputs/", ".github/")) for p in names)
assert not any(p.endswith((".md", ".sh")) for p in names)
assert sum(row[1] for row in selected) < 25_000_000
(out/"manifest").write_text("".join(f"{p}\t{n}\t{h}\n" for p,n,h in sorted(selected)))
print(f"Selected {len(selected)} tracked public files; previews, research, notes, scripts, and workflow files omitted.")
