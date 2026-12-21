"""Pure view helpers and HTML rendering for the care console. No I/O, no ledger access."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from html import escape

from billshock.money import WARN_PCT, fmt

WARNING_TEXT = "Warning: 80% of the roaming cap reached"


def qar(amount: Decimal) -> str:
    """Money text: 'QAR ' followed by the amount with exactly 2 decimals."""
    return "QAR " + fmt(amount)


def percent_used(total: Decimal, cap: Decimal) -> str:
    """Cycle total as a percentage of cap, rounded half-up to 1 decimal, e.g. '33.3%'."""
    pct = (total * 100 / cap).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{pct}%"


def is_warned(total: Decimal, cap: Decimal) -> bool:
    """Warning rule on the unrounded total: total * 100 >= cap * WARN_PCT."""
    return total * 100 >= cap * WARN_PCT


def _usage_forms(line: str, cycle_start: str) -> str:
    hidden = (
        f'<input type="hidden" name="line" value="{line}">'
        f'<input type="hidden" name="cycle_start" value="{cycle_start}">'
    )
    return (
        f'<form id="usage-form" method="post" action="/console/usage">{hidden}'
        '<input id="amount-input" name="amount_qar" type="text">'
        '<button id="add-usage-button" type="submit">Add usage</button></form>'
        f'<form id="cap-form" method="post" action="/console/cap">{hidden}'
        '<input id="cap-input" name="cap_qar" type="text">'
        '<button id="set-cap-button" type="submit">Set cap</button></form>'
    )


def render_console(
    line: str,
    cycle_start: date,
    total: Decimal,
    cap: Decimal,
    *,
    rejected: str | None = None,
    error: str | None = None,
) -> str:
    """Full console page for one line and cycle."""
    line_e = escape(line, quote=True)
    start_e = escape(cycle_start.isoformat(), quote=True)
    parts = [
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">",
        "<title>Care console</title></head><body>",
        "<h1>Care console</h1>",
        f'<p>Line: <span id="line-id">{line_e}</span></p>',
        f'<p>Cycle total: <span id="cycle-total">{qar(total)}</span></p>',
        f'<p>Cap: <span id="cap">{qar(cap)}</span></p>',
        f'<p><span id="usage-summary">{qar(total)} of {qar(cap)}</span></p>',
        f'<p>Used: <span id="percent-used">{percent_used(total, cap)}</span></p>',
    ]
    if is_warned(total, cap):
        parts.append(f'<div id="warning-banner">{WARNING_TEXT}</div>')
    if rejected is not None:
        parts.append(f'<p id="rejected-message">{escape(rejected, quote=True)}</p>')
    if error is not None:
        parts.append(f'<p id="error-message">{escape(error, quote=True)}</p>')
    parts.append(_usage_forms(line_e, start_e))
    parts.append("</body></html>")
    return "".join(parts)


def render_error(message: str) -> str:
    """Error page with only a message element, used when the line or date is unusable."""
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        "<title>Care console</title></head><body>"
        "<h1>Care console</h1>"
        f'<p id="error-message">{escape(message, quote=True)}</p>'
        "</body></html>"
    )
