"""Save a Jooble Egypt key for the radar without echoing it."""
import getpass
import re
from pathlib import Path

target = Path(__file__).resolve().parent / "data" / "jooble-key.local"
if not target.exists() or input("Replace saved Jooble key? Type YES: ") == "YES":
    key = getpass.getpass("Paste the Jooble Egypt API key, then press Enter: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{12,180}", key):
        print("Key not saved: unexpected format. Paste the key only.")
    else:
        target.parent.mkdir(exist_ok=True)
        with target.open("w", encoding="utf-8") as handle:
            handle.write(key + "\n")
        print("Key saved locally. The radar will try Jooble on the next scan.")
else:
    print("Saved key was not changed.")
