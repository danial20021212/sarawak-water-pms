"""Step 2: read a schedule file with MPXJ and print counts and sample activities.

Usage:
    .venv\\Scripts\\python.exe scripts\\inspect_file.py "sample-files/cleopatra elmohandesen.xer"
"""
import sys
from collections import Counter

import jpype
import mpxj  # noqa: F401  (adds the MPXJ jars to the classpath)

jpype.startJVM()

from org.mpxj.reader import UniversalProjectReader  # noqa: E402


def s(value):
    return None if value is None else str(value)


def main(path: str) -> None:
    project = UniversalProjectReader().read(path)
    if project is None:
        print("MPXJ could not recognise the file format")
        return

    props = project.getProjectProperties()
    print("== Project")
    print("  file type      :", s(props.getFileType()), "/", s(props.getFileApplication()))
    print("  name           :", s(props.getName()))
    print("  project id     :", s(props.getProjectID()))
    print("  data date      :", s(props.getStatusDate()))
    print("  start / finish :", s(props.getStartDate()), "/", s(props.getFinishDate()))
    print("  planned start  :", s(props.getPlannedStart()))
    print("  scheduled fin. :", s(props.getScheduledFinish()))
    print("  baseline proj  :", s(props.getBaselineProjectUniqueID()))

    tasks = list(project.getTasks())
    wbs = [t for t in tasks if t.getSummary()]
    activities = [t for t in tasks if not t.getSummary()]
    milestones = [t for t in activities if t.getMilestone()]

    print("\n== Counts")
    print("  WBS (summary) nodes :", len(wbs))
    print("  activities (all)    :", len(activities))
    print("  of which milestones :", len(milestones))
    print("  activity types      :", dict(Counter(s(t.getActivityType()) for t in activities)))
    print("  activity status     :", dict(Counter(s(t.getActivityStatus()) for t in activities)))

    rels = list(project.getRelations())
    print("  relationships       :", len(rels))
    print("  by type             :", dict(Counter(s(r.getType()) for r in rels)))
    print("  lags                :", dict(Counter(s(r.getLag()) for r in rels)))

    cals = list(project.getCalendars())
    print("  calendars           :", len(cals), [s(c.getName()) for c in cals])
    print("  resources           :", len([r for r in project.getResources() if r.getUniqueID() and r.getUniqueID() > 0]))
    print("  assignments         :", len(list(project.getResourceAssignments())))
    print("  baseline set on any :", any(t.getBaselineStart() is not None for t in activities))
    print("  actual start on any :", any(t.getActualStart() is not None for t in activities))
    print("  critical activities :", sum(1 for t in activities if t.getCritical()))

    print("\n== Sample activities")
    normal = [t for t in activities if not t.getMilestone()]
    for t in normal[:2] + milestones[1:2]:
        print(f"  [{s(t.getActivityID())}] {s(t.getName())}  (WBS {s(t.getParentTask().getWBS()) if t.getParentTask() else None})")
        print("     type/status      :", s(t.getActivityType()), "/", s(t.getActivityStatus()), " milestone:", bool(t.getMilestone()))
        print("     start / finish   :", s(t.getStart()), "/", s(t.getFinish()))
        print("     planned s / f    :", s(t.getPlannedStart()), "/", s(t.getPlannedFinish()))
        print("     early s / f      :", s(t.getEarlyStart()), "/", s(t.getEarlyFinish()))
        print("     late s / f       :", s(t.getLateStart()), "/", s(t.getLateFinish()))
        print("     actual s / f     :", s(t.getActualStart()), "/", s(t.getActualFinish()))
        print("     baseline s / f   :", s(t.getBaselineStart()), "/", s(t.getBaselineFinish()))
        print("     dur / rem / act  :", s(t.getDuration()), "/", s(t.getRemainingDuration()), "/", s(t.getActualDuration()))
        print("     planned duration :", s(t.getPlannedDuration()))
        print("     % complete       :", s(t.getPercentageComplete()))
        print("     TF / FF / crit   :", s(t.getTotalSlack()), "/", s(t.getFreeSlack()), "/", bool(t.getCritical()))

    print("\n== Sample relationships")
    for r in rels[:5]:
        print(f"  {s(r.getPredecessorTask().getActivityID())} -> {s(r.getSuccessorTask().getActivityID())}  {s(r.getType())}  lag {s(r.getLag())}")
    neg = [r for r in rels if r.getLag() is not None and r.getLag().getDuration() < 0]
    for r in neg:
        print(f"  negative lag: {s(r.getPredecessorTask().getActivityID())} -> {s(r.getSuccessorTask().getActivityID())}  {s(r.getType())}  lag {s(r.getLag())}")

    print("\n== Calendars")
    from java.time import DayOfWeek
    for c in cals:
        print(f"  {s(c.getName())} (uid {s(c.getUniqueID())}): parent={s(c.getParent().getName()) if c.getParent() else None}")
        print("     minutes/day     :", s(c.getCalendarMinutesPerDay()))
        for d in DayOfWeek.values():
            hours = c.getHours(d)
            ranges = [f"{s(r.getStart())}-{s(r.getEnd())}" for r in hours] if hours is not None else None
            print(f"     {s(d):<10}: type={s(c.getCalendarDayType(d))} working={bool(c.isWorkingDay(d))} hours={ranges}")
        print("     own exceptions  :", [(s(e.getFromDate()), s(e.getToDate()), bool(e.getWorking())) for e in c.getCalendarExceptions()])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "sample-files/cleopatra elmohandesen.xer")
