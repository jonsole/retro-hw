"""Reproduce rtl-savings.csv from the two Git snapshots. Write CSV to stdout."""

import argparse
import csv
import io
import re
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = "4a22ec4aac18ee3f0fb9249d0bad08c58d11aa72"
OPTIMISED = "0630a5c23ef3480573221695a451a831e527f833"
DEPENDENCIES = {
    "link_port": ["pi_port", "ft232h_if"],
    "serial_link": ["fifo8", "slip_rx"],
}
METRICS = [
    "LUTs", "Flip-flops", "CARRY4", "MUXF7/8", "Logic cells (est.)",
    "DSP48", "BRAM (18 Kb units)", "RAMB18", "RAMB36", "RAM32M", "SRLs",
]


def extract(work, revision):
    archive = subprocess.check_output(
        ["git", "archive", "--format=zip", revision, "rtl"], cwd=ROOT
    )
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        files.extractall(work / revision)
    return work / revision / "rtl"


def measure(rtl, top):
    files = " ".join(name + ".v" for name in [top] + DEPENDENCIES.get(top, []))
    commands = (
        f"read_verilog {files}; synth_xilinx -flatten -family xc7 -noiopad "
        f"-top {top}; check -assert; stat -tech xilinx"
    )
    print(rtl.parent.name[:7], top, file=sys.stderr)
    log = subprocess.check_output(["yosys", "-p", commands], cwd=rtl, text=True)
    # Only the final stat report describes the mapped top.
    stat = log.rsplit("Number of cells:", 1)[-1]
    cells = {k: int(v) for k, v in re.findall(r"^ +([\w$]+) +(\d+)", stat, re.M)}
    estimate = re.search(r"Estimated number of LCs: +(\d+)", stat)
    if not estimate or sum(cells.values()) != int(stat.split()[0]):
        raise ValueError(f"Unexpected Yosys statistics for {top}. Use Yosys 0.52.")

    def count(prefix):
        return sum(value for name, value in cells.items() if name.startswith(prefix))

    return [
        sum(cells.get(f"LUT{i}", 0) for i in range(1, 7)), count("FD"),
        count("CARRY4"), count(("MUXF7", "MUXF8")), int(estimate[1]), count("DSP48"),
        count("RAMB18") + 2 * count("RAMB36"), count("RAMB18"), count("RAMB36"),
        count("RAM32M"), count("SRL"),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-j", type=int, default=4, help="parallel Yosys processes")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        revisions = [extract(Path(tmp), rev) for rev in (MAIN, OPTIMISED)]
        tops = sorted(f.stem for f in revisions[0].glob("*.v"))
        if tops != sorted(f.stem for f in revisions[1].glob("*.v")):
            raise ValueError("RTL file lists differ")
        with ThreadPoolExecutor(max_workers=args.j) as pool:
            jobs = {t: [pool.submit(measure, rtl, t) for rtl in revisions] for t in tops}
            results = {}
            for top, (old, new) in jobs.items():
                pairs = zip(old.result(), new.result())
                results[top] = [v for a, b in pairs for v in (a, b, a - b)]

    nested = {child for group in DEPENDENCIES.values() for child in group}
    independent = [top for top in tops if top not in nested]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    columns = [f"{m} {s}" for m in METRICS for s in ("main", "optimised", "saved")]
    writer.writerow(["Top", "Included in total", *columns])
    for top in sorted(independent, key=lambda t: -results[t][2]):
        writer.writerow([top, "Yes", *results[top]])
    totals = map(sum, zip(*(results[t] for t in independent)))
    writer.writerow(["Total", "", *totals])
    for top in sorted(nested):
        writer.writerow([top, "No", *results[top]])


if __name__ == "__main__":
    main()
