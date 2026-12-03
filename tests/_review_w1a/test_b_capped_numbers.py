"""Review 1 (second half) of W1a: signal_admission.load fed the largest and most hostile numbers a 1 MiB file can hold.

Every load here runs in a CHILD process that first puts itself under a hard memory cap (a Windows job object with a
512 MB per-process commit limit; RLIMIT_AS elsewhere) and a 40-second self-destruct timer, and does nothing if the cap
cannot be set. The parent kills the child after 90 seconds. So a load that grew without bound would fail this test,
not the machine. All of it passes on 580695eb: load is bounded.

(Why the cap: an exploratory script of mine asked core/binomial.upper_bound, which is not part of this change and is
not called by it, for (450359962737049, 9007199254740991); that function builds one list entry per count up to
min(k, n - k) and took 38 GB before the lead stopped it. Nothing in the three new modules does that.)"""
import json
import subprocess
import sys
from pathlib import Path

CHILD = r'''
import ctypes, json, math, os, sys, threading, time

LIMIT = 512 * 1024 * 1024


def cap():
    if os.name != "nt":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (LIMIT * 4, LIMIT * 4))
        return
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_longlong), ("b", ctypes.c_longlong), ("LimitFlags", wintypes.DWORD),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD), ("f", ctypes.c_size_t),
                    ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", ctypes.c_ulonglong * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("i", ctypes.c_size_t), ("j", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    job = kernel.CreateJobObjectW(None, None)
    info = Extended()
    info.Basic.LimitFlags = 0x100                       # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    info.ProcessMemoryLimit = LIMIT
    if (not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        os._exit(98)


def peak_commit():
    if os.name != "nt":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak_pagefile")]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return counters.peak_pagefile


try:
    cap()
except BaseException:
    os._exit(98)
watchdog = threading.Timer(40, os._exit, [97])
watchdog.daemon = True
watchdog.start()
try:                                                    # the cap is in force: a refused 700 MB proves it
    bytearray(700 * 1024 * 1024)
    os._exit(96)
except MemoryError:
    pass

sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
folder = sys.argv[2]
from g6.harness import signal_admission as sa

A, B, C, D = "a" * 64, "b" * 64, "c" * 64, "d" * 64
Z = 1.959963984540054
MIB = 1024 * 1024
TOP = 2 ** 53 - 1


def wilson(k, n):
    p = k / n
    return min(1.0, (p + Z * Z / (2 * n) + Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))) / (1 + Z * Z / n))


def row(**replace):
    members = dict(signal='"variant"', class_id=f'"{A}"', candidate_sha256=f'"{B}"', family='"codex"',
                   policy_sha256=f'"{C}"', dataset_sha256=f'"{D}"', n_correct="100", false_declines="0",
                   observed_rate="0.0", wilson_upper=repr(wilson(0, 100)))
    members.update(replace)
    return "{" + ",".join(f'"{key}":{value}' for key, value in members.items()) + "}"


def envelope(*rows, version="1"):
    return ('{"version":' + version + ',"classes":[' + ",".join(rows) + "]}").encode()


def counts(n, k):
    return row(n_correct=str(n), false_declines=str(k), observed_rate=repr(k / n), wilson_upper=repr(wilson(k, n)))


room = MIB - len(envelope(row())) - 64
cases = {
    "control": envelope(row()),
    "largest count, no errors": envelope(counts(TOP, 0)),
    "largest count, one error": envelope(counts(TOP, 1)),
    "largest count, a twentieth errors": envelope(counts(TOP, TOP // 20)),
    "largest count, half errors": envelope(counts(TOP, 2 ** 52)),
    "largest count, all errors": envelope(counts(TOP, TOP)),
    "one past the largest count": envelope(row(n_correct=str(TOP + 1))),
    "errors one past the largest count": envelope(row(n_correct=str(TOP), false_declines=str(TOP + 1))),
    "a 4000-digit count": envelope(row(n_correct="9" * 4000)),
    "a 5000-digit count": envelope(row(n_correct="9" * 5000)),
    "a megabyte of digits as the count": envelope(row(n_correct="9" * room)),
    "a megabyte of digits as the errors": envelope(row(false_declines="9" * room)),
    "a megabyte of digits as the version": envelope(row(), version="1" * room),
    "a 4000-digit version": envelope(row(), version="1" + "0" * 3999),
    "a negative megabyte of digits": envelope(row(n_correct="-" + "9" * room)),
    "count 1e999999999": envelope(row(n_correct="1e999999999")),
    "count 1e308": envelope(row(n_correct="1e308")),
    "rate 1e999999999": envelope(row(observed_rate="1e999999999")),
    "rate 1e-999999999 (reads as 0.0)": envelope(row(observed_rate="1e-999999999")),
    "rate with a megabyte of zeros (reads as 0.0)": envelope(row(observed_rate="0." + "0" * room)),
    "upper with a megabyte of nines": envelope(row(wilson_upper="0." + "9" * room)),
    "half a million nested lists": b"[" * 500000,
    "a megabyte of nested lists, closed": b"[" * (MIB // 2) + b"]" * (MIB // 2),
    "nested objects": b'{"a":' * 200000,
    "deep nesting in a member nobody reads": envelope(row(note="[" * 200000 + "]" * 200000)),
    "300,000 empty classes": b'{"version":1,"classes":[' + b"{}," * 300000 + b"{}]}",
    "12,000 classes that match": envelope(*['{"class_id":"' + A + '"}'] * 12000),
    "a megabyte string in a member nobody reads": envelope(row(note='"' + "x" * room + '"')),
    "60,000 members in the class": envelope(row(**{f"m{i}": "0" for i in range(60000)})),
    "60,000 copies of one member": envelope(row()[:-1] + ',"n_correct":100' * 60000 + "}"),
    "fifty classes of 20 KB each": envelope(row(), *[row(class_id=f'"{i:064x}"', note='"' + "y" * 20000 + '"')
                                                    for i in range(1, 50)]),
}
expected = sa.Expected("variant", A, B, "codex", C, D)
out = {}
path = os.path.join(folder, "calibration.json")
for name, body in cases.items():
    assert len(body) <= MIB, (name, len(body))
    with open(path, "wb") as stream:
        stream.write(body)
    started = time.perf_counter()
    try:
        result = sa.load(path, expected=expected)
        out[name] = [result.admitted, result.reason, result.n_correct, result.false_declines,
                     round(time.perf_counter() - started, 3)]
    except BaseException as exc:
        out[name] = ["RAISED", type(exc).__name__, 0, 0, round(time.perf_counter() - started, 3)]
watchdog.cancel()
print(json.dumps(dict(results=out, peak_mb=round(peak_commit() / MIB))))
'''

TOP = 2 ** 53 - 1
WANT = {
    "control": (True, "pass", 100, 0),
    "largest count, no errors": (True, "pass", TOP, 0),
    "largest count, one error": (True, "pass", TOP, 1),
    "largest count, a twentieth errors": (True, "pass", TOP, TOP // 20),
    "largest count, half errors": (False, "bound", TOP, 2 ** 52),
    "largest count, all errors": (False, "bound", TOP, TOP),
    "one past the largest count": (False, "provenance", 0, 0),
    "errors one past the largest count": (False, "provenance", 0, 0),
    "a 4000-digit count": (False, "provenance", 0, 0),
    "a 5000-digit count": (False, "provenance", 0, 0),
    "a megabyte of digits as the count": (False, "provenance", 0, 0),
    "a megabyte of digits as the errors": (False, "provenance", 0, 0),
    "a megabyte of digits as the version": (False, "provenance", 0, 0),      # the decoder refuses before any version
    "a 4000-digit version": (False, "version", 0, 0),
    "a negative megabyte of digits": (False, "provenance", 0, 0),
    "count 1e999999999": (False, "provenance", 0, 0),
    "count 1e308": (False, "provenance", 0, 0),
    "rate 1e999999999": (False, "provenance", 100, 0),
    "rate 1e-999999999 (reads as 0.0)": (True, "pass", 100, 0),
    "rate with a megabyte of zeros (reads as 0.0)": (True, "pass", 100, 0),
    "upper with a megabyte of nines": (False, "provenance", 100, 0),
    "half a million nested lists": (False, "provenance", 0, 0),
    "a megabyte of nested lists, closed": (False, "provenance", 0, 0),
    "nested objects": (False, "provenance", 0, 0),
    "deep nesting in a member nobody reads": (False, "provenance", 0, 0),
    "300,000 empty classes": (False, "provenance", 0, 0),
    "12,000 classes that match": (False, "provenance", 0, 0),
    "a megabyte string in a member nobody reads": (True, "pass", 100, 0),
    "60,000 members in the class": (True, "pass", 100, 0),
    "60,000 copies of one member": (False, "provenance", 0, 0),
    "fifty classes of 20 KB each": (True, "pass", 100, 0),
}


def test_hostile_numbers_and_shapes_get_a_closed_result_inside_a_memory_cap(tmp_path):
    import g6
    source = str(Path(g6.__file__).resolve().parent.parent)
    script = tmp_path / "capped_child.py"
    script.write_text(CHILD, encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    child = subprocess.Popen([sys.executable, "-I", str(script), source, str(work)], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
    try:
        out, err = child.communicate(timeout=90)
    except subprocess.TimeoutExpired:
        child.kill()
        out, err = child.communicate()
        raise AssertionError("the capped child did not finish in 90 seconds; it was killed") from None
    assert child.returncode == 0, (child.returncode, err[-2000:])      # 96-98: the cap was not in force, or time ran out
    report = json.loads(out.strip().splitlines()[-1])
    got = {name: tuple(values[:4]) for name, values in report["results"].items()}
    assert set(got) == set(WANT)
    wrong = {name: (got[name], WANT[name]) for name in WANT if got[name] != WANT[name]}
    assert wrong == {}
    slowest = max(values[4] for values in report["results"].values())
    assert slowest < 10 and report["peak_mb"] < 400, (slowest, report["peak_mb"])
