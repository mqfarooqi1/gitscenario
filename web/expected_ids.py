"""Print the scenario ids the native scanner finds in each directory, as JSON."""

import json
import sys
from pathlib import Path

from gitscenario.atlas import scan
from gitscenario.ingest import open_local

print(
    json.dumps({d: sorted(s.id for s in scan(open_local(Path(d))).scenarios) for d in sys.argv[1:]})
)
