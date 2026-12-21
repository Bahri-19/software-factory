# Intent: Roaming usage notifications

## Problem
Roaming subscribers say they hear about their usage too late, and some say they get too many messages. The operator wants one clear rule for when a subscriber is notified about roaming spend against their cap.

## Users
- Subscriber: a mobile line that roams abroad, with a roaming cap.
- Marketing team: owns the notification wording and frequency.
- Factory: builds and tests this service.

## Outcome
A service that tracks a line's roaming total within a billing cycle and sends usage notifications at the agreed points. Each notification is recorded, so the team can see what was sent.

## Requirements
- **R1** (source: Q2): the default roaming cap is QAR 300.00 per line, and each line can have its own cap.
- **R2** (source: Q3): when a line's cycle total reaches 80% of its cap (QAR 240.00 of a QAR 300.00 cap), the service shall send 1 usage notification to the subscriber.
- **R3** (source: Q4): the service shall send at most 2 notifications per line per billing cycle.
- **R4** (source: Q5): to avoid message fatigue, the service shall never notify a subscriber before their cycle total reaches 90% of their cap (QAR 270.00 of a QAR 300.00 cap).
- **R5** (source: Q6): every notification is recorded with the line id, the cycle total in QAR with 2 decimals and the percent of cap, and GET /lines/{line_id}/notifications returns them in order.
- **R6** (source: Q7): the cycle total resets to 0.00 at the start of each billing cycle.

## Must not change
- Notifications are recorded append-only.
- Amounts are in QAR, rounded half-up to 2 decimals.

## Out of scope
- Real SMS delivery. A stub records the notification.
- Blocking charges. This service only notifies.
- Real subscriber data. Synthetic line ids only.
- Production deployment.

## Success measures
- Every requirement id (R1 to R6) has at least one passing acceptance test.
- The intent lint passes on this file.
- Marketing can read the notification log for any line.

## Assumptions
- A1: upstream rating sends amounts already in QAR.
- A2: the caller supplies the billing cycle start date with each event.
- A3: cycle boundaries follow Asia/Qatar local time.

## Open questions
- Owner: marketing team. Notification wording. Default if unanswered: "You have used {percent}% of your roaming cap." Non-blocking because the wording does not change any requirement.
