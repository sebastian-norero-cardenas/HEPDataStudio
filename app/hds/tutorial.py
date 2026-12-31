# SPDX-License-Identifier: GPL-3.0-only
"""Generated teaching inputs for the standalone source distribution.

All constants are illustrative. Regenerate the CSVs with
python3 -IB app/hds/tutorial.py from the repository root.
"""
import math
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parents[1] / "tutorial"
FILES = ("toy-dimuons.csv", "toy-pion.csv", "toy-decays.csv")
MASS = "m_mumu [GeV]"
TIME = "decay_time_us"
OPTIONS = (
    ("Dimuon mass", "Toy resonance", "mass", 3),
    ("Pion energy", "Energy vs momentum", "scan", 0),
    ("Decay times", "Exponential decay", "decay", 3),
)


def generate():
    rng = random.Random(1001)
    # Truncate both components to the fit interval. No detector simulation.
    values = []
    while len(values) < 2400:
        x = 91.2 + 1.25 * math.tan(math.pi * (rng.random() - 0.5))
        if 60 <= x < 120:
            values.append(x)
    while len(values) < 3000:
        x = 60 + rng.expovariate(0.03)
        if x < 120:
            values.append(x)
    rng.shuffle(values)
    yield "event_id," + MASS + "\n" + "".join(
        f"{i},{m:.7f}\n" for i, m in enumerate(values, 1)
    )
    yield "p [MeV/c],E [MeV]\n" + "".join(
        f"{p},{math.hypot(p, 139.57):.7f}\n" for p in range(0, 601, 5)
    )
    yield "event_id," + TIME + "\n" + "".join(
        f"{i},{rng.expovariate(1 / 2.2):.7f}\n" for i in range(1, 1001)
    )


def study(index, page=None):
    from .data import Study
    from .ingest import load_table
    from .spectrum import Spec, uniform
    from .statistics import BW_E, POISSON, FitSpec, LEVELS

    s = Study(load_table(ROOT / FILES[index]))
    if index == 0:
        edges = uniform(60, 120, 40)
        s.hist = Spec(MASS, edges)
        s.fit = FitSpec(MASS, edges, model=BW_E, objective=POISSON, confidence=LEVELS[0])
    elif index == 2:
        s.hist = Spec(TIME, uniform(0, 24, 48))
    s.page = OPTIONS[index][3] if page is None else page
    return s


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True)
    for name, data in zip(FILES, generate(), strict=True):
        (ROOT / name).write_bytes(data.encode("ascii"))
