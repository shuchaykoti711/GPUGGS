import pytest
from logs import HEADER, T0, clock, csv_text, history, slurm

from gpuggs.importer import ImportProblem, gpus_in, prepare, read_log, seconds_of_limit


def row(**changes):
    r = dict(id="1", user="ann", part="gpu", submit=clock(0), eligible=clock(60), start=clock(120), end=clock(720), elapsed="600",
             limit="01:00:00", state="COMPLETED", tres="cpu=4,gres/gpu=2") | changes
    return "|".join(r.values())


def slurm_rows(*rows):
    return read_log("\n".join([HEADER, *rows]))


@pytest.mark.parametrize("text,expected", [
    ("cpu=4,gres/gpu=2,mem=1G", 2), ("gres/gpu:a100=3,gres/gpu=3", 3), ("gres/gpu:a100=1,gres/gpu:v100=2", 3),
    ("cpu=4", 0), ("", 0), ("gres/gpumem=40G,gres/gpuutil=5", 0)])
def test_gpus_are_never_counted_twice(text, expected):
    assert gpus_in(text) == expected


@pytest.mark.parametrize("text,expected", [("01:00:00", 3600), ("2-03:04:05", 183845), ("30:00", 1800), ("UNLIMITED", None),
                                           ("Partition_Limit", None), ("", None), ("junk", None)])
def test_time_limits(text, expected):
    assert seconds_of_limit(text) == expected


def test_queueing_starts_at_eligible_and_falls_back_to_submit():
    log = slurm_rows(row(), row(eligible="Unknown"))
    assert [r.start - r.submit for r in log.rows] == [60, 120]
    assert (log.rows[0].runtime, log.rows[0].gpus, log.rows[0].limit) == (600, 2, 3600)


def test_drops_are_counted_by_reason_and_failed_jobs_are_kept():
    log = slurm_rows(row(), row(state="FAILED"), row(state="CANCELLED by 12"), row(state="TIMEOUT"),
                     row(tres="cpu=1"),
                     row(start="Unknown", elapsed="0", state="CANCELLED"), row(state="RUNNING", end="Unknown", elapsed="0"),
                     row(elapsed="0"),
                     row(id="7.batch"))
    assert len(log.rows) == 4 and log.read == 9
    assert log.dropped == {"no GPUs": 1, "never started": 1, "still running": 1, "zero runtime": 1, "job step": 1}


def test_user_names_do_not_survive_import():
    log = slurm_rows(row(), row(), row(user="bob"))
    users = [r.user for r in log.rows]
    assert users[0] == users[1] != users[2] and not {"ann", "bob"} & set(users)
    assert "ann" not in repr(log)


def test_several_partitions_must_be_chosen():
    log = slurm_rows(row(), row(part="big"), row(part="big"))
    assert {p["name"]: p["jobs"] for p in log.partitions} == {"gpu": 1, "big": 2}
    with pytest.raises(ImportProblem, match="partition"):
        prepare(log, 8)
    assert len(prepare(log, 8, "big").records) == 2
    with pytest.raises(ImportProblem, match="nope"):
        prepare(log, 8, "nope")


def test_peak_use_is_suggested_as_the_pool_size():
    log = slurm_rows(row(), row(start=clock(700), end=clock(1300)), row(start=clock(720), end=clock(1320), tres="gres/gpu=3"))
    assert log.peak() == 5     # the first job ends exactly when the third starts


def test_csv_accepts_iso_and_unix_times():
    text = ("job_id,submit,start,runtime_s,gpus,user,estimate_s,state\n"
            f"1,{T0},{T0 + 60},600,1,ann,3600,COMPLETED\n"
            "2,2026-01-01T00:00:00Z,2026-01-01T01:01:00+01:00,600,1,ann,,\n")
    log = read_log(text)
    assert [(r.submit, r.start) for r in log.rows] == [(T0, T0 + 60)] * 2
    assert [r.limit for r in log.rows] == [3600, None]


def test_csv_without_optional_columns():
    log = read_log(f"submit,runtime_s,gpus\n{T0},10,1\n{T0 + 5},10,1\n")
    ready = prepare(log, 4)
    assert not ready.has_starts and len(ready.records) == 2
    assert any("start" in w for w in ready.quality["warnings"])


@pytest.mark.parametrize("text,words", [
    ("", "empty"), ("hello\nworld\n", "submit"), ("submit,runtime_s\n1,2\n", "gpus"),
    ("submit,runtime_s,gpus\n", "no jobs"), ("JobIDRaw|User\n1|a\n", "ElapsedRaw"), (HEADER + "\n", "no jobs"),
    ("submit,runtime_s,gpus\n1767225600000,10,1\n", "milliseconds")])
def test_broken_files_say_what_is_wrong(text, words):
    with pytest.raises(ImportProblem) as error:
        prepare(read_log(text), 8)
    assert words in str(error.value)


def test_bad_rows_do_not_crash_and_are_counted():
    good = "".join(f"{T0 + i},100,1\n" for i in range(50))
    log = read_log("submit,runtime_s,gpus\n" + good + "x,100,1\n1,2\n" + f"{T0},abc,1\n{T0},5,1.5\n" + 'a"b,"\x00\n')
    assert len(log.rows) == 50 and sum(log.dropped.values()) == 5
    # Two rows have a readable size (100 s and none), the others count as average rows.
    assert log.unknown_work in (3, 4)
    assert 0 < prepare(log, 4).quality["gpu_hours_dropped_share"] < .10


def test_stops_when_too_much_work_is_unusable():
    good = "".join(f"{T0 + i},100,1\n" for i in range(80))
    head = "submit,runtime_s,gpus\n"
    prepare(read_log(head + good + "bad,100,1\n" * 8), 4)
    with pytest.raises(ImportProblem, match="GPU-hours"):
        prepare(read_log(head + good + "bad,100,1\n" * 10), 4)


def test_jobs_too_large_for_the_pool_count_as_unusable():
    text = "submit,runtime_s,gpus\n" + f"{T0},100,1\n" * 99 + f"{T0},100,8\n"
    ready = prepare(read_log(text), 4)
    assert ready.quality["dropped"]["larger than the pool"] == 1
    assert ready.quality["gpu_hours_dropped_share"] == pytest.approx(8 / 107, abs=1e-4)
    with pytest.raises(ImportProblem, match="pool"):
        prepare(read_log(text), 0)


def test_estimates_use_limits_first_and_history_otherwise():
    rows = [f"{T0 + i * 1000},{T0 + i * 1000},100,1,ann,{'500' if i == 2 else ''}" for i in range(4)]
    ready = prepare(read_log("submit,start,runtime_s,gpus,user,estimate_s\n" + "\n".join(rows)), 4)
    assert [r.job.estimate for r in ready.records] == [86400, 100, 500, 100]
    assert (ready.quality["estimates_from_limits"], ready.quality["estimates_from_history"]) == (1, 3)


def test_slurm_and_csv_give_the_same_jobs():
    jobs, starts = history(days=40)
    a, b = prepare(read_log(slurm(jobs, starts)), 8), prepare(read_log(csv_text(jobs, starts)), 8)
    assert a.records == b.records and len(a.records) == len(jobs)
    assert a.log.weeks == b.log.weeks == 5
    assert any("daylight" in w for w in a.quality["warnings"]) and not any("daylight" in w for w in b.quality["warnings"])


def test_a_four_week_log_has_four_full_weeks():
    text = "submit,runtime_s,gpus\n" + "".join(f"{T0 + d * 86400 + 3600},100,1\n" for d in range(28))
    assert prepare(read_log(text), 4).log.weeks == 4


def test_size_limit():
    with pytest.raises(ImportProblem, match="limit"):
        read_log("submit,runtime_s,gpus\n" + "1,1,1\n" * 50, max_chars=100)
    with pytest.raises(ImportProblem, match="limit"):
        read_log("submit,runtime_s,gpus\n" + "1,1,1\n" * 50, max_rows=10)


def test_losses_in_other_partitions_do_not_count():
    good = slurm(*history(days=30)).splitlines()
    other = "x|u|debug|2026-01-03T00:00:00|2026-01-03T00:00:00|2026-01-03T00:00:00|Unknown|900000|1-00:00:00|RUNNING|gres/gpu=64"
    one = other.replace("RUNNING", "COMPLETED").replace("|900000|", "|60|")
    raw = read_log("\n".join([*good, *[other] * 50, one]))
    assert prepare(raw, 8, "gpu").quality["rows_read"] == len(good) - 1
    assert prepare(raw, 8, "gpu").quality["dropped"] == {}
    with pytest.raises(ImportProblem, match="still running: 50"):
        prepare(raw, 64, "debug")


def test_rows_without_a_readable_partition_count_for_every_one():
    good = slurm(*history(days=30)).splitlines()
    q = prepare(read_log("\n".join([*good, "broken"])), 8).quality
    assert q["dropped"] == {"unreadable row": 1} and q["gpu_hours_dropped_share"] > 0


@pytest.mark.parametrize("state", ["COMPLETED", "RUNNING"])
@pytest.mark.parametrize("runtime,gpus", [("nan", "1"), ("inf", "1"), ("1e308", "8"), ("60", "9" * 30), ("-5", "1")])
def test_impossible_numbers_drop_the_row(runtime, gpus, state):
    rows = csv_text(*history(days=30), columns=("submit", "start", "runtime_s", "gpus")).splitlines()
    text = "\n".join([rows[0] + ",state", *(r + ",COMPLETED" for r in rows[1:]), f"1767225600,1767225600,{runtime},{gpus},{state}"])
    q = prepare(read_log(text), 8).quality
    assert sum(q["dropped"].values()) == 1 and 0 <= q["gpu_hours_dropped_share"] < .1


def test_usage_comes_from_columns_or_jobstats_and_missing_is_unknown():
    from test_jobstats import node, pack
    used = ("0,", "55.5,20", ",", "nan,5", "900,5")
    text = "submit,start,runtime_s,gpus,gpu_util,gpu_mem\n" + "".join(f"0,0,100,1,{x}\n" for x in used)
    ready = prepare(read_log(text), 8)
    assert [ready.usage.get(id(r)) for r in ready.records] == [(0, None), (55.5, 20), None, None, None]
    head = "Submit|Start|ElapsedRaw|AllocTRES|AdminComment\n"
    row = "2026-01-01T00:00:00|2026-01-01T00:00:00|100|gres/gpu=1|"
    summary = pack(node(a={"gpu_utilization": {"0": 7}}))
    ready = prepare(read_log(f"{head}{row}{summary}\n{row}JS1:Short\n{row}\n"), 8)
    assert [ready.usage.get(id(r)) for r in ready.records] == [(7, None), None, None]


def test_peak_memory_from_a_column_or_jobstats():
    from test_jobstats import node, pack
    text = "submit,start,runtime_s,gpus,gpu_mem_gb\n" + "".join(f"0,0,100,1,{x}\n" for x in ("30", "", "-1", "nan", "x"))
    ready = prepare(read_log(text), 8)
    assert [ready.peaks.get(id(r)) for r in ready.records] == [30, None, None, None, None] and ready.gpu_gb is None
    use = {"gpu_utilization": {"0": 7}, "gpu_used_memory": {"0": 30 * 2 ** 30}, "gpu_total_memory": {"0": 80 * 2 ** 30}}
    text = f"Submit|Start|ElapsedRaw|AllocTRES|AdminComment\n2026-01-01|2026-01-01|100|gres/gpu=1|{pack(node(a=use))}\n"
    ready = prepare(read_log(text), 8)
    assert list(ready.peaks.values()) == [30] and ready.gpu_gb == 80


def test_start_and_end_stand_in_for_a_missing_run_time():
    jobs, starts = history(days=30)
    plain = csv_text(jobs, starts, columns=("submit", "start", "runtime_s", "gpus", "user")).splitlines()
    swapped = ["submit,start,end,gpus,user"]
    for line in plain[1:]:
        submit, start, runtime, gpus, user = line.split(",")
        swapped.append(f"{submit},{start},{float(start) + float(runtime)},{gpus},{user}")
    a, b = (prepare(read_log("\n".join(x)), 8) for x in (plain, swapped))
    assert a.records == b.records and b.has_starts and a.quality["hash"] == b.quality["hash"]


def test_jobs_without_an_end_or_that_end_too_early_are_counted():
    good = f"{T0},{T0 + 5},{T0 + 5005},1\n" * 40
    log = read_log("submit,start,end,gpus\n" + good + f"{T0},{T0},,1\n{T0},,,1\n{T0},{T0 + 50},{T0 + 10},1\n{T0},{T0},{T0},1\n")
    assert len(log.rows) == 40 and log.rows[0].runtime == 5000
    assert log.dropped == {"still running": 1, "never started": 1, "unreadable row": 1, "zero runtime": 1}
    assert log.unknown_work == 2


def test_a_run_time_column_wins_over_start_and_end():
    assert read_log(f"submit,start,end,runtime_s,gpus\n{T0},{T0},{T0 + 100},60,1\n").rows[0].runtime == 60


def test_sacct_without_elapsed_uses_start_and_end():
    head = "JobIDRaw|User|Submit|Start|End|State|AllocTRES"
    log = read_log(f"{head}\n1|a|{clock(T0)}|{clock(T0 + 60)}|{clock(T0 + 360)}|COMPLETED|gres/gpu=2\n"
                   f"2|a|{clock(T0)}|{clock(T0 + 60)}|Unknown|RUNNING|gres/gpu=2\n")
    assert [(r.runtime, r.gpus) for r in log.rows] == [(300, 2)] and log.dropped == {"still running": 1}
    with pytest.raises(ImportProblem, match="ElapsedRaw"):
        read_log("JobIDRaw|Submit|Start|AllocTRES\n")


def test_the_message_names_both_ways_to_give_a_run_time():
    with pytest.raises(ImportProblem, match="runtime_s or both start and end"):
        read_log(f"submit,start,gpus\n{T0},{T0},1\n")
