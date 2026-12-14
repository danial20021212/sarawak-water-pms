"""Build demo-files/cleopatra v3 DEMO-modified.xer from p6-extract's sample 'cleopatra v2.xer'.

INVENTED TEST DATA: a hand-edited copy used as "version 3" to exercise the review checks. It is not a
programme anyone submitted. The sample file is only read. Run from ai-gateway/:

    ./.venv/Scripts/python.exe scripts/make_demo_v3.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT.parent / "p6-extract" / "sample-files" / "cleopatra v2.xer"
TARGET = ROOT / "demo-files" / "cleopatra v3 DEMO-modified.xer"


class Xer:
    """Minimal XER reader/writer: keeps the file's format (tab-separated, CRLF, cp1252)."""

    def __init__(self, path: Path):
        self.header, self.tables, table = [], {}, None
        for line in path.read_text(encoding="cp1252").splitlines():
            parts = line.split("\t")
            if parts[0] == "ERMHDR":
                self.header = parts
            elif parts[0] == "%T":
                table = parts[1]
                self.tables[table] = ([], [])
            elif parts[0] == "%F":
                self.tables[table][0].extend(parts[1:])
            elif parts[0] == "%R":
                fields = self.tables[table][0]
                self.tables[table][1].append(dict(zip(fields, parts[1:] + [""] * (len(fields) - len(parts) + 1))))

    def rows(self, table):
        return self.tables[table][1]

    def task(self, code):
        return next(r for r in self.rows("TASK") if r["task_code"] == code)

    def pred(self, pred_code, succ_code):
        p, s = self.task(pred_code)["task_id"], self.task(succ_code)["task_id"]
        return next(r for r in self.rows("TASKPRED") if r["pred_task_id"] == p and r["task_id"] == s)

    def remove_task(self, code):
        tid = self.task(code)["task_id"]
        fields, rows = self.tables["TASK"]
        self.tables["TASK"] = (fields, [r for r in rows if r["task_id"] != tid])
        fields, rows = self.tables["TASKPRED"]
        self.tables["TASKPRED"] = (fields, [r for r in rows if tid not in (r["task_id"], r["pred_task_id"])])

    def write(self, path: Path):
        lines = ["\t".join(self.header)]
        for name, (fields, rows) in self.tables.items():
            lines += [f"%T\t{name}", "\t".join(["%F", *fields])]
            lines += ["\t".join(["%R", *(r.get(f, "") for f in fields)]) for r in rows]
        lines.append("%E")
        path.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))


def set_field(row: dict, field: str, expected: str, value: str) -> None:
    assert float(row[field]) == float(expected), f"{field} is {row[field]}, expected {expected}"
    row[field] = value


def main():
    x = Xer(SOURCE)
    # 1. Shorten a critical activity: A1080 "Form work for retaining walls", 56 h -> 40 h.
    a1080 = x.task("A1080")
    set_field(a1080, "target_drtn_hr_cnt", "56", "40")
    set_field(a1080, "remain_drtn_hr_cnt", "56", "40")
    # 2. Remove an activity: A1129 "E&M works for slab" (its 2 links go with it).
    x.remove_task("A1129")
    # 3. Changed actual date: NOT POSSIBLE - every activity in v2 is not started and has no actual dates,
    #    so there is no recorded date to change. (See demo-files/README.md.)
    # 4. Negative float: A1060 "Rebar for columns", total float 104 h -> -24 h (P6 stores float in the XER).
    set_field(x.task("A1060"), "total_float_hr_cnt", "104", "-24")
    # 5. Changed link type and lag: A1330 -> A1340, SS 24 h -> FS 8 h.
    link = x.pred("A1330", "A1340")
    assert link["pred_type"] == "PR_SS"
    link["pred_type"] = "PR_FS"
    set_field(link, "lag_hr_cnt", "24", "8")
    TARGET.parent.mkdir(exist_ok=True)
    x.write(TARGET)
    print(f"wrote {TARGET}")


if __name__ == "__main__":
    main()
