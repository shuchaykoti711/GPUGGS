"""Deliberately naive simulator used only to check the engine.

It shares no code with gpuggs.engine: it keeps plain lists, recomputes everything at
every event and rechecks the whole queue each time. Slow and easy to read.
"""


def reference(jobs, capacity, policy, overflow=None):
    """Start times. With overflow=(max_wait, provision[, cloud GPUs, cloud speed]), returns (start times, sent to cloud)."""
    limited = overflow is not None and len(overflow) == 4
    most, speed = overflow[2:] if limited else (None, 1)
    left = {}       # with a cloud limit: when each job left for the cloud
    n = len(jobs)
    order = sorted(range(n), key=lambda i: (jobs[i].submit, i))
    start, cloud, waiting, arrived, now = {}, {}, [], 0, float('-inf')
    believe = {"easy": lambda j: j.estimate, "easy_oracle": lambda j: j.runtime}.get(policy)

    def schedule():
        """One full pass of the policy at the current moment, from scratch."""
        running = [i for i in start if start[i] + jobs[i].runtime > now]
        free = capacity - sum(jobs[i].gpus for i in running)

        def launch(i):
            nonlocal free
            start[i] = now
            running.append(i)
            waiting.remove(i)
            free -= jobs[i].gpus

        if policy == "sjf_oracle":
            for i in sorted(waiting, key=lambda i: (jobs[i].runtime, order.index(i))):
                if jobs[i].gpus <= free:
                    launch(i)
            return
        while waiting and jobs[waiting[0]].gpus <= free:
            launch(waiting[0])
        if believe is None or not waiting:
            return
        head = waiting[0]
        # Earliest believed moment at which enough GPUs are back.
        moments = sorted({start[i] + believe(jobs[i]) for i in running})
        back = lambda t: free + sum(jobs[i].gpus for i in running if start[i] + believe(jobs[i]) <= t)
        t = next(m for m in moments if back(m) >= jobs[head].gpus)
        spare, shadow = back(t) - jobs[head].gpus, max(t, now)
        for i in list(waiting[1:]):
            short = now + believe(jobs[i]) <= shadow
            if jobs[i].gpus <= free and (short or jobs[i].gpus <= spare):
                launch(i)
                spare -= 0 if short else jobs[i].gpus

    def room():
        return most - sum(jobs[i].gpus for i, t in left.items() if t + overflow[1] + jobs[i].runtime / speed > now)

    while len(start) + len(cloud) < n:
        future = [jobs[i].submit for i in order[arrived:arrived + 1]]
        future += [start[i] + jobs[i].runtime for i in start if start[i] + jobs[i].runtime > now]
        if overflow:
            future += [jobs[i].submit + overflow[0] for i in waiting]
        if limited:
            future += [t + overflow[1] + jobs[i].runtime / speed for i, t in left.items()]
            future = [t for t in future if t > now]
        now = min(future)
        while arrived < n and jobs[order[arrived]].submit <= now:
            i = order[arrived]
            if overflow and jobs[i].gpus > capacity and not limited:
                cloud[i] = jobs[i].submit + overflow[1]
            else:
                waiting.append(i)
            arrived += 1
        large = [i for i in waiting if jobs[i].gpus > capacity]
        waiting[:] = [i for i in waiting if i not in large]
        schedule()
        if limited:
            gone = []
            for i in large + [i for i in waiting if jobs[i].submit + overflow[0] <= now]:
                if jobs[i].gpus <= room():
                    left[i], cloud[i] = now, now + overflow[1]
                    gone.append(i)
            waiting[:] = [i for i in waiting if i not in gone]
            if gone:
                schedule()
            waiting[:] = sorted([i for i in large if i not in gone] + waiting, key=order.index)
            continue
        overdue = [i for i in waiting if overflow and jobs[i].submit + overflow[0] <= now]
        for i in overdue:
            waiting.remove(i)
            cloud[i] = jobs[i].submit + overflow[0] + overflow[1]
        if overdue:
            schedule()
    starts = [cloud[i] if i in cloud else start[i] for i in range(n)]
    return (starts, [i in cloud for i in range(n)]) if overflow else starts
