#!/usr/bin/env python3
"""Collect kernel AVC denials (audit type=1400) from dmesg/logcat captures into unique (source, target, class)
tuples with merged permissions, so a boot's denials can be classified and turned into CIL rules.

The same record reaches dmesg and logcat (logd.klogd), so records are deduplicated by their audit id
(timestamp:serial). `suppressed` sums kauditd's "callbacks suppressed" counts per file (captures overlap, so a
total across files would double-count): any non-zero value means the set is incomplete.
Usage: avc_collect.py OUT.json LOG [LOG...]"""
import json
import re
import sys

AVC = re.compile(r"audit\((?P<id>[\d.]+:\d+)\): avc:\s+denied\s+\{ (?P<perms>[^}]+) \} for .*?"
                 r"scontext=\w+:\w+:(?P<source>\w+):\S+ tcontext=\w+:\w+:(?P<target>\w+):\S+ "
                 r"tclass=(?P<cls>\w+)(?: permissive=(?P<permissive>\d))?")
COMM = re.compile(r' comm="([^"]*)"')
SUPPRESSED = re.compile(r"kauditd_printk_skb: (\d+) callbacks suppressed")


def collect(paths):
    seen, tuples, unparsed, suppressed = set(), {}, [], {}
    for path in paths:
        with open(path, errors="replace") as f:
            for n, line in enumerate(f, 1):
                if m := SUPPRESSED.search(line):
                    suppressed[path] = suppressed.get(path, 0) + int(m.group(1))
                    continue
                if "avc:" not in line or "denied" not in line:
                    continue
                m = AVC.search(line)
                if not m:
                    unparsed.append(f"{path}:{n}")
                    continue
                if m["id"] in seen:
                    continue
                seen.add(m["id"])
                t = tuples.setdefault((m["source"], m["target"], m["cls"]), {
                    "source": m["source"], "target": m["target"], "class": m["cls"], "perms": set(), "count": 0,
                    "comms": set(), "permissive": set(), "evidence": f"{path}:{n}", "sample": line.strip()})
                t["perms"].update(m["perms"].split())
                t["count"] += 1
                if c := COMM.search(line):
                    t["comms"].add(c.group(1))
                if m["permissive"]:
                    t["permissive"].add(int(m["permissive"]))
    out = [{**t, **{k: sorted(t[k]) for k in ("perms", "comms", "permissive")}}
           for _, t in sorted(tuples.items())]
    return {"records": len(seen), "suppressed": suppressed, "unparsed": unparsed, "tuples": out,
            "inputs": list(paths)}


def main(argv=None):
    out, *logs = argv if argv is not None else sys.argv[1:]
    r = collect(logs)
    with open(out, "w") as f:
        json.dump(r, f, indent=1)
    print(json.dumps({"records": r["records"], "tuples": len(r["tuples"]), "suppressed": r["suppressed"],
                      "unparsed": len(r["unparsed"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
