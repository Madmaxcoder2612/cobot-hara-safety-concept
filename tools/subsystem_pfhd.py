"""PFHd of one subsystem from category, MTTFd, DC and common cause measures.

SIMPLIFIED TEACHING MODEL. This is NOT the table in Annex K of ISO 13849-1 and
its numbers will not match that table digit for digit. The standard's table
comes from detailed Markov models; this file uses a few closed-form formulas so
that you can see how each parameter drives the result. For a real PL claim use
the standard itself or the free IFA tool SISTEMA. The model is unvalidated
until data/sistema_reference.csv contains SISTEMA results and the tests pass
against them (see docs/08-pfhd-model.md).

Quantities
----------
MTTFd   mean time to dangerous failure of a channel, in years
DC      diagnostic coverage, the share of dangerous failures that are detected
beta    share of failures that hit both channels at once (common cause)

Rules taken from the public descriptions of ISO 13849-1
-------------------------------------------------------
- MTTFd of parts in series:   1/MTTFd = sum(1/MTTFd_i)
- DCavg of parts in series:   sum(DC_i / MTTFd_i) / sum(1 / MTTFd_i)
- Two channels with different MTTFd are replaced by one symmetrical value:
      MTTFd = 2/3 * (MTTFd_1 + MTTFd_2 - 1 / (1/MTTFd_1 + 1/MTTFd_2))
- MTTFd of a channel counts for at most 100 years (Category 4 may count more
  in some editions; this model keeps 100 years for every category) and must
  be at least 3 years.
- Categories 2, 3 and 4 need a common cause failure score of at least 65.

Model for the PFHd (lambda = 1 / (8760 * MTTFd), T = mission time in hours)
--------------------------------------------------------------------------
Category B and 1   single channel, no diagnostics
                   PFHd = lambda
Category 2         single channel plus a test, undetected share fails
                   PFHd = (1 - DC) * lambda
Category 3 and 4   two channels, each undetected failure waits for the other
                   PFHd = beta * lambda + (1 - exp(-lambda_u * T))**2 / T
                   with lambda_u = (1 - beta) * (1 - DC) * lambda

Assumptions of the two-channel formula: detected failures lead to the safe
state before the second channel can fail, undetected failures are never
repaired during the mission time (20 years), and both channels are equal.

Usage:
    python tools/subsystem_pfhd.py --category 3 --mttfd 100 --dc 0.9 --ccf-score 70
    python tools/subsystem_pfhd.py --category 3 --components 150:0.9,200:0.6 --ccf-score 70
    python tools/subsystem_pfhd.py --category B --mttfd 30
"""

import argparse
import math
import sys

from achieved_pl import pl_from_pfhd

HOURS_PER_YEAR = 8760
MISSION_YEARS = 20
MTTFD_CAP_YEARS = 100
MTTFD_MIN_YEARS = 3
BETA_DEFAULT = 0.02
CCF_MIN_SCORE = 65
CATEGORIES = ("B", "1", "2", "3", "4")
TWO_CHANNEL = ("3", "4")


def series_mttfd(values):
    """MTTFd of parts in series, in years."""
    values = list(values)
    if not values:
        raise ValueError("at least one MTTFd is needed")
    if any(v <= 0 for v in values):
        raise ValueError("MTTFd must be positive")
    return 1.0 / sum(1.0 / v for v in values)


def dc_average(components):
    """DCavg of parts in series. components: iterable of (mttfd_years, dc)."""
    components = list(components)
    if not components:
        raise ValueError("at least one component is needed")
    for mttfd, dc in components:
        if mttfd <= 0:
            raise ValueError("MTTFd must be positive")
        _check_dc(dc)
    weights = [1.0 / mttfd for mttfd, _ in components]
    return sum(w * dc for w, (_, dc) in zip(weights, components)) / sum(weights)


def symmetrise(mttfd_1, mttfd_2):
    """One MTTFd that replaces two channels with different values."""
    if mttfd_1 <= 0 or mttfd_2 <= 0:
        raise ValueError("MTTFd must be positive")
    return 2.0 / 3.0 * (mttfd_1 + mttfd_2 - 1.0 / (1.0 / mttfd_1 + 1.0 / mttfd_2))


def channel_mttfd(mttfd_years):
    """MTTFd as it counts in the calculation: at least 3 years, at most 100."""
    if mttfd_years < MTTFD_MIN_YEARS:
        raise ValueError(f"MTTFd of a channel must be at least {MTTFD_MIN_YEARS} years")
    return min(mttfd_years, MTTFD_CAP_YEARS)


def mttfd_class(mttfd_years):
    """low (3 to below 10 years), medium (10 to below 30), high (30 to 100)."""
    years = round(channel_mttfd(mttfd_years), 9)  # rounding keeps 29.999999999 from falling below a limit
    if years < 10:
        return "low"
    if years < 30:
        return "medium"
    return "high"


def dc_class(dc):
    """none (below 60 %), low (60 to below 90), medium (90 to below 99), high (99 and above)."""
    _check_dc(dc)
    dc = round(dc, 9)  # a weighted average such as 0.8999999999 must still count as 90 %
    if dc < 0.60:
        return "none"
    if dc < 0.90:
        return "low"
    if dc < 0.99:
        return "medium"
    return "high"


def pfhd(category, mttfd_years, dc, ccf_score=None, beta=BETA_DEFAULT,
         mission_years=MISSION_YEARS):
    """PFHd in 1/h of a subsystem with equal channels, from the simplified model."""
    category = str(category).upper()
    if category not in CATEGORIES:
        raise ValueError(f"unknown category {category!r}, expected one of B, 1, 2, 3, 4")
    _check_dc(dc)
    if not 0 <= beta < 1:
        raise ValueError("beta must be at least 0 and below 1")
    if mission_years <= 0:
        raise ValueError("mission time must be positive")
    years = channel_mttfd(mttfd_years)
    if category in ("2", "3", "4"):
        if ccf_score is None:
            raise ValueError(f"category {category} needs a common cause failure score")
        if ccf_score < CCF_MIN_SCORE:
            raise ValueError(
                f"CCF score {ccf_score} is below {CCF_MIN_SCORE}: the category requirement is not met")

    lam = 1.0 / (HOURS_PER_YEAR * years)
    if category in ("B", "1"):
        return lam
    if category == "2":
        return (1.0 - dc) * lam
    mission_hours = mission_years * HOURS_PER_YEAR
    lam_u = (1.0 - beta) * (1.0 - dc) * lam
    both_failed = -math.expm1(-lam_u * mission_hours)
    return beta * lam + both_failed**2 / mission_hours


def analyse(category, channel_a, channel_b=None, ccf_score=None, beta=BETA_DEFAULT):
    """Full chain from component lists to PFHd.

    channel_a, channel_b: lists of (mttfd_years, dc) for the parts of one channel.
    Without channel_b both channels are taken as equal.
    """
    category = str(category).upper()
    mttfd_a = series_mttfd(m for m, _ in channel_a)
    dc_a = dc_average(channel_a)
    if channel_b is None or category not in TWO_CHANNEL:
        mttfd, dc = mttfd_a, dc_a
    else:
        mttfd_b = series_mttfd(m for m, _ in channel_b)
        dc_b = dc_average(channel_b)
        mttfd = symmetrise(mttfd_a, mttfd_b)
        dc = (dc_a + dc_b) / 2.0
    value = pfhd(category, mttfd, dc, ccf_score, beta)
    return {
        "category": category,
        "mttfd": channel_mttfd(mttfd),
        "mttfd_class": mttfd_class(mttfd),
        "dc": dc,
        "dc_class": dc_class(dc),
        "pfhd": value,
        "pl": pl_from_pfhd(value),
    }


def _check_dc(dc):
    if not 0 <= dc < 1:
        raise ValueError("DC must be at least 0 and below 1 (for example 0.9 for 90 %)")


def _parse_components(text):
    parts = []
    for item in text.split(","):
        mttfd, _, dc = item.partition(":")
        if not dc:
            raise ValueError(f"component {item!r} must look like MTTFD:DC, for example 150:0.9")
        parts.append((float(mttfd), float(dc)))
    return parts


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="PFHd of a subsystem (simplified teaching model, not ISO 13849-1 Annex K).")
    parser.add_argument("--category", required=True, help="B, 1, 2, 3 or 4")
    parser.add_argument("--mttfd", type=float, help="channel MTTFd in years")
    parser.add_argument("--dc", type=float, default=0.0, help="DCavg as a fraction, e.g. 0.9")
    parser.add_argument("--components", help="parts of one channel as MTTFD:DC,MTTFD:DC,...")
    parser.add_argument("--components-b", help="parts of the second channel, if it differs")
    parser.add_argument("--ccf-score", type=float, help="common cause failure score (65 or more)")
    parser.add_argument("--beta", type=float, default=BETA_DEFAULT,
                        help=f"common cause fraction, default {BETA_DEFAULT}")
    args = parser.parse_args(argv)

    try:
        if args.components:
            channel_a = _parse_components(args.components)
        elif args.mttfd is not None:
            channel_a = [(args.mttfd, args.dc)]
        else:
            raise ValueError("give either --mttfd or --components")
        channel_b = _parse_components(args.components_b) if args.components_b else None
        result = analyse(args.category, channel_a, channel_b, args.ccf_score, args.beta)
    except ValueError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    print("SIMPLIFIED TEACHING MODEL, not the ISO 13849-1 Annex K table")
    print(f"category {result['category']}, channel MTTFd {result['mttfd']:.0f} years "
          f"({result['mttfd_class']}), DCavg {result['dc'] * 100:.0f} % ({result['dc_class']})")
    print(f"PFHd = {result['pfhd']:.3g} 1/h")
    print(f"PL from the PFHd band alone: {result['pl'] if result['pl'] else 'none'} "
          "(category and DC rules of the standard are not checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
