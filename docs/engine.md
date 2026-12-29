# How the queue engine works

The clock jumps between moments when a job arrives or finishes. At each one, finished jobs return GPUs, new jobs join the queue, then the policy starts what it may. Jobs take all their GPUs at once and are never interrupted.

**First come, first served:** the oldest job blocks everyone behind it, even when a smaller job would fit.

**EASY backfill:** reserve the earliest expected start for the oldest job. A later job may jump ahead if it should finish before that reservation, or if it only uses GPUs the oldest job will not need.

Example, 4 GPUs: A uses 3 GPUs from 0 to 10. B arrives at 1 and needs all 4, so it is reserved for 10. C arrives at 2 needing 1 GPU for 6. First come, first served starts C at 15. Backfill starts it at 2, because it ends at 8 and B still starts at 10.

**Bad estimates hurt.** If C claimed 6 but ran 20, B would wait until 22. If C claimed 60, the gap would go unused.

**Why refused jobs are not rechecked.** Between releases, the reservation gets closer and free and spare GPUs only shrink. A job refused earlier would be refused again, so only new arrivals are checked. The reference simulator in `tests/` rechecks everything and gives identical schedules.

**Limited cloud.** Without a limit, an overdue job always gets cloud GPUs. With one, overdue jobs take what is free, oldest first. The rest stay in line and try again each time cloud GPUs come back, and may start on an owned GPU first. A faster or slower cloud divides run time by its speed.

**Overdue jobs.** A job past its estimate keeps its GPUs and is expected to end any moment. Ties are compared on original estimates, or several overdue jobs would look tied and spare GPUs would appear from nowhere.
