"""Make small hand-edited XER files from a real one, for tests: keeps the file's own format
(tab-separated, CRLF, cp1252) and changes only the rows the test asks for."""
from pathlib import Path


class XerFile:
    def __init__(self, path: Path):
        self.header: list[str] = []
        self.tables: dict[str, tuple[list[str], list[dict[str, str]]]] = {}
        table = None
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
                values = parts[1:] + [""] * (len(fields) - len(parts) + 1)
                self.tables[table][1].append(dict(zip(fields, values)))

    def rows(self, table: str) -> list[dict[str, str]]:
        return self.tables[table][1]

    def task(self, code: str) -> dict[str, str]:
        return next(r for r in self.rows("TASK") if r["task_code"] == code)

    def pred(self, pred_code: str, succ_code: str) -> dict[str, str]:
        p, s = self.task(pred_code)["task_id"], self.task(succ_code)["task_id"]
        return next(r for r in self.rows("TASKPRED") if r["pred_task_id"] == p and r["task_id"] == s)

    def remove_task(self, code: str) -> None:
        task_id = self.task(code)["task_id"]
        self.tables["TASK"] = (self.tables["TASK"][0], [r for r in self.rows("TASK") if r["task_id"] != task_id])
        fields, rows = self.tables["TASKPRED"]
        self.tables["TASKPRED"] = (fields, [r for r in rows if task_id not in (r["task_id"], r["pred_task_id"])])

    def add_task(self, copy_of: str, **values: str) -> dict[str, str]:
        row = dict(self.task(copy_of), guid="", **values)
        self.rows("TASK").append(row)
        return row

    def add_pred(self, pred_code: str, succ_code: str, pred_type: str, lag_hours: float, task_pred_id: str):
        template = self.rows("TASKPRED")[0]
        self.rows("TASKPRED").append(dict(
            template, task_pred_id=task_pred_id, pred_task_id=self.task(pred_code)["task_id"],
            task_id=self.task(succ_code)["task_id"], pred_type=pred_type, lag_hr_cnt=f"{lag_hours:g}"))

    def write(self, path: Path) -> Path:
        lines = ["\t".join(self.header)]
        for name, (fields, rows) in self.tables.items():
            lines.append(f"%T\t{name}")
            lines.append("\t".join(["%F", *fields]))
            lines.extend("\t".join(["%R", *(r.get(f, "") for f in fields)]) for r in rows)
        lines.append("%E")
        path.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))
        return path
