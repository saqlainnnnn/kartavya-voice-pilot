"""Money is integer paise everywhere; rupees exist only at the display and tool edges (D11)."""

from decimal import Decimal, InvalidOperation

PAISE_PER_RUPEE = 100


class Money:
    @staticmethod
    def from_rupees(rupees: str | float | Decimal) -> int:
        """Exact conversion. More than 2 decimal places is refused, never rounded."""
        if isinstance(rupees, bool):
            raise ValueError("not an amount")  # noqa: TRY004 - one error type for callers
        try:
            # Floats go through their shortest repr, so 4523.5 means exactly 4523.50.
            amount = Decimal(str(rupees)) if isinstance(rupees, float) else Decimal(rupees)
        except InvalidOperation:
            raise ValueError(f"not an amount: {rupees!r}") from None
        if not amount.is_finite():
            raise ValueError(f"not an amount: {rupees!r}")
        paise = amount * PAISE_PER_RUPEE
        if paise != paise.to_integral_value():
            raise ValueError(f"more than 2 decimal places: {rupees!r}")
        return int(paise)

    @staticmethod
    def to_rupees(paise: int) -> Decimal:
        return Decimal(paise) / PAISE_PER_RUPEE

    @staticmethod
    def json_rupees(paise: int) -> int | float:
        """What the agent sees: 4523.5, or 9047 when whole."""
        rupees, rem = divmod(paise, PAISE_PER_RUPEE)
        return rupees if rem == 0 else float(Money.to_rupees(paise))

    @staticmethod
    def display(paise: int) -> str:
        """₹1,23,456 or ₹4,523.50: Indian digit grouping, paise shown only when non-zero."""
        sign = "-" if paise < 0 else ""
        rupees, rem = divmod(abs(paise), PAISE_PER_RUPEE)
        digits = str(rupees)
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        grouped = ",".join([*groups, tail])
        return f"{sign}₹{grouped}" + (f".{rem:02d}" if rem else "")
