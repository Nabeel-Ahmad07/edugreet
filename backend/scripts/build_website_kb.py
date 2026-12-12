"""Convert IQSF_CA_Existing_Website_Data.docx into data/website_kb.json.

Usage: python scripts/build_website_kb.py "D:/EduGreet/Data/IQSF_CA_Existing_Website_Data.docx"
Each table row becomes one knowledge item that keeps its source page and verification status.
"""
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
OUT = Path(__file__).resolve().parent.parent / "data" / "website_kb.json"


def cell_text(tc) -> str:
    paras = []
    for p in tc.iter(W + "p"):
        parts = []
        for node in p.iter():
            if node.tag == W + "t":
                parts.append(node.text or "")
            elif node.tag in (W + "br", W + "tab"):
                parts.append("\n")
        paras.append("".join(parts))
    return "\n".join(x for x in paras if x.strip()).strip()


def main(path: str):
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    body = root.find(W + "body")
    items, conflicts, not_located = [], [], []
    section = None
    for el in body:
        if el.tag == W + "p":
            t = "".join(x.text or "" for x in el.iter(W + "t")).strip()
            if re.match(r"^\d+\. ", t) or t.startswith("Appendix"):
                section = t
            elif section and section.startswith("12.") and t and not t.startswith("The following"):
                not_located.append(t)
        elif el.tag == W + "tbl":
            for tr in el.iter(W + "tr"):
                cells = [cell_text(tc) for tc in tr.findall(W + "tc")]
                if len(cells) == 8 and re.match(r"^\d+[A-Z]?\.\d+$", cells[0]):
                    items.append({
                        "id": cells[0], "information": cells[1], "category": cells[2],
                        "source": cells[3].split(" ; ")[0].split(" (")[0].strip(),
                        "source_type": cells[4], "last_updated": cells[5], "status": cells[6],
                    })
                elif len(cells) == 4 and cells[0].isdigit():
                    conflicts.append({"n": int(cells[0]), "issue": cells[1], "website_says": cells[2],
                                      "question": cells[3]})
    OUT.write_text(json.dumps({"items": items, "conflicts": conflicts, "not_located": not_located},
                              indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(items)} items, {len(conflicts)} conflicts, {len(not_located)} not-located -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
