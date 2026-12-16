import math
from decimal import Decimal, InvalidOperation
from typing import Annotated, Optional

from pydantic import BaseModel, BeforeValidator, Field


def _parse_decimal(value):
    """Parse numeric values into finite Decimals without binary float drift."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid numeric value")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite Decimal is not allowed")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite float is not allowed")
        return Decimal(str(value))
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            d = Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid numeric value: {value!r}") from exc
        if not d.is_finite():
            raise ValueError("Non-finite number is not allowed")
        return d
    raise ValueError(f"Unsupported numeric type: {type(value).__name__}")


DecimalField = Annotated[Optional[Decimal], BeforeValidator(_parse_decimal)]


class LineItem(BaseModel):
    name: Optional[str] = None
    hsn: Optional[str] = None
    quantity: DecimalField = None
    rate: DecimalField = None
    discount: DecimalField = None
    amount: DecimalField = None  # printed line amount (taxable, after line discount), if shown


class Tax(BaseModel):
    cgst: DecimalField = None
    sgst: DecimalField = None
    igst: DecimalField = None
    cess: DecimalField = None


class ExtractedInvoice(BaseModel):
    seller_name: Optional[str] = None
    seller_gstin: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_gstin: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None  # YYYY-MM-DD
    place_of_supply: Optional[str] = None
    line_items: list[LineItem] = Field(default_factory=list)
    discount: DecimalField = None  # invoice-level discount amount in rupees
    freight: DecimalField = None  # freight / shipping / delivery / packing charges
    other_charges: DecimalField = None  # other additional charges (insurance, handling, TCS, etc.)
    taxable_value: DecimalField = None
    tax: Tax = Field(default_factory=Tax)
    round_off: DecimalField = None
    total: DecimalField = None
