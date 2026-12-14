"""Minimal XER table reader used only by the tests, so API values can be checked
against the raw file independently of MPXJ."""
from datetime import datetime


def read_tables(path: str) -> dict[str, list[dict[str, str]]]:
    tables: dict[str, list[dict[str, str]]] = {}
    table, fields = None, []
    with open(path, encoding="cp1252", errors="replace") as f:
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if parts[0] == "%T":
                table = parts[1]
                tables[table] = []
            elif parts[0] == "%F":
                fields = parts[1:]
            elif parts[0] == "%R" and table:
                values = parts[1:] + [""] * (len(fields) - len(parts) + 1)
                tables[table].append(dict(zip(fields, values)))
    return tables


def xer_date(value: str) -> datetime | None:
    return datetime.strptime(value, "%Y-%m-%d %H:%M") if value else None


def xer_float(value: str) -> float | None:
    return float(value) if value else None


TASK_TYPES = {
    "TT_Task": "TASK_DEPENDENT",
    "TT_Rsrc": "RESOURCE_DEPENDENT",
    "TT_LOE": "LEVEL_OF_EFFORT",
    "TT_Mile": "START_MILESTONE",
    "TT_FinMile": "FINISH_MILESTONE",
    "TT_WBS": "WBS_SUMMARY",
}

STATUSES = {"TK_NotStart": "NOT_STARTED", "TK_Active": "IN_PROGRESS", "TK_Complete": "COMPLETED"}

PRED_TYPES = {"PR_FS": "FS", "PR_SS": "SS", "PR_FF": "FF", "PR_SF": "SF"}
