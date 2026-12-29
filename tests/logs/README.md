# Messy test logs

Made from one 28 day period of the Helios trace (Earth, vcSoL, CC BY 4.0, github.com/S-Lab-System-Group/HeliosData), rewritten to look like exports people really have. Dates are shifted. The pool has 32 GPUs.

- clean.txt: the plain sacct export the app asks for
- messy.txt: the same, plus 5 running, 8 pending, 90 cancelled before starting, and 40 CPU-only jobs
- twoparts.txt: two partitions, gpu and gpu-short
- twotypes.txt: one partition with A100 and V100 jobs mixed
- mig.txt: adds 200 jobs that use a slice of a GPU (1g.10gb)
- othercols.txt: fewer columns, no time limit
- human.txt: sacct without -P, lined up with spaces
- k8s.csv: a Kubernetes style export with created_at, started_at, finished_at and gpu_count
