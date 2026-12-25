"""Local roster & content update manifest helper for MLB 15 (PS3).

When --roster-source <dir> is provided, files inside that directory are served
at http://127.0.0.1:<port>/content/<name> with real MD5 checksums. Otherwise,
content_update.latest returns an empty <files/> list so the game keeps using
its disc rosters cleanly.
"""

import hashlib
from pathlib import Path

from xml_proto import elem


class RosterStore:
    def __init__(self, source_dir=None):
        self.source_dir = Path(source_dir).resolve() if source_dir else None
        self.files = {}
        if self.source_dir and self.source_dir.is_dir():
            self.scan()

    def scan(self):
        self.files.clear()
        if not self.source_dir or not self.source_dir.is_dir():
            return
        for entry in sorted(self.source_dir.iterdir()):
            if not entry.is_file():
                continue
            digest = hashlib.md5(entry.read_bytes()).hexdigest()
            self.files[entry.name] = {
                "path": entry,
                "name": entry.name,
                "size": entry.stat().st_size,
                "md5": digest,
            }

    def get_file(self, name):
        safe_name = Path(name).name
        if safe_name != name:
            return None
        return self.files.get(safe_name)

    def manifest_xml(self, base_url, kind="latest"):
        if not self.files:
            return elem("files", {"count": 0, "kind": kind})
        rows = []
        for name, info in self.files.items():
            rows.append(elem("file", {
                "name": name,
                "md5": info["md5"],
                "size": info["size"],
                "url": f"{base_url.rstrip('/')}/content/{name}",
            }))
        return elem("files", {"count": len(rows), "kind": kind}, "".join(rows))
