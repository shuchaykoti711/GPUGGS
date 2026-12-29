# Were GPUs free while jobs waited?

Mostly not. In the Helios logs, 82% of the time jobs spent waiting, too few GPUs were free. For the other 18%, enough were free and the job still waited.

That average hides a split. In 17 of the 168 busy windows, about 1 in 10, at least half of the waiting happened with enough GPUs free. Buying more may not fix those.

| Check | Value | 95% range |
| --- | --- | --- |
| Windows of 28 days | 251, from 73 pools | |
| Windows with any wait over 60 seconds | 245 | |
| Job-hours waited | 196,392 | |
| Share with enough free GPUs | 17.9% | 12.1% to 25.4% |
| Venus, Earth, Saturn, Uranus | 17.5%, 26.8%, 21.5%, 12.6% | |
| Windows with 100 or more job-hours waited | 168 | |
| Median share in those | 9.9% | 5.7% to 17.7% |
| Of those, windows where at least half was with enough free | 17, or 10.1% | 4.9% to 16.0% |

The ranges come from drawing whole pools again 4,000 times, because windows from one pool are related.

## Method

Only recorded times are used. Nothing is simulated. Free GPUs at a moment are the pool size minus the GPUs of every job running then, including jobs that started before the window. Each wait over 60 seconds is walked through piece by piece as that number changes. The windows are the 251 from `studies/helios`.

## Limits

- The log cannot say why a job waited when enough GPUs were free. It could be job order, priorities, user limits, or free GPUs spread across machines.
- Each job is judged alone. Two waiting jobs may count the same free GPUs.
- In 49 of the 153 windows with 20 or more big jobs, those jobs started within a minute at least 50 points more often than there was room for them. People there may have waited before submitting, so real waiting could be higher.
- In one window up to 240 GPUs were in use in a pool listed with 216. It is kept, with no GPUs counted as free at those times.
- One company, 2020.

`python studies/why_waiting/run.py` repeats it in about 15 seconds after the 36 MB Helios download (CC BY 4.0). Every window is in `results/windows.csv`.
