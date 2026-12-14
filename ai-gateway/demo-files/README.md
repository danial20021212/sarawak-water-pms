# Demo files: INVENTED TEST DATA

`cleopatra v3 DEMO-modified.xer` is **not a real programme**. It is a hand-edited copy of p6-extract's
sample `cleopatra v2.xer`, made to act as "version 3" so the schedule review checks have something to
find. It was built by `scripts/make_demo_v3.py` (run it again to rebuild the file). Dates were not
rescheduled after the edits: no scheduling engine ran, so dates and float are not consistent with the
changed durations and links.

Changes against `cleopatra v2.xer`:

| Check | Edit |
|---|---|
| Duration cut on the critical path | A1080 "Form work for retaining walls" (critical): original and remaining duration 56 h → 40 h |
| Activity removed | A1129 "E&M works for slab" removed; its 2 links (A1120 → A1129 SS 16 h, A1129 → A1130 FS) go with it |
| Negative float | A1060 "Rebar for columns": total float 104 h → -24 h (it becomes critical as a result) |
| Link type and lag changed | A1330 → A1340: SS 24 h → FS 8 h |
| Actual date changed | **Not possible with this file.** Every activity in v2 is not started and has no actual dates, so there is no recorded actual date to change. Adding one in v3 would only be a first recording, which the check (rightly) does not count. |

Load order for a demo: `cleopatra elmohandesen.xer` (v1), `cleopatra v2.xer` (v2), then this file (v3).
