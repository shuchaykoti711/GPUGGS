"""Independent, slow, readable FCFS / EASY simulator. Shares no code with sim.c."""
from heapq import heappush, heappop

def simulate(jobs, capacity, backfill):
    """jobs: list of (submit, runtime, gpus) sorted by submit. Returns start times."""
    starts = [None] * len(jobs); running = []; waiting = []; free = capacity; nxt = 0
    def launch(i, now):
        nonlocal free
        starts[i] = now; free -= jobs[i][2]; assert free >= 0
        heappush(running, (now + jobs[i][1], i))
    while nxt < len(jobs) or waiting:
        now = min(jobs[nxt][0] if nxt < len(jobs) else float("inf"),
                  running[0][0] if running else float("inf"))
        while running and running[0][0] <= now:
            free += jobs[heappop(running)[1]][2]
        while nxt < len(jobs) and jobs[nxt][0] <= now:
            waiting.append(nxt); nxt += 1
        while waiting and jobs[waiting[0]][2] <= free:
            launch(waiting.pop(0), now)
        if not (backfill and waiting and free):
            continue
        need, avail, shadow = jobs[waiting[0]][2], free, now
        for end, i in sorted(running):          # earliest time the head job can start
            if avail >= need: break
            avail += jobs[i][2]; shadow = end
        spare, keep = avail - need, [waiting[0]]
        for i in waiting[1:]:
            _, run, g = jobs[i]
            fits_before = now + run <= shadow
            if g <= free and (fits_before or g <= spare):
                if not fits_before: spare -= g
                launch(i, now)
            else: keep.append(i)
        waiting = keep
    return starts
