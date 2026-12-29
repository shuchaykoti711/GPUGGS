# Balancing models

Split the work between a big model and a small one. The page was first called AI Model Economics, then "Is the bigger model worth it?".

A second mode. It takes measured results for a few AI models and shows which one to use, and when that changes.

It builds on two projects from Stanford's Hazy Research and Scaling Intelligence Lab:
- **Intelligence Per Watt** (IPW) measures accuracy, energy and time. Paper: arXiv 2511.07885.
- **Joules to GDP** (J2G) values completed work against its cost and energy. Paper: arXiv 2610.30858.

G-PUGGs is independent. Say "built on published results from", never "with" or "endorsed by". Users never need to install either project.

## The idea
Their headline measure, net value per joule, is the right goal only when energy is what you run out of. Most people run out of something else first. The best model depends on **what limits you**:

| What runs out first | Pick the model with the most |
| --- | --- |
| Tasks to do | net value per task |
| GPU time | net value per GPU-hour |
| Energy or power | net value per joule |

This mode finds which limit applies and recommends a model, or a mix of them.

## Formulas
Per task, for each model: V credited value, C cost of running it, E energy, H machine-hours.

    V = share of tasks that succeed x value of one success
    value of one success = expert hours x hourly wage          (their definition)
    net = V - C - review cost - (1 - success) x cost of a missed failure

Review cost and cost of a missed failure are additions by G-PUGGs. The paper leaves review out. Both default to 0, so the default matches the paper. If review costs apply equally to every model, they only matter when doing nothing would be better; keep "leave tasks undone" as an option worth $0.

Published results give V directly, without a success rate. For those rows the missed-failure field is off, with a note saying why.

**Choosing a mix.** Let x be tasks per day given to each model:

    maximize sum(x net)
    subject to sum(x) <= tasks, sum(x E) <= energy limit, sum(x C) <= budget, sum(x H) <= machine-hours limit, x >= 0

Works for any number of models up to 6. With four limits the best answer uses at most four models. Solve by checking every corner point; there are few enough. No solver library. Any limit can be left blank. Machine-hours only compare models on the same kind of machine; otherwise turn that limit off and say why.

**Whole tasks.** Use a small branch and bound search built on the same corner-point solver. No outside solver. Reference code is at the end of this file. Rounding alone is not good enough: with 1,000 tasks, 10 MJ, model A (6 MJ, $7.00) and model B (5 MJ, $5.50), rounding picks one A for $7.00, but two B give $11.00. This is a required test.

- Stop after 200 steps. Always report the upper bound and the gap to it. If the gap is zero, say "best possible". Otherwise say "not proved best, within X% of the best possible".
- Whole tasks are the recommendation everywhere: headline, table and gains. Split tasks are shown apart, as the theoretical upper bound. The map and the switching points use split tasks, and say so.
- Test against checking every possibility on small problems.

**What limits you.** Name every limit that is used up, also when several run out at once. At exactly 430 MJ both tasks and energy do. For each, show the value of one more unit: the change in net value from raising that limit slightly. With 1,000 tasks and 200 MJ, one more MJ is worth $95.35. Below 97 MJ it is worth about $418. At 430 MJ or more it is worth nothing, because tasks run out first.

That is the value at the margin, before whole tasks. Also show the actual gain from a chosen increase by solving again: going from 200 to 201 MJ adds $95.25. Label them "value of a little more" and "actual gain".

**Do not charge for electricity twice.** Cloud rental prices, including the paper's, already include power. The electricity field appears only when the person says they run their own machine and entered a cost without power.

**Each row is a model on a machine.** Write "GLM 5.2 on 8x H200", never the model alone. Differences come from both, so do not credit them to the model.

**Never better:** hide nothing, but mark a model "never the best pick" when another one has at least as much net value and uses no more of anything that has a limit set: energy, spending, and machine-hours. Every model uses one task, so tasks never matter here. If two models tie on everything, mark neither.

## Built-in example: the J2G paper
Table 23, one attempt per task, compared with experts who did not use AI. **Check every number against the PDF before committing it.** Cite the table, the arXiv version and the date.

| Model | Machine | Value | Cost | Energy (kJ) |
| --- | --- | --- | --- | --- |
| GLM 5.2 | 8x H200 | $74.19 | $1.92 | 430 |
| Qwen3.6-27B | 8x H100 | $67.81 | $4.12 | 516 |
| Gemma 4 31B | 8x H100 | $41.38 | $0.86 | 97 |
| GPT-OSS 120B | 8x H100 | $39.73 | $1.98 | 137 |
| GPT-OSS 20B | 8x H100 | $35.88 | $1.12 | 103 |

**Check values**
- Net value per task: GLM 72.27, Qwen 63.69, Gemma 40.52, 120B 37.75, 20B 34.76.
- Net value per MJ: 168.1, 123.4, 417.5 (417.7 from the rounded inputs), 275.7 (275.5), 336.0 (337.5). The paper rounds energy, so allow 1%.
- On value, cost and energy, only GLM and Gemma are ever the best pick.
- 1,000 tasks a day:

| Energy limit per day | Best mix | Net value per day |
| --- | --- | --- |
| 50 MJ | 515.5 Gemma, rest undone | $20,887 |
| 97 MJ | 1,000 Gemma | $40,520 |
| 200 MJ | 309.3 GLM, 690.7 Gemma | $50,341 |
| 430 MJ or more | 1,000 GLM | $72,270 |

- The 200 MJ row in whole tasks: 309 GLM and 691 Gemma, using 199.897 MJ, worth $50,330.75.

- Holding everything else fixed, electricity would need to cost about $343 per kWh more than it does before Gemma beat GLM on net value per task. This is the same $95.35 per MJ as above in other units.

This example cannot use the machine-hours limit, because GLM ran on H200s and the others on H100s.

## Interface
- Home page question: **"Is the bigger model worth it?"** Opens on the 200 MJ example with its answer showing, with the 500 MJ one a click away. A saved comparison always comes first.
- **Answer:** first the action, such as "Use GLM 5.2 on 8x H200." Under it, what the dollar values assume, and whether a number is still a guess. Then what runs out and what would change it: "Below 119 kWh (430 MJ) a day, start moving tasks to Gemma 4 31B."
- **Energy** is shown in kWh with MJ beside it. The engine, files and links keep MJ and kJ, and the paper's values per MJ stay as they are.
- **Where does this come from?** sits next to the first dollar value and says how it is worked out, that the judge agreed with human reviewers on 23 of 32 comparisons, and that it is not income.
- **Decision map:** tasks per day across, energy limit per day down. Color by model, and show mixes as mixes. This is the main picture.
- **Table:** the measures side by side, with the winner of each marked. People should see that they disagree. Value per machine-hour is hidden when no model has one. On narrow screens the published range and the split tasks move under each row.
- **Sliders:** value of a success, review cost, cost of a missed failure, and electricity price for people running their own machine. Results update at once.
- **What would change the answer:** the nearest switching point for each input. In the example, Gemma's net value per task would have to be 1.78 times higher to match GLM's.
- **How sure:** the paper gives ranges for net value per MJ: GLM 126.0 to 222.4, Gemma 239.5 to 642.9. Show them next to the numbers. They describe the ratio, not value or energy separately, so do not turn them into probabilities or feed them to the solver. Let people move any input by a chosen percentage and see whether the answer holds.
- **Save image:** a 1200x675 picture with the answer, what it assumes and the map, drawn in the browser. Examples are marked.
- Share link with every input in the URL after `#`. No servers.
- Export and import as JSON with a version. The comparison is saved in the browser once edited.

## Your own numbers
**1. Type them in:** success rate, cost per task, energy per task, seconds per task, up to 6 models. An API model needs only a name, a price per task and a success rate. Its energy stays blank, which turns the energy limit off. No API prices or success rates are built in.

**2. Import `summary.json` from `ipw run` or `ipw bench`.** One file per model.

| Need | Field |
| --- | --- |
| Model, dataset | `config.model`, `config.dataset` (fall back to a text box if missing) |
| Tasks | `totals.queries` |
| Successes | `totals.resolved` |
| Energy, joules | `totals.gpu_energy_joules` + `totals.cpu_energy_joules` |
| Cost | `totals.cost_usd`, or time x a price the person enters |
| Time | `totals.wall_clock_s`, and `config.concurrency` if present |

**Time is not machine-hours when runs overlap.** `totals.wall_clock_s` adds up each task's own duration, so tasks running at once are counted more than once. Use it for machine-hours only when `config.concurrency` is present and equals 1. Otherwise leave machine-hours blank, say why, and let people type the real start-to-finish time.

- **Success rate = resolved / queries.** IPW's own `accuracy` leaves out unscorable tasks, and J2G counts timeouts as losses. Show both when they differ.
- Do not count the `judge_*` fields. Grading is not part of doing the work.
- Any value can be null, and energy is null for cloud models. Ask the person or turn off the energy limit. Never treat missing as zero.
- This energy leaves out memory (DRAM), which J2G includes. Say so if the two are shown together.
- `ipw profile` also writes a `summary.json`, with no results in it. Detect it by the missing `totals` and explain that `ipw run` or `ipw bench` is needed.
- Warn if the files used different datasets or numbers of tasks.
- Create test files by calling their real `export_summary_json` from a pinned commit, and commit the output with its source and Apache 2.0 notice.
- With fewer than 100 tasks, show a 90% range for the success rate (Wilson interval) and whether the recommendation holds at both ends.

## Say this on the page
- Label every dollar value "estimated from benchmark tasks". It is expert hours x median wage, not income, profit or measured productivity.
- The paper covers 220 tasks, one AI judge and one agent setup. Its costs are cloud list prices.
- Tasks are treated as interchangeable on average. In reality, harder tasks may need the bigger model.
- No AI judge runs in G-PUGGs.

## Code
`src/gpuggs/modelchoice.py` (formulas, corner-point solver, switching points) and `src/gpuggs/ipw.py` (importer). Zero dependencies, no file access. TypeScript only shows results. Test the solver against brute force on random small cases.

## Done when
- Every check value passes in Python and in the browser engine.
- Real IPW exports import, and a `profile` file, a null field and a broken file each give a clear message.
- The example answers at once, before the engine loads.
- It works at phone width.

## Reference code

Matched every one of 400 small random problems checked by brute force. Rewrite it in the repo's style, with clear names and types.

```python
import math
import itertools
def solve(net,use,cap):
    """LP by corner points: maximize net.x, use[r].x<=cap[r], x>=0. Pure Python."""
    n,m=len(net),len(cap); best=(0,[0]*n)
    for k in range(1,min(n,m)+1):
        for S in itertools.combinations(range(n),k):
            for R in itertools.combinations(range(m),k):
                A=[[use[r][j] for j in S]+[cap[r]] for r in R]; ok=True
                for c in range(k):
                    p=max(range(c,k),key=lambda i:abs(A[i][c]))
                    if abs(A[p][c])<1e-12: ok=False;break
                    A[c],A[p]=A[p],A[c]
                    for i in range(k):
                        if i!=c:
                            f=A[i][c]/A[c][c]; A[i]=[a-f*b for a,b in zip(A[i],A[c])]
                if not ok: continue
                x=[0]*n
                for i,j in enumerate(S): x[j]=A[i][k]/A[i][i]
                if min(x)<-1e-9 or any(sum(u*v for u,v in zip(use[r],x))>cap[r]*(1+1e-9)+1e-9 for r in range(m)): continue
                v=sum(a*b for a,b in zip(net,x)); best=max(best,(v,x))
    return best
def whole(net,use,cap,x):
    x=[int(v+1e-9) for v in x]
    left=[c-sum(u*v for u,v in zip(use[r],x)) for r,c in enumerate(cap)]
    while True:
        f=[j for j in range(len(net)) if net[j]>0 and all(use[r][j]<=left[r]+1e-9 for r in range(len(cap)))]
        if not f: return x
        j=max(f,key=lambda j:net[j]); x[j]+=1; left=[l-use[r][j] for r,l in enumerate(left)]

def exact(net,use,cap,maxn=50):
    n=len(net); m=len(cap)
    v,x=solve(net,use,cap); inc=whole(net,use,cap,x); iv=sum(a*b for a,b in zip(net,inc)); root=v
    stack=[(v,[0]*n,[None]*n)]; nodes=0; 
    while stack:
        ub,lo,hi=stack.pop()
        if ub<=iv+1e-9: continue
        nodes+=1
        if nodes>maxn: stack.append((ub,lo,hi)); return inc,iv,max(s[0] for s in stack),nodes
        c=[cap[r]-sum(use[r][j]*lo[j] for j in range(n)) for r in range(m)]
        if min(c)<-1e-9: continue
        U=[u[:] for u in use]; C=[max(0,q) for q in c]
        for j in range(n):
            if hi[j] is not None: U.append([1 if i==j else 0 for i in range(n)]); C.append(hi[j]-lo[j])
        v,y=solve(net,U,C); v+=sum(a*b for a,b in zip(net,lo)); x=[a+b for a,b in zip(lo,y)]
        if v<=iv+1e-9: continue
        w=whole(net,use,cap,x); wv=sum(a*b for a,b in zip(net,w))
        if wv>iv: inc,iv=w,wv
        fr=[(abs(a-round(a)),j) for j,a in enumerate(x)]; f,j=max(fr)
        if f<1e-7: continue
        k=math.floor(x[j]); h2=hi[:]; h2[j]=k; l2=lo[:]; l2[j]=k+1
        stack.append((v,lo,h2))
        if hi[j] is None or k+1<=hi[j]: stack.append((v,l2,hi))
    return inc,iv,iv,nodes
```
