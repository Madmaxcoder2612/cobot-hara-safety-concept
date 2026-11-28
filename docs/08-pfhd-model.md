# 8. Where the PFHd comes from

[Achieved PL](07-achieved-pl.md) added up the failure rates of the parts of a safety function, but took each subsystem's PFHd as a given number. This document shows where such a number comes from: the **category** (structure) of the subsystem, the **MTTFd** of its parts, the **diagnostic coverage** (DC), and the measures against **common cause failures** (CCF).

> **Simplified teaching model.** The calculation here is **not** the table in Annex K of ISO 13849-1, and its numbers will not match that table digit for digit. It uses a few closed-form formulas so that you can see what each parameter does. It is **unvalidated** until it has been compared with the free IFA tool SISTEMA. See [Validate it with SISTEMA](#validate-it-with-sistema).

## The four inputs

| Input | Meaning | Rule used |
|---|---|---|
| **Category** | Structure: B and 1 single channel, 2 single channel with a test, 3 and 4 two channels | Decides which formula applies |
| **MTTFd** | Mean time to dangerous failure of a channel, in years | Parts in series: `1/MTTFd = sum(1/MTTFd_i)`. Counts for at least 3 and at most 100 years |
| **DC** | Share of dangerous failures that are detected | Parts in series: average weighted by `1/MTTFd_i`, so the part that fails more often counts more |
| **CCF score** | How well both channels are protected against one cause hitting both | At least 65 for categories 2, 3 and 4. The model then assumes a common cause fraction **beta = 2 %** |

Two channels with different MTTFd are replaced by one symmetrical value: `2/3 × (M1 + M2 − 1 / (1/M1 + 1/M2))`.

The classes of the standard are also reported: MTTFd low (3 to below 10 years), medium (10 to below 30), high (30 to 100); DC none (below 60 %), low (60 to below 90), medium (90 to below 99), high (99 % and above).

## The model

With `λ = 1 / (8760 × MTTFd)` as the dangerous failure rate per hour and `T` as the mission time (20 years):

| Category | Idea | PFHd |
|---|---|---|
| B, 1 | One channel, nothing is detected | `λ` |
| 2 | One channel, a test catches the detected share | `(1 − DC) × λ` |
| 3, 4 | Two channels: a failure that nobody detects waits for the other channel to fail too, and a common cause hits both at once | `β × λ + (1 − e^(−λu × T))² / T`, with `λu = (1 − β)(1 − DC) λ` |

The two-channel formula has two parts. The first, `β × λ`, is the **common cause floor**: it does not shrink with better diagnostics. The second is the chance that both channels have failed undetected during the mission time. It shrinks quickly as DC rises, which is why diagnostics matter so much.

**Anchor value.** Category B at 30 years gives `1 / (30 × 8760) = 3.8e-6` per hour, the value usually quoted for it. A test checks this.

**Assumptions of the model** (A-9 in the [item definition](01-item-definition.md)):

- Detected failures lead to the safe state before the second channel can fail.
- Undetected failures are never repaired during the 20 year mission time.
- Both channels are equal, or have been symmetrised.
- Beta is 2 % and every category counts MTTFd up to 100 years. Some editions of the standard allow more for category 4. I did not confirm this for the current edition, so the model stays on the safe side.

The code is [tools/subsystem_pfhd.py](../tools/subsystem_pfhd.py).

## What the numbers teach

The full grid is in [figures/pfhd-table.md](figures/pfhd-table.md).

1. **Diagnostics are worth more than a better component.** For category 3 with MTTFd 30 years, going from DC 0 % to DC 90 % lowers the PFHd about 14 times (1.39e-6 to 9.89e-8). Going from 30 to 100 years at DC 0 % lowers it by a factor of 7.
2. **Common cause sets a floor.** At high MTTFd and high DC the result is almost only `β × λ`. More diagnostics barely help; better separation between the channels (a lower beta) does.
3. **A second channel is not enough without diagnostics.** Category 3 with DC 0 % and MTTFd 10 years (4.44e-6) is only about 2.5 times better than a single channel (1.14e-5), because undetected failures pile up over 20 years.
4. **The PFHd alone is not the PL.** The table shows category 2 at DC 99 % and MTTFd 100 years reaching the PL e band. The standard limits category 2 to PL d, because a single channel with a test cannot be that safe structurally. The model does not enforce this, and neither does the PFHd band alone. Always check the structure rules of the standard.

## Worked example: safely limited speed (SF-03)

[Achieved PL](07-achieved-pl.md) used three invented PFHd values for SF-03 (6.5e-7 in total). Here the same three subsystems are calculated from invented component data. Each subsystem is category 3 with CCF score 70.

| Subsystem | Channel parts (MTTFd years : DC) | Command |
|---|---|---|
| Joint encoders | 150 : 0.90 | `python tools/subsystem_pfhd.py --category 3 --components 150:0.9 --ccf-score 70` |
| Safety controller | 120 : 0.99 | `python tools/subsystem_pfhd.py --category 3 --components 120:0.99 --ccf-score 70` |
| Drive safety function | 80 : 0.90 | `python tools/subsystem_pfhd.py --category 3 --components 80:0.9 --ccf-score 70` |

| Subsystem | PFHd |
|---|---|
| Joint encoders | 2.5e-8 |
| Safety controller | 2.29e-8 |
| Drive safety function | 3.19e-8 |
| **Total** | **7.98e-8** |

```bash
python tools/achieved_pl.py 2.5e-8 2.29e-8 3.19e-8 --target d
```

```text
subsystems: 3, total PFHd = 7.98e-08 1/h
achieved PL (from PFHd alone): e
target PL d: met
```

The target of PL d is met, and the total could grow about 12 times before PL d is lost. The total is also about 8 times lower than the invented numbers in document 7. Two readings are possible: those numbers were pessimistic, or this model is optimistic. **I cannot tell which without a comparison with SISTEMA**, and the component values here are invented too. So treat the example as a demonstration of the method, not as a result.

## Validate it with SISTEMA

SISTEMA is the free calculation tool of the German IFA (DGUV) for ISO 13849-1. It is the reference this model should be checked against.

1. Download and install SISTEMA from the IFA website. Read its licence terms yourself.
2. For 4 to 6 corner cases, enter the same inputs as the model (for example category 3 with MTTFd 10, 30 and 100 years, and DC 0.6, 0.9 and 0.99) and note the PFHd that SISTEMA reports.
3. Add one row per case to [data/sistema_reference.csv](../data/sistema_reference.csv): `category, mttfd_years, dc, ccf_score, sistema_pfhd, note`.
4. Run the tests. [tests/test_subsystem_pfhd.py](../tests/test_subsystem_pfhd.py) then checks that the model is within a factor of 2 of every row. Until the file has rows, that test is skipped.

If a row fails, that is a finding, not a bug in your data. It tells you where the simplified model differs most from the standard. Write that down in this document. Being able to say "I validated my model against SISTEMA and here is where it deviates" is a strong story in an interview.

## Limitations

- **Not Annex K.** The numbers come from simplified formulas, not from the tables of the standard.
- **Unvalidated.** No SISTEMA result is in the repository yet.
- **Assumptions, not measurements.** Beta of 2 %, 20 years of mission time, equal channels, perfect repair behaviour after detection.
- **Category and DC rules not enforced.** The model reports the PL band of the PFHd. It does not apply the structure limits of the standard, such as the PL ceiling of category 2.
- **Systematic faults are out of scope.** Software and design errors are not covered by any PFHd. A real PL claim needs separate measures for them.
- **Invented component data.** The worked example does not describe a real encoder, controller or drive.
