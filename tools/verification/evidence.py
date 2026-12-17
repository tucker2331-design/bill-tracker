"""
Evidence-aware ratios for every gate that judges a rate.

WHY THIS EXISTS (2026-12-17, audit #172). A gate that computes `part / whole if whole else 0.0` cannot tell
"nothing to judge" from "everything failed". On 2026-12-15 Virginia rolled over to a new session whose calendar
held 0 history rows; the accuracy sentinel's router check divided 0 by 0, printed "0.0% -- CRITICAL: possible LIS
schema break", and held the days-clean incident open for days while every published value was correct. The mirror
image sits in the vote reconciliation: `drift / checkable if checkable else 0.0` reports 0% drift -- a PASS -- on
a day where nothing could be checked, banking a day we could not verify.

Both are the same flaw: a ratio's missing denominator collapsed into a number that is also a legitimate result
(pre-push #15, sentinel-value collision). So a ratio here is never a bare float. It is a verdict with three
states, and the third one -- INSUFFICIENT -- must be handled by the caller on purpose:

    PASS          enough evidence, and the rate is on the right side of the limit
    BREACH        enough evidence, and the rate is on the wrong side
    INSUFFICIENT  too few observations to tell a healthy system from a broken one

How few is "too few" is not a guess: `min_sample()` derives it from the measured healthy rate and the limit, as the
smallest sample where a HEALTHY system would breach the limit by chance less often than `alpha`. A gate whose
sample is below that cannot be judged -- reporting PASS would bank an unchecked day, reporting BREACH would raise a
false alarm. The caller says which way INSUFFICIENT falls and why (usually: it is acceptable only when another,
volume-independent invariant proves the denominator itself is honest).

`tools/verification/test_evidence.py` pins the math, and `test_no_raw_ratio_gates` fails CI if a gating module
writes the raw `x / y if y else 0` form again.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import ceil, exp, lgamma, log, log1p

PASS, BREACH, INSUFFICIENT = "PASS", "BREACH", "INSUFFICIENT"


def _log_pmf(n: int, k: int, p: float) -> float:
    """log P(X = k), X ~ Binomial(n, p). Log space: `comb(n, k)` as a float overflows past ~1e308 (n in the low
    thousands), which crashed the drift guard at its documented 0.5% limit (Codex + Gemini on #304)."""
    return lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1) + k * log(p) + (n - k) * log1p(-p)


def _tail(n: int, k0: int, p: float, upper: bool) -> float:
    """P(X >= k0) when `upper`, else P(X <= k0). Walks outward from k0 only as far as the terms still matter
    (past the mode and 40 e-folds below the largest term), so each call is short and nothing overflows."""
    if upper:
        if k0 <= 0:
            return 1.0
        if k0 > n:
            return 0.0
        ks = range(k0, n + 1)
    else:
        if k0 < 0:
            return 0.0
        if k0 >= n:
            return 1.0
        ks = range(k0, -1, -1)
    mode = (n + 1) * p
    logs = []
    top = float("-inf")
    for k in ks:
        lp = _log_pmf(n, k, p)
        logs.append(lp)
        top = max(top, lp)
        past_mode = k > mode if upper else k < mode
        if past_mode and lp < top - 40:
            break
    return min(1.0, sum(exp(x - top) for x in logs) * exp(top))


def _p_healthy_breaches(n: int, p: float, limit: float, higher_is_better: bool) -> float:
    """P(a healthy system with true rate p lands on the wrong side of `limit` in a sample of n). Exact binomial."""
    if higher_is_better:
        need = ceil(limit * n - 1e-12)                       # at least this many successes to pass
        return _tail(n, need - 1, p, upper=False)            # P(successes <= need-1)
    allowed = int(limit * n + 1e-12)                          # at most this many "bad" events to pass
    return _tail(n, allowed + 1, p, upper=True)              # P(bad >= allowed+1)


def _p_as_extreme(part: int, whole: int, p: float, higher_is_better: bool) -> float:
    """One-sided exact p-value: P(a healthy system with rate p does this badly or worse in `whole` trials)."""
    if higher_is_better:   # bad = few successes
        return _tail(whole, part, p, upper=False)
    return _tail(whole, part, p, upper=True)


@lru_cache(maxsize=64)
def min_sample(healthy_rate: float, limit: float, *, higher_is_better: bool = True,
               alpha: float = 1e-3, cap: int = 100_000) -> int:
    """Smallest n from which a system at `healthy_rate` breaches `limit` by chance with probability < alpha,
    for n and every size up to 20 above it (the exact binomial is not monotone in n, so one lucky n is not enough).

    Raises ValueError when the healthy rate is not on the passing side of the limit -- then no sample size helps,
    and the limit itself is wrong (pre-push #14, threshold calibration)."""
    if not (0.0 < healthy_rate < 1.0 and 0.0 <= limit <= 1.0):
        raise ValueError(f"rates must be in (0,1): healthy={healthy_rate} limit={limit}")
    if (healthy_rate <= limit) if higher_is_better else (healthy_rate >= limit):
        raise ValueError(f"healthy rate {healthy_rate} is not on the passing side of limit {limit}")
    ok_run = 0                       # consecutive sizes, ending at m, that a healthy system passes
    for m in range(1, cap + 21):
        ok_run = ok_run + 1 if _p_healthy_breaches(m, healthy_rate, limit, higher_is_better) < alpha else 0
        if ok_run == 21:
            return m - 20
    raise ValueError(f"no sample size up to {cap} separates {healthy_rate} from {limit} at alpha={alpha}")


@dataclass(frozen=True)
class Ratio:
    """A judged rate. `value` is None exactly when there is no denominator -- never 0.0, never 1.0."""
    part: int
    whole: int
    value: float | None
    verdict: str           # PASS | BREACH | INSUFFICIENT
    needed: int            # observations required before the rate can be judged

    def describe(self, pct: bool = True) -> str:
        if self.value is None or self.verdict == INSUFFICIENT:
            return f"not enough to judge ({self.part} of {self.whole}; needs {self.needed}+)"
        shown = f"{self.value:.1%}" if pct else f"{self.value:.4f}"
        return f"{shown} ({self.part} of {self.whole})"


def judge(part: int, whole: int, *, limit: float, healthy_rate: float, higher_is_better: bool = True,
          alpha: float = 1e-3) -> Ratio:
    """Judge part/whole against `limit`. INSUFFICIENT below the derived minimum sample; never a fake 0% or 100%."""
    if part < 0 or whole < 0 or part > whole:
        raise ValueError(f"impossible counts: {part} of {whole}")
    needed = min_sample(healthy_rate, limit, higher_is_better=higher_is_better, alpha=alpha)
    value = (part / whole) if whole else None
    if whole < needed:
        # Small, but possibly decisive: a healthy system producing a result this extreme is itself evidence. 0 of 12
        # routed is impossible for a router that routes 90% -- that is a BREACH at any size. Otherwise: not enough.
        if whole and _p_as_extreme(part, whole, healthy_rate, higher_is_better) < alpha:
            return Ratio(part, whole, value, BREACH, needed)
        return Ratio(part, whole, value, INSUFFICIENT, needed)
    ok = (value >= limit) if higher_is_better else (value <= limit)
    return Ratio(part, whole, value, PASS if ok else BREACH, needed)
