from pathlib import Path
from tempfile import TemporaryDirectory

from reelbench.demo import span
from reelbench.gauges import api as gauges
from reelbench.gateway.work import Workbench
from reelbench.reels import api as reels


FLOOR = {'edition': 'floor', 'speech': {'positive': 8, 'frames': 8}, 'background': {'positive': 4, 'frames': 8}}
GATE = {'edition': 'gate', 'speech': {'positive': 4, 'frames': 8}, 'background': {'positive': 0, 'frames': 8}}


def desk(test):
    folder = TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    database = Path(folder.name) / 'shop.sqlite3'
    return Workbench(database)


def recorded(name='sample', detector='floor', positive=1):
    return reels.Reel.parse(name, [span(name, detector, positive)])


def measured(reel):
    return gauges.observed_report(reel.readings(), gauges.calibration_inventory([FLOOR, GATE]))
