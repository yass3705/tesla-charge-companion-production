"""Replay only the archived branch fixture. Never import from production code."""
import datetime
import os
from pathlib import Path
import runpy
import sys

if (os.environ.get('MODE'), os.environ.get('GITHUB_REF')) != ('simulation','refs/heads/draft/electroverse-scope-guard'):
    raise SystemExit('branch fixture only')
target=Path(sys.argv.pop(1)).resolve()
sys.path.insert(0,str(target.parent))
class Fixture(datetime.datetime):
    @classmethod
    def now(cls,tz=None):
        return cls.fromisoformat('2026-12-20T11:55:00+00:00').astimezone(tz)
datetime.datetime=Fixture
runpy.run_path(str(target),run_name='__main__')
