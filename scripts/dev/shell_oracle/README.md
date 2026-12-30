# scripts/dev/shell_oracle/

Checks torra's verdicts against what a command really does. Every other test compares a verdict with an
answer someone wrote down, so it can only find a gap somebody already thought of.

| File | Holds |
|---|---|
| `oracle.py` | The check and its command line. A line that runs without a tick must start only programs torra also lets run by themselves; a SAFE one must change no file, a CAUTION one no protected file |
| `sandbox.py` | Runs a line with the real bash under bubblewrap: no network, no home, throwaway `/etc`, `/srv`, `/tmp` and the rest, compared before and after |
| `shim.c` | Stands in for every program there. It records the arguments, then runs the real program only if `sweep.REAL` lists it |
| `shapes.py` | 154 ways bash runs a command inside another line, 37 lead-ins a parser can misread, 22 spellings of a name; all pairs, random nests, random noise |
| `gtfobins.py` | Rates every command in GTFOBins, a public list of harmful uses of ordinary programs, and prints what runs without a tick |
| `sweep.py` | Every option of every installed program torra can vouch for, each given a file to write and a program to run; for the programs that write, two options at once too |

```bash
cd <repo root>; export PYTHONPATH=.
uv run python scripts/dev/shell_oracle/oracle.py shapes                       # about 25 seconds
uv run python scripts/dev/shell_oracle/oracle.py random --count 5000 --seed 2 # a new seed is a new test
uv run python scripts/dev/shell_oracle/oracle.py noise --count 12000 --seed 3
uv run python scripts/dev/shell_oracle/oracle.py options --only git           # one program
uv run python scripts/dev/shell_oracle/oracle.py options --skip git --part 1/4
uv run python scripts/dev/shell_oracle/oracle.py pairs --count 3000 --seed 4  # two options at once
uv run python scripts/dev/mutate_gates.py --count 48                          # do the tests notice a break?
```

`oracle.py` exits 1 when it finds a miss. A miss goes into `FOUND` in `tests/test_shell_shapes.py` with its fix.

**The full option sweep of 2026-12-27:** 158,207 lines over 168 programs, 65,318 of them run without a tick, and
none ran the planted program. It takes about three minutes on 10 workers. It found that `git tag -i v1` creates a tag
while rated SAFE (fixed the same day), and three harmless kinds that `options` still prints: a temporary file (`zgrep -f`,
`systemd-analyze verify --global`), a program's own cache (`gsettings`), and `file -p` putting a file's times back.

**Two options at once, 2026-12-29:** the sweep above gives one option at a time, so it never saw `zip -T -TT CMD` or
`install -s --strip-program=CMD`, which run CMD only together. `pairs` does: run on the code before each fix it finds
both, and after them 200,000 lines over 20 programs gave no miss. `tar` and `rsync` have more pairs than `--count`,
so each seed tries a different sample of theirs.

**What a clean run does not show.**

- Programs that need a device, a service or the network do nothing here, so their effects are not seen.
  `systemctl`, `docker`, `apt` and the others in `sweep._NEVER` are recorded and never started.
- `options` counts the planted program and file changes only, not a program's own helpers or what it reads.
- `shapes.py` holds the shapes its author knew. `noise` does not depend on that, but only about 1 in 20 of
  its lines runs the planted command.
- Judgement is out of scope: whether an allowed command was a good idea, and whether the model asks when a
  request is vague (`docs/STATUS.md` 6.1).

The choice of methods follows public work: running candidates in a sandbox (arXiv 2606.15549, on how denylists
in AI agents fail), comparing a parser with bash on generated input (ShellFuzzer, arXiv 2408.00433), and
the rule that a safe whole must have safe parts (the `safe-chains` project's fuzzing notes).
