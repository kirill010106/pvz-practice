"""Run both consoles with the same input. Requires Python 3.10+ and JDK 17+ on PATH."""
import csv
import io
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "Python"))
from pvz import main

def compare():
    javac = shutil.which("javac")
    if javac is None:
        raise SystemExit("JDK 17+ required: javac was not found on PATH.")
    java = Path(javac).resolve().with_name("java.exe" if sys.platform == "win32" else "java")
    if not java.is_file():
        raise SystemExit(f"Java runtime was not found at {java}.")

    answers, times = [], []
    with (HERE / "console-scenario.tsv").open(encoding="utf-8", newline="") as src:
        rows = list(csv.reader((line for line in src if not line.startswith("#")), delimiter="\t"))
    for readings, *inputs in rows:
        answers.extend("" if value == "<Enter>" else value for value in inputs)
        if readings != "-":
            times.extend("2026-11-24T" + t for t in readings.split(","))
    stdin = "\n".join(answers) + "\n"
    timer = iter(map(datetime.fromisoformat, times))
    python_output = io.StringIO()
    with patch("sys.stdin", io.StringIO(stdin)), redirect_stdout(python_output):
        main(lambda: next(timer))
    assert next(timer, None) is None
    with tempfile.TemporaryDirectory() as folder:
        clock_file = Path(folder) / "time.txt"
        clock_file.write_text("\n".join(times), encoding="utf-8")
        subprocess.run([javac, "--release", "17", "-encoding", "UTF-8", "-d", folder,
                        *map(str, (ROOT / "Java").glob("*.java")), str(HERE / "ScenarioClock.java")], check=True)
        result = subprocess.run([java, "-cp", folder, "ScenarioClock", str(clock_file)],
                                input=stdin, capture_output=True, text=True, encoding="utf-8", check=True)
    out = python_output.getvalue()
    assert out == result.stdout, "Console output differs"
    journal = re.findall(r"(\d+)\. 24\.11\.2026 .*? \| (PVZ-\d+) \| ([^|]+) \| ([^\n|]+)", out)
    assert [entry[2].strip() for entry in journal] == [
        "Приёмка", "Приёмка", "Приёмка", "Размещение", "Размещение", "Выдача", "Подготовка к возврату", "Возврат"]
    assert out.count("Передайте посылку покупателю.") == 1
    assert "Подтвердить выдачу в системе до передачи посылки? (д/н): Срок хранения истёк." in out
    assert "PVZ-1002, ячейка A-01, срок 24.11.2026 12:00." in out
    assert len(rows) == 27
    print(f"{len(rows)} commands, {len(journal)} log entries. Both consoles match.")

if __name__ == "__main__":
    compare()
