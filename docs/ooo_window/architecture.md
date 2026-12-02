# Vortex Instruction Issue: How It Works Today, and the Per-Warp OoO Window

This note is for readers who know basic CPU pipelines (fetch, decode, execute,
register hazards) but have not worked with Vortex or GPUs before.

It covers three things:

1. how a Vortex core gets an instruction from memory to an execution unit today
   (§1–§3);
2. what we changed: a small **out-of-order (OoO) issue window** per warp, whose
   size `VX_CFG_ISSUE_WINDOW_SIZE` can be set from 1 to 8 (§4);
3. what was built and how it was checked (§5).

Measured performance is in [README.md](README.md).

Source paths refer to `hw/rtl/core/` (the hardware, written in SystemVerilog)
and `sim/simx/` (SimX, a C++ timing model of the same hardware).

---

## 0. Background you need first

### 0.1 Vortex in one paragraph

Vortex is an open-source GPU built on the RISC-V instruction set. Each **core**
runs many **warps**. A warp is a group of threads (4 by default) that share one
program counter and execute the same instruction together, each on its own
data. This is called **SIMT** (single instruction, multiple threads). A
**thread mask** (`tmask`) records which threads of the warp are active, so
threads can follow different sides of an `if`. The default core has 4 warps of
4 threads.

A GPU hides slow operations, such as a load that misses in the cache, mainly by
**switching warps**. While warp 0 waits for its load, warps 1–3 issue
instructions. Inside a single warp, Vortex has always issued strictly in
program order. The window described here relaxes that.

### 0.2 Terms used throughout

| Term | Meaning |
|---|---|
| **Issue** | The moment an instruction is allowed to leave the waiting area and head for an execution unit. It has passed all hazard checks. |
| **Writeback** | The moment an instruction's result is written to the register file. |
| **FU** (functional unit) | An execution unit. Vortex has the ALU (integer, branches), FPU (floating point), LSU (load/store unit, i.e. memory), SFU (special function unit: CSR access, warp control, barriers), and optional extras like TCU (tensor core). `ex_type` in the code says which FU an instruction goes to. |
| **RAW** hazard | Read-after-write: an instruction reads a register an older instruction hasn't written yet. Example: `lw x5` then `add x6, x5, x2`. |
| **WAW** hazard | Write-after-write: two instructions write the same register, and the older write must not land last. |
| **WAR** hazard | Write-after-read: a younger instruction overwrites a register that an older instruction still needs to read. |
| **Scoreboard** | A bit per register meaning "an instruction in flight will write this register". Set at issue, cleared at writeback. An instruction can't issue if it touches a register whose bit is set. |
| **CSR** / **FCSR** | Control and status registers (RISC-V). The FCSR holds the floating-point rounding mode (`frm`) and exception flags (`fflags`). In the RTL these are tracked as `xregs` ("special registers"). |
| **Micro-op (uop)** | Some complex instructions (tensor and graphics ops) are split into a sequence of simpler micro-ops. The sequence must issue back-to-back. |
| **Flip-flop / flop / register** | A 1-bit storage element in hardware. Its value is computed during one clock cycle and becomes visible at the start of the next. |
| **Fmax** | Maximum clock frequency. It is set by the longest chain of logic that must settle within one cycle (the *critical path*). |
| **RTL** | The hardware description (SystemVerilog). `rtlsim` runs it in the Verilator simulator. |
| **SimX** | A faster C++ model that must match the RTL's timing closely (checked in CI by the `model_parity` gate). |
| **Speculation** | Executing instructions before knowing they should run (e.g. past a branch whose direction is not known yet). It needs a way to undo work, such as a reorder buffer (ROB). |

---

## 1. The front end: from fetch to the issue stage

```mermaid
flowchart LR
    SCHED["Warp scheduler<br/>(VX_scheduler)<br/>picks a warp to fetch for"]
    FETCH["Fetch<br/>(VX_fetch)<br/>reads instruction cache"]
    DEC["Decode<br/>(VX_decode)"]
    ISSUE["Issue stage<br/>(VX_issue)"]
    EXE["Execute<br/>(VX_execute)<br/>ALU / FPU / LSU / SFU ..."]
    COMMIT["Commit<br/>(VX_commit)<br/>writes results back"]

    SCHED --> FETCH --> DEC --> ISSUE --> EXE --> COMMIT
    DEC -. "ordinary instr: warp may fetch again" .-> SCHED
    EXE -. "branch / warp-control resolved:<br/>warp may fetch again" .-> SCHED
    ISSUE -. "a buffer slot freed:<br/>one more fetch allowed" .-> SCHED
    COMMIT -. "result written:<br/>register no longer busy" .-> ISSUE
```

Each cycle the **warp scheduler** picks one warp and fetches its next
instruction. Two rules here explain why the issue window can be kept simple.

### 1.1 Vortex never speculates

When the scheduler fetches for a warp, it marks the warp *stalled*
(`stalled_warps`, `VX_scheduler.sv:257`). It won't fetch for that warp again
until it's told it's safe:

- **Ordinary instruction** (add, load, ...): decode clears the stall right away
  (`decode_sched_if.unlock`), so the warp can fetch again almost immediately.
- **Control instruction** (branch, jump, thread-mask change, split/join for
  divergence, barrier, warp spawn, trap): the stall stays until the execute stage
  has worked out where the warp goes next.

As a result, **a warp never has an instruction in the pipeline that comes after
an unresolved branch.** Nothing ever has to be thrown away, so Vortex needs no
branch predictor, no reorder buffer and no rollback logic. The window relies on
this (§4.5).

### 1.2 Fetch is limited by buffer space

Decoded instructions wait in a small per-warp queue called the **instruction
buffer (ibuffer)**. The scheduler counts how many entries each warp's ibuffer
holds (`g_ibuf_cnt`, `VX_scheduler.sv:428`). The count goes up on each fetch
and down when the ibuffer releases an entry (`ibuf_pop`). If a warp's ibuffer
is full, the scheduler stops fetching for that warp. This is a standard
*credit* scheme: each free slot is one credit to fetch.

---

## 2. Inside the issue stage (today)

### 2.1 Overall structure

The issue stage is split into `ISSUE_WIDTH` independent **slices** (1 slice with
the default 4 warps). Each slice serves
`PER_ISSUE_WARPS = NUM_WARPS / ISSUE_WIDTH` warps, and can issue **one
instruction per cycle**, chosen from one of its warps. Inside a slice, a warp is
identified by its slice-local index `wis`.

```mermaid
flowchart LR
    DEC["from decode"] --> F0
    DEC --> F1
    DEC --> FN
    subgraph SLICE["One issue slice (VX_issue_slice)"]
        direction LR
        subgraph IB["Instruction buffers (VX_ibuffer)"]
            direction TB
            F0["warp 0 queue<br/>IBUF_SIZE entries"] --> U0["uop sequencer"]
            F1["warp 1 queue"] --> U1["uop sequencer"]
            FN["warp N queue"] --> UN["uop sequencer"]
        end
        subgraph SB["Scoreboard (VX_scoreboard)"]
            direction TB
            S0["warp 0 staging slot<br/>(1 instr + ready bit)"]
            S1["warp 1 staging slot"]
            SN["warp N staging slot"]
            ARB{{"warp arbiter (out_arb)<br/>picks 1 ready warp"}}
            OB["output buffer"]
            S0 --> ARB
            S1 --> ARB
            SN --> ARB
            ARB --> OB
        end
        subgraph OPD["Operand collection (VX_operands)"]
            direction TB
            OPC0["collector 0<br/>reads register file"]
            OPC1["collector k"]
            OARB{{"merge"}}
            OPC0 --> OARB
            OPC1 --> OARB
        end
        DISP["Dispatcher (VX_dispatcher)<br/>one queue per FU"]

        U0 --> S0
        U1 --> S1
        UN --> SN
        OB --> OPC0
        OB --> OPC1
        OARB --> DISP
    end
    DISP --> FU["execution units<br/>(ALU, FPU, LSU, SFU ...)"]
    DISP -. "FU accepted an instr<br/>(credit returned)" .-> SB
    WB["writeback from commit"] -.-> SB
    WB -.-> OPD
```

An instruction moves left to right:

1. It waits in its warp's **ibuffer** queue, a strict first-in-first-out queue
   (FIFO).
2. The **uop sequencer** passes ordinary instructions through and splits complex
   ones into micro-ops.
3. It sits in the warp's **staging slot** while its hazards are checked. **This
   one slot is the only instruction of that warp the issue logic can see.**
4. The **warp arbiter** chooses one warp whose staged instruction is ready. That
   instruction *issues*.
5. An **operand collector** reads its source registers from the register file.
   Each warp always uses the same collector (`wis % NUM_OPCS`), and a collector
   handles its instructions one at a time in arrival order.
6. The **dispatcher** puts it in the queue of the FU it needs.

### 2.2 What each part does

| Part | File | Job |
|---|---|---|
| ibuffer | `VX_ibuffer.sv` | Per-warp FIFO of `IBUF_SIZE` (default 4). Signals `ibuf_pop` to return a fetch credit (§1.2). |
| uop sequencer | `VX_uop_sequencer.sv` | Splits complex instructions into micro-ops. Marks the first micro-op `fu_lock` and the last `fu_unlock`; a normal instruction carries both. |
| staging slot | `VX_scoreboard.sv` (`g_stanging_bufs`) | 1-entry buffer per warp holding the next instruction to issue. |
| hazard check | `VX_scoreboard.sv` (`g_scoreboard`) | Per-warp bitmaps `inuse_regs` (normal registers) and `inuse_xregs` (special registers like FCSR). A bit is set when an instruction that writes the register issues and cleared at its writeback. Blocks RAW and WAW hazards against instructions already in flight. |
| FU credits | `VX_scoreboard.sv` (`g_fu_goingfull`) | Counts instructions issued but not yet accepted by each FU. Stops issue to an FU whose dispatcher queue would overflow; otherwise one jammed FU could block the shared path for all the others. |
| FU lock | `VX_scoreboard.sv` (`fu_locked`) | While one warp is issuing a micro-op sequence, only that warp may issue, so sequences from different warps don't interleave. |
| warp arbiter | `VX_scoreboard.sv` (`out_arb`) | Chooses among ready warps. It is "sticky": it keeps choosing the same warp while that warp stays ready (greedy-then-oldest, GTO, scheduling). |
| operand collectors | `VX_operands.sv`, `VX_opc_unit.sv` | Read source registers. The register file is split into banks, so reads can conflict and take extra cycles. |
| dispatcher | `VX_dispatcher.sv` | One queue (`DISPATCH_QSIZE`, default 4) per FU. Returns an FU credit when the FU takes an instruction. |

### 2.3 The readiness bit, and why it's computed a cycle early

This is the most timing-sensitive part of the issue stage, and the window design
has to keep it intact.

**Setup.** Each warp has one **staging slot** holding the next instruction to
issue. Behind it is the **ibuffer head**, the instruction that moves into
staging once the current one leaves. Each warp also has a 1-bit flip-flop,
`operands_ready_r`, meaning "the staged instruction has no hazards". At the
start of every cycle the warp arbiter reads these bits for all warps and grants
one of them.

Because `operands_ready_r` is a flip-flop, its value has to be computed during
the *previous* cycle. So in cycle *t* the logic must work out what the ready bit
should be in cycle *t+1*.

**The problem.** What is in staging at *t+1* depends on whether this warp wins
the arbiter at *t*:

| Arbiter result in cycle t | Staging at t+1 holds | What must be hazard-checked |
|---|---|---|
| Didn't win ("**hold**") | the same instruction | staged instruction vs. busy registers |
| Won ("**fire**") | the ibuffer head, which moves in | ibuffer head vs. busy registers, **plus** the destination register the departing instruction reserves this cycle |

The straightforward way to build this is a chain:

```
arbiter decides who fires  →  choose which instr to check  →  hazard check  →  flop
  (slow: looks at all warps)                               (slow: compares against
                                                            every register's busy bit)
```

That puts two slow pieces of logic back-to-back in one cycle. It would be the
longest path in this part of the design and would lower the chip's maximum clock
frequency (Fmax).

**The trick.** Do both hazard checks in parallel, *before* the arbiter has
decided. Then use the arbiter's answer only to pick between the two results:

```
                  ┌─ hazard check assuming "hold" ─┐
busy registers ───┤                                ├─► 2-input mux ─► operands_ready_r
                  └─ hazard check assuming "fire" ─┘        ▲
                                                            │
                                            arbiter: did this warp fire?
```

Now the arbiter and the hazard check run side by side, and only a tiny 2-input
multiplexer (mux) comes after the arbiter. In the code the two results are
`hold_ready` and `fire_ready`:

```verilog
wire operands_ready_n = staging_fire ? fire_ready : hold_ready;
```

**The `ibf_rsv` detail.** In the "fire" case, the departing instruction reserves
its destination register in that same cycle, so the reservation isn't in the
busy bitmap yet and the "fire" check can't see it there. The `ibf_rsv` signal
fills that gap. It checks directly whether the ibuffer head uses the register
the departing instruction is about to reserve (think `lw x5` followed by
`add x6, x5, x2`).

### 2.4 The cost of in-order issue

```
 warp w, in program order:   I0: lw   x5, 0(x1)    ← cache miss, ~100 cycles
                             I1: add  x6, x5, x2   ← needs x5 (RAW on I0)
                             I2: mul  x7, x3, x4   ← independent
                             I3: fadd f1, f2, f3   ← independent

 staging slot = I1   (blocked: x5 is busy)
 ibuffer      = I2, I3   ← ready to run, but nobody looks at them
```

Only the staging slot is checked, so I2 and I3 wait for the load even though
nothing stops them from running. Today the only way Vortex fills that time is by
switching to another warp. That works when several warps have independent work.
It doesn't work when few warps are active, right after a barrier, or when all
warps are waiting on memory at once.

### 2.5 Results already come back out of order

Issue is in order, but **writeback is not**. FUs have different latencies (an
add takes a few cycles, a divide or a cache miss many more), and the commit
stage writes results back in whatever order they finish. This is safe because
of the scoreboard and the in-order issue:

- **RAW:** a reader can't issue until its source register's busy bit clears,
  which happens at the producer's writeback.
- **WAW:** a second writer of the same register can't issue while the first is
  in flight, so at most one write per register is ever outstanding. Two writes
  to the same register can't cross.
- **WAR:** issue is in order and each warp's operand collector reads registers
  one instruction at a time, in issue order. By the time a younger writer can
  even start executing, every older reader has already read its operands.
- **No speculation (§1.1):** nothing in flight ever needs to be cancelled, so
  results don't have to be held back until it's certain they're wanted.

The window keeps the first, second and fourth of these as they are. The third
relied on in-order issue, so the window must handle WAR itself (§4.4).

---

## 3. The SimX model of the same pipeline

SimX (`sim/simx/core.cpp`) models the same pipeline in C++, closely enough that
CI checks the two agree on instruction counts and on cycle counts within 5%
(the `model_parity` gate). The pieces map like this:

| RTL | SimX |
|---|---|
| per-warp ibuffer FIFO | `ibuffers_[wid]` (a `TFifo` of `IBUF_SIZE`) |
| uop sequencer | `seq->get(trace)` |
| staging slot + ready bit | `ibuffer->peek()` (look at the queue head) + `staged_since_[wid]`, which reproduces the one-cycle delay of the ready flop |
| `inuse_regs` scoreboard | `Scoreboard::in_use()` / `reserve()` / `release()` in `scoreboard.cpp` |
| FU credits | `fu_credits_[iw][fu]` |
| FU lock | `issue_lock_owner_[iw]` |
| warp arbiter | `ibuffer_arbs_[iw]` (GTO) |

`Core::issue()` (around `core.cpp:555`) loops over the warps in a slice, looks
**only at the head** of each ibuffer, checks the scoreboard, lock and credits,
and lets the arbiter grant one warp.

---

## 4. The change: an issue window per warp

### 4.1 The idea

Replace each warp's 1-entry staging slot with a **window of W entries**, kept in
age order (slot 0 = oldest), where W = `VX_CFG_ISSUE_WINDOW_SIZE` and
1 ≤ W ≤ 8. Any entry whose hazards are clear may issue, not just the oldest. Each
cycle the window offers its **oldest ready** entry to the warp arbiter, which
still chooses among warps exactly as before.

This is out-of-order *issue* within a warp, with no speculation, no register
renaming and no reorder buffer. It is much smaller than the out-of-order engine
of a desktop CPU.

```toml
# VX_config.toml, [pipeline] section
VX_CFG_ISSUE_WINDOW_SIZE = 1   # 1 = original in-order behaviour, cycle for cycle
```

Choose a size for a run with
`CONFIGS="-DVX_CFG_ISSUE_WINDOW_SIZE=4"`; see AGENTS.md for how `CONFIGS` must
match between the app build and the simulator build.

### 4.2 New slice structure

```mermaid
flowchart LR
    subgraph IB["Instruction buffers (unchanged)"]
        F0["warp 0 queue"] --> U0["uop seq"]
        FN["warp N queue"] --> UN["uop seq"]
    end
    subgraph SB["Scoreboard"]
        subgraph W0["warp 0 issue window (VX_issue_window), W entries"]
            direction TB
            E0["slot 0 (oldest)"]
            E1["slot 1"]
            E2["..."]
            EW["slot W-1 (youngest)"]
            DEP["dependency bits:<br/>which older slots<br/>each slot must wait for"]
            PICK{{"pick oldest<br/>ready slot"}}
            E0 --> PICK
            E1 --> PICK
            E2 --> PICK
            EW --> PICK
            DEP -.-> PICK
        end
        WN["warp N issue window"]
        ARB{{"warp arbiter<br/>(unchanged)"}}
        PICK --> ARB
        WN --> ARB
    end
    U0 --> EW
    UN --> WN
    ARB --> OB["output buffer → operand collectors → dispatcher<br/>(unchanged)"]
```

Only the staging slot changes. The scheduler, fetch credits, ibuffer, uop
sequencer, warp arbiter, operand collectors, dispatcher and commit are untouched.

### 4.3 The example again, with W = 4

```
 window:  slot 0 = I1  add  x6,x5,x2   blocked (x5 busy, waiting on the load)
          slot 1 = I2  mul  x7,x3,x4   ready → issues in cycle t
          slot 2 = I3  fadd f1,f2,f3   ready → issues in cycle t+1
          slot 3 = (next instruction from the ibuffer)

 cycle:            t     t+1    ...   ~t+100
 in-order (W=1):   -     -            I1, then I2, then I3
 window (W=4):     I2    I3           I1
```

Even with a single active warp, the independent work now runs while the load is
outstanding.

### 4.4 When may slot j issue?

Slot j (0 = oldest) may issue only if every check below passes. "Older entry"
means a slot with a smaller index that is still waiting in the window.

```mermaid
flowchart TD
    A["slot j holds an instruction"] --> B{"Scoreboard clear?<br/>(no RAW/WAW against<br/>instructions already issued)"}
    B -- no --> X["wait"]
    B -- yes --> C{"Conflict with an older<br/>waiting entry?<br/>RAW, WAW, WAR,<br/>or FCSR overlap"}
    C -- yes --> X
    C -- no --> D{"j is a load/store and an<br/>older load/store is waiting?"}
    D -- yes --> X
    D -- no --> E{"j is serializing and not slot 0,<br/>or an older serializing<br/>entry is waiting?"}
    E -- yes --> X
    E -- no --> F{"FU credit and<br/>FU lock allow it?"}
    F -- no --> X
    F -- yes --> R["ready: candidate for<br/>oldest-ready pick"]
```

| Rule | Why it's needed |
|---|---|
| **Scoreboard check** (RAW/WAW against issued instructions) | Same as today. |
| **RAW against an older waiting entry** | The older instruction hasn't issued, so it hasn't marked its destination busy yet. The scoreboard alone can't see this dependency. |
| **WAW against an older waiting entry** | Otherwise the younger write could land first and then be overwritten by the older one, leaving the wrong final value. |
| **WAR against an older waiting entry** | **The hazard the window introduces.** With in-order issue, a reader always reads before a later writer runs (§2.5). Now a younger writer could issue, run and write back before an older, still-blocked reader has read the old value. |
| **FCSR overlap** | Floating-point instructions read the rounding mode and update exception flags. Two instructions conflict if one writes a field the other reads or writes; two reads of the same field are fine. |
| **Loads and stores stay in order** with respect to each other | Keeps memory ordering and fence behaviour exactly as before. Most of the benefit comes from ALU/FPU work slipping past a waiting load, which is still allowed. |
| **Serializing instructions** issue only from slot 0, and nothing younger passes them | Covers SFU instructions (CSR reads/writes, warp control, barriers), fences, and micro-op sequences. These have side effects or ordering requirements that are hard to reason about out of order. For example, reading the retired-instruction counter `minstret` must see program order. |
| **FU credits and FU lock** | Same as today. |

Things that **don't** need to change:

- **No reorder buffer or rollback.** Vortex never speculates (§1.1), so the
  window never holds an instruction that might have to be cancelled.
- **No register renaming.** WAR and WAW conflicts are handled by waiting. With a
  window of at most 8 entries that is cheap.
- **No change to commit.** Writeback was already out of order (§2.5).
- **No change to operand collection.** Once issued, a warp's instructions still
  reach its collector in issue order, so already-issued instructions are handled
  exactly as before.

### 4.5 How the RTL window is built (`VX_issue_window.sv`)

```
              new instruction (from uop sequencer)           slot k issues
                         │                                        ▲
                         ▼                                        │
   ┌────────┬────────┬────────┬────────┐   "collapsing queue":     │
   │ slot 0 │ slot 1 │ slot 2 │ slot 3 │   when slot k leaves,     │
   └───┬────┴───┬────┴───┬────┴───┬────┘   younger slots shift     │
       │        │        │        │        down by one             │
       ▼        ▼        ▼        ▼                                │
   per slot:  scoreboard clear?   dependency bits clear?           │
              load/store order OK?  serializing rule OK?           │
              FU credit OK?                                        │
       │        │        │        │                                │
       ▼        ▼        ▼        ▼                                │
   ready flop per slot ──► pick lowest-index ready slot ──► k ─────┘
                                     └──► offered to the warp arbiter
```

- **Age = position.** The queue closes up gaps when an entry leaves, so a lower
  index always means older. "Oldest ready" is then just "lowest-index ready
  slot", which is a simple priority encoder.
- **Dependencies are recorded on entry.** When an instruction enters, it's
  compared once against every older entry already in the window, and the result
  is stored as dependency bits ("slot j must wait for slot i"). Since at most one
  instruction enters per cycle, this costs only W comparisons per cycle, not W².
  When an older entry issues:
  - a **RAW or WAW** dependency on it is handed over to the scoreboard: the
    issued instruction has now marked its destination busy, so the younger entry
    waits for its writeback;
  - a **WAR** dependency on it simply clears: once issued, the older reader
    reaches the operand collector before any younger instruction, so it reads
    the old value in time.
- **The readiness trick still applies (§2.3).** Each slot's ready bit is a flop
  computed one cycle ahead. The slot that would fire next is chosen from those
  stored bits before the arbiter decides. So there are still only two possible
  futures per warp ("nothing fires" or "the chosen slot fires"), and the arbiter
  still only drives a 2-input mux. The arbiter is never chained to the full
  hazard check.
- **W = 1 generates the original code.** With `VX_CFG_ISSUE_WINDOW_SIZE = 1` the
  scoreboard instantiates the old staging slot unchanged, so the default
  configuration is cycle-identical to before and the existing performance and
  synthesis baselines don't move.
- **Cost.** Each extra slot stores a full decoded instruction for every warp, and
  that dominates the area. Per-warp buffering is IBUF_SIZE + W. Clock speed and
  area haven't been measured yet (§5.3).

### 4.6 How SimX models it

- Each cycle, instructions that have arrived in a warp's ibuffer move into an
  age-ordered per-warp queue. Its first W entries form the window.
- The oldest entry goes through exactly the checks it went through before. Only
  if it can't issue does `window_pick()` look for the oldest ready younger entry,
  using the rules of §4.4.
- `Scoreboard::window_hazard(older, younger)` implements the RAW/WAW/WAR/FCSR
  checks between two waiting entries, and `is_serializing()` classifies
  instructions.
- Buffer capacity and the scheduler's fetch credit grow to IBUF_SIZE + W − 1.
  SimX already counted the RTL's staging slot as part of the ibuffer, so this
  keeps the two models' buffering the same at every W.

**Known differences from the RTL.** Two timing details were settled differently
in the two models:

- In SimX a younger entry can issue in the cycle it arrives. In the RTL it waits
  for its ready flop, one cycle later.
- SimX lets a younger entry pass an oldest entry that is blocked only because its
  FU queue is full.

Cycle counts still agree within 1%, but the `issue_ooo` counters differ on some
apps. The models should be aligned (to the RTL's behaviour) before adding CI
parity cases at W > 1.

---

## 5. What was built and how it was checked

### 5.1 Files

| File | Change |
|---|---|
| `VX_config.toml` | Adds `VX_CFG_ISSUE_WINDOW_SIZE = 1` |
| `hw/rtl/core/VX_issue_window.sv` (new) | The per-warp window (§4.5) and an `issue_ooo` counter |
| `hw/rtl/core/VX_scoreboard.sv` | Checks 1 ≤ W ≤ 8. Uses the original staging slot at W=1 and the window at W>1 |
| `sim/simx/core.cpp`, `core.h` | Window selection, serializing check, buffer sizing, `issue_ooo` statistic |
| `sim/simx/scoreboard.{h,cpp}` | `window_hazard()` |
| `tests/regression/ooo_hazard/` (new) | Directed test for WAR, WAW, RAW chains, store→load ordering, fences, `minstret` ordering, FCSR ordering |

### 5.2 Verification done

| Check | Result |
|---|---|
| W=1 identical to the unmodified code | Instructions, cycles and every perf counter match exactly, on SimX and rtlsim, for 8 apps × 2 configs |
| Correctness at W = 2, 4, 6, 8 | 15 regression apps plus `ooo_hazard` pass on both SimX and rtlsim |
| The hazard test catches real bugs | Switching off the RAW, WAW, WAR, load/store-order or serializing rule (one at a time) makes `ooo_hazard` fail |
| SimX vs rtlsim agreement | Same instruction counts everywhere; cycles within 1% (except two gaps of ~4% already present in the baseline) |
| Hang detection | Each slot has a stall-timeout assertion in simulation |

**Performance:** about 1.5–2.8% average speedup, saturating around W = 2–4. sgemv
gains up to 12.6%. Full tables, data locations and a guide to reading the logs
are in [README.md](README.md).

### 5.3 Still to do

- Add `issue_ooo` to the standard runtime perf report. That needs a new counter
  in `VX_types.toml` and a change in `sw/runtime`. Today SimX prints it on its
  own line and the RTL prints it as a trace line.
- Align the two timing differences in §4.6, then add `model_parity` CI cases at
  W = 4 and 8.
- Measure clock speed and area at W = 1, 4, 8 with the synthesis gates.
- Look at the SimX trap-flush path (used only by the ray-tracing unit, off by
  default). At W > 1 it could re-run younger instructions that already issued.

---

## 6. Summary: what changes and what doesn't

| Component | Before | With the window |
|---|---|---|
| Scheduler, fetch, decode | Stall a warp on control instructions; credit-based fetch | Unchanged (credit count grows with W) |
| ibuffer and uop sequencer | Per-warp FIFO | Unchanged |
| Instructions visible to issue, per warp | 1 (staging slot) | W |
| Hazards checked | RAW/WAW against issued instructions | Also RAW/WAW/WAR/FCSR against older waiting entries |
| Memory ordering | Implied by in-order issue | Loads and stores stay in order among themselves |
| Serializing instructions | Implied by in-order issue | Issue only from slot 0; block younger entries |
| Warp arbiter, FU credits, FU lock | As is | Unchanged; fed by each warp's oldest-ready pick |
| Operand collection, dispatch, commit | As is | Unchanged |
| Speculation, reorder buffer, renaming | None | None |
