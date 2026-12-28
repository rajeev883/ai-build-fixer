"""Temporary: runs the live check with a real console as stderr."""
import os, runpy, sys, traceback
out = open("probe.txt", "w", encoding="utf-8")
print("stderr isatty", sys.stderr.isatty(), file=out, flush=True)
sys.stdout = out
try:
    runpy.run_path("scripts/live_check.py", run_name="__main__")
except BaseException:
    traceback.print_exc(file=out)
out.close()
