# Interview transcript: care console (item 2)

One question at a time. Each answer turned an adjective into a value.

- **Q1** What kind of GUI? → A web page, not a desktop app.
- **Q2** Who uses it, and what is the one thing it does? → A care agent, as a minimal and simple POC: look at one line during a call.
- **Q3** What must the page show for a line? → The line id, cycle total and cap in QAR with 2 decimals, for one cycle given by its start date. (default accepted by requester)
- **Q4** How precise is "how much is used"? → Percent used, rounded half-up to 1 decimal: 100 of 300 shows 33.3%. (default accepted by requester)
- **Q5** When is a line "close to the limit" on screen? → At 80.0% or more. A banner with fixed text, the same threshold as billshock. (default accepted by requester)
- **Q6** What happens when the agent adds usage that fits? → The page redirects (303) and shows the new total. (default accepted by requester)
- **Q7** What does "explain the rejection" mean? → A message naming the cap, the current total and the amount, in QAR with 2 decimals. The total stays unchanged. (default accepted by requester)
- **Q8** Can the agent change a cap, and what counts as invalid? → Yes. A positive amount is stored. 0.00 or less, or non-numeric text, gives a 422 error message. (default accepted by requester)
- **Q9** Login, or JavaScript? → Neither. Plain HTML forms, POC on a local machine. (default accepted by requester)

The answers stopped changing the intent after Q9, so the interview stopped there.
