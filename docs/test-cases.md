# Hand-worked schedules

Notation: Job(submit, runtime, gpus, estimate). Work through the first two on paper before reading the code.

Shared setup, pool of 4 GPUs:
- A = Job(0, 10, 3, 10) starts at 0 and leaves 1 GPU free
- B = Job(1, 5, 4, 5) needs the whole pool, so it is reserved for t = 10

| # | Jobs | Policy | Starts | Why |
| --- | --- | --- | --- | --- |
| 1 | A, B, Job(2,6,1,6) | fcfs | 0, 10, 15 | The small job would fit but may not pass B |
| 2 | A, B, Job(2,6,1,6) | easy | 0, 10, 2 | Ends at 8, before B's reservation |
| 3 | A, B, Job(2,9,1,9) | easy | 0, 10, 15 | Would end at 11 and delay B |
| 4 | A, Job(1,5,3,5), Job(2,100,1,100) | easy | 0, 10, 2 | The head leaves 1 spare GPU, so a long job may use it |
| 5 | Job(0,10,2,10), Job(1,5,3,5), Job(2,100,1,100), Job(3,100,1,100) | easy | 0, 10, 2, 15 | The one spare GPU is spent once |
| 6 | Job(0,10,2,10), Job(0,10,1,10), Job(1,5,2,5), Job(2,100,1,100) | easy | 0, 0, 10, 2 | Both jobs ending at 10 count toward spare. Swapping the first two gives the same result. |
| 7 | A, B, Job(2,6,1,60) | easy | 0, 10, 15 | A padded estimate hides a usable gap |
| 8 | A, B, Job(2,6,1,60) | easy_oracle | 0, 10, 2 | True runtimes reveal it |
| 9 | A, B, Job(2,20,1,6) | easy | 0, 22, 2 | An underestimate delays the head from 10 to 22 |
| 10 | Job(0,100,3,10), B, Job(50,5,1,5) | easy | 0, 100, 105 | A job past its estimate keeps its GPUs |

More cases, with the pool size listed:

| # | Pool | Jobs | Policy | Starts | Why |
| --- | --- | --- | --- | --- | --- |
| 11 | 4 | Job(0,10,4), Job(1,50,4), Job(2,1,4) | sjf_oracle | 0, 11, 10 | The shorter job jumps ahead |
| 12 | 4 | Job(0,10,4), Job(10,1,4) | fcfs | 0, 10 | GPUs return before new jobs are considered |
| 13 | 1 | Job(0,5,1), Job(0,1,1) | fcfs | 0, 5 | Ties keep input order |
| 14 | 1 | Job(5,1,1), Job(0,10,1) | fcfs | 10, 0 | Unsorted input; results keep input order |
