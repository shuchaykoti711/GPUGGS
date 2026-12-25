"""Deliberately naive simulator used only to check the engine.

It shares no code with starx.engine: it keeps plain lists, recomputes everything at
every event and rechecks the whole queue each time. Slow and easy to read.
"""


def reference(jobs, capacity, policy):
    n = len(jobs)
    order = sorted(range(n), key=lambda i: (jobs[i].submit, i))
    start, waiting, arrived, now = {}, [], 0, float('-inf')
    believe = {"easy": lambda j: j.estimate, "easy_oracle": lambda j: j.runtime}.get(policy)
    while len(start) < n:
        future = [jobs[i].submit for i in order[arrived:arrived + 1]]
        future += [start[i] + jobs[i].runtime for i in start if start[i] + jobs[i].runtime > now]
        now = min(future)
        while arrived < n and jobs[order[arrived]].submit <= now:
            waiting.append(order[arrived])
            arrived += 1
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
            continue
        while waiting and jobs[waiting[0]].gpus <= free:
            launch(waiting[0])
        if believe is None or not waiting:
            continue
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
    return [start[i] for i in range(n)]
