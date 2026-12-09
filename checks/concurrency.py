"""Run against the prepared practice database. Usage: python concurrency.py pvz_practice"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from getpass import getpass
from uuid import uuid4

PSQL_IO = dict(text=True, encoding="utf-8", errors="replace")


def run_query(args, env, sql):
    return subprocess.run(args + ["-c", sql], capture_output=True, check=True,
                          env=env, timeout=20, **PSQL_IO).stdout.strip()


def verify(args, env, first, second):
    item = "test-" + uuid4().hex

    def query(sql):
        return run_query(args, env, sql)

    issue = f"SELECT pvz.confirm_issue('{item}', '{item}', '2026-11-24 11:59:59+03');"
    prepare = f"SELECT pvz.prepare_return('{item}', '2026-11-24 12:00:00+03');"
    operations = {"issue": issue, "prepare_return": prepare}
    try:
        assert query(f"SELECT pvz.register_receipt('{item}', '', '2026-11-24 10:00+03')") == "t"
        assert query(f"SELECT pvz.place_in_cell('{item}', 'A-01', '{item}', "
                     "'2026-11-24 12:00+03', '2026-11-24 10:15+03')") == "t"
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env, **PSQL_IO) as a:
            try:
                a.stdin.write("BEGIN;\n" + operations[first] + "\n")
                a.stdin.flush()
                assert a.stdout.readline().strip() == "t", "Session A did not perform the transition"
                with subprocess.Popen(args + ["-c", operations[second]], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env=dict(env, PGAPPNAME=item), **PSQL_IO) as b:
                    try:
                        stop = time.monotonic() + 8
                        while query(f"SELECT EXISTS (SELECT FROM pg_stat_activity WHERE application_name = '{item}' "
                                    "AND cardinality(pg_blocking_pids(pid)) > 0)") != "t":
                            if time.monotonic() > stop or b.poll() is not None:
                                raise RuntimeError("Session B did not wait for the row lock")
                            time.sleep(0.05)
                        a.communicate("COMMIT;\n", timeout=10)
                        out, err = b.communicate(timeout=10)
                        assert a.returncode == b.returncode == 0 and out.strip() == "f", err
                    finally:
                        if b.poll() is None: b.kill()
            finally:
                if a.poll() is None: a.kill()
        state = query(f"SELECT status, coalesce(cell_code,'-') FROM pvz.shipment WHERE shipment_number='{item}'")
        history = query(f"SELECT kind FROM pvz.shipment_operation WHERE shipment_number='{item}' ORDER BY operation_id")
        assert state == ("issued|-" if first == "issue" else "return_pending|A-01")
        assert history.splitlines() == ["receipt", "placement", first]
        print(f"{first} / {second}: A=true, B=false; {state}; log={history.splitlines()}")
    finally:
        scenario_failed = sys.exc_info()[0] is not None
        try:
            query(f"BEGIN; DELETE FROM pvz.shipment_operation WHERE shipment_number='{item}'; "
                  f"DELETE FROM pvz.shipment WHERE shipment_number='{item}'; COMMIT;")
        except (subprocess.SubprocessError, OSError):
            if not scenario_failed:
                raise
            print(f"Could not clean up test shipment {item}.", file=sys.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check concurrent operations in the prepared PostgreSQL database.")
    parser.add_argument("database", help="Database name, for example pvz_practice.")
    options = parser.parse_args()
    psql = shutil.which("psql")
    if psql is None:
        parser.error("psql was not found on PATH. Add the PostgreSQL bin directory to PATH.")

    args = [psql, "-X", "-w", "-qAt", "-v", "ON_ERROR_STOP=1", "-d", options.database]
    env = dict(os.environ, PGCLIENTENCODING="UTF8", PGOPTIONS="-c statement_timeout=15000", LC_ALL="C")
    try:
        try:
            run_query(args, env, "SELECT 1")
        except subprocess.CalledProcessError as error:
            if "no password supplied" not in error.stderr or not sys.stdin.isatty():
                raise
            env["PGPASSWORD"] = getpass("Password for PostgreSQL: ")
            run_query(args, env, "SELECT 1")

        for pair in [("issue", "issue"), ("issue", "prepare_return"), ("prepare_return", "issue")]:
            verify(args, env, *pair)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.stderr.strip() or f"psql exited with status {error.returncode}.")
    except subprocess.TimeoutExpired:
        raise SystemExit("A PostgreSQL command timed out.")
