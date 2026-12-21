Verdict: approve

## Findings
- R1: the plan quantizes the 80% threshold half-up (cap 333.33 gives 266.66, but the true 80% is 266.664). A total of 266.66 would warn before it reaches 80%. Round the threshold up (ROUND_CEILING), or compare `total * 100 >= cap * 80`. This does not affect the default-cap tests (240.00).
- R1: no listed test covers the threshold on a non-default cap (specs Q5). Only the default cap is tested, so the "use the line's own cap" risk has no check.
- R4: the architecture says the 409 body is the only record of a rejection, but the intent names a decision log read by the billing team. The plan matches the specs contract, but the gap stays open for the requester.
- R3: a cap lowered below the current cycle total (specs Q3) is not covered. Every later event is rejected, which is consistent with R3, but the plan does not say so.
- R6: the plan returns 422 for a malformed `cycle_start`. The specs contract does not mention it, but it is harmless and consistent with the architecture.
- R2: the plan covers the done-when check and the API contract. No gaps.
- R5: the plan covers the done-when check, including the cap returned as "250.50". No gaps.
- R7: the plan covers the done-when check. The 422 for cap <= 0 is outside the specs but is flagged as an open question.
