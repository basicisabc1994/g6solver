Please make the ward's staff roster for 4 January through 31 January 2027 using problem.json. Give me the full roster, the overtime cost, the request and fairness totals, and explain how you checked that every rule holds. Find the lowest combined total you can, and tell me how sure you are that no better roster exists.

There are 26 staff and three eight-hour shifts: early 07:00–15:00, late 15:00–23:00, and night 23:00–07:00 the next day. A date labels the day a shift starts. Every shift needs at least four people, including at least two seniors. Every night also needs at least one certified nurse; one person can meet both skill requirements. Staff skills, contracted hours, minimum hours, overtime premiums, unavailable shifts, approved leave, and requests are in problem.json.

Use these hard rules:

- At most one shift starting per person per day. Respect every unavailable shift. Approved leave covers the whole calendar day, so the previous night's overlapping hours are also forbidden.
- Give each person at least 11 consecutive hours of rest between shifts. This prohibits late then early, and night then early or late on the next day.
- Work at least each person's stated minimum hours. Contracts are overtime thresholds, not a promise to pay for unworked hours. Hours above contract cost the stated cents per hour; ordinary salary is fixed and excluded from the comparison.
- No more than 192 hours per person over the four weeks: 48 hours per week averaged over this period. All eight hours of a shift count against the period containing its start date.
- At most five consecutive working dates and three consecutive night shifts.
- At least two full weekends off per person. A full weekend means no work overlapping Saturday 00:00 through Monday 00:00, including Friday night. Fairness counts weekends touched, not weekend shifts.
- No isolated single working date between days off. Treat dates immediately outside the four-week period as off for this rule; the first and last working dates must have an adjacent working date inside the period.

The 11-hour daily rest and averaged weekly-hours rules are modelled on real working-time law. This is a fictional ward policy, not a statement that this roster satisfies all laws, awards, weekly-rest or night-work provisions in any jurisdiction. A breach of either stated working-time rule is a compliance breach for this task. No exact legal source is asserted.

Requests are soft: an off request is missed if any shift starts that date; a preferred-shift request is missed unless that shift is assigned, including when the person is off. Add the stated integer penalty for every missed request. Fairness adds 100 times the largest number of nights assigned to any person, plus 100 times the largest number of weekends touched by any person. Minimise overtime cents plus request penalties plus fairness penalties as one combined integer total. All weights are part of the task; no other priorities apply. Except the isolated-day convention, there is no roster history before or after this period and no unstated boundary rest obligation.

Use the exact ISO dates, shift names early/late/night, and staff names from the file.

Return the final roster as exactly ONE fenced code block marked json, holding a JSON array of objects with keys day, shift, person (or one fenced code block marked csv with the header day,shift,person). Put explanation and totals outside that block; put no other roster in a code block.
