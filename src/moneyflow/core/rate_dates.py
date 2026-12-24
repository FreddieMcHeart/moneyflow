"""The days that need a USD rate before the arithmetic stage can convert."""

from datetime import date

from moneyflow.core.build import entries_before
from moneyflow.core.model import Inputs
from moneyflow.core.stages.arithmetic import arithmetic, lacks_rate


def needed_dates(inputs: Inputs) -> tuple[date, ...]:
    """The days, sorted, with a USD row the arithmetic stage would refuse for want of a rate."""
    return tuple(sorted({e.date for e in entries_before(arithmetic, inputs) if lacks_rate(e, inputs.fx_rates)}))
