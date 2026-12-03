# A roster with evidence

The [hospital ward](hard/TASK.md) is the headline: 26 staff, 28 days, skills, rest,
leave, consecutive-day limits, full weekends off, requests, overtime and fairness.
The [café](TASK.md) is the readable warm-up.

The frozen ward reference has objective **3,540**, lower bound **3,440**, gap **2.825%**.
Three local G6 CP-SAT solves used the 60-second limit. This is a feasible incumbent,
not a proved optimum. The [calibration record](hard/CALIBRATION.md) gives all three results.

There are also an impossible request and an exactly minimal sickness repair.
The standard-library checker recomputes rules and objective independently of G6.

The [pre-registration](PREREGISTRATION.md) defines 5 main runs per arm and 3 per variant,
with OR-Tools available to both arms. The owner has not run those sessions yet;
[results](results.md) are explicitly unrun. No speed/ease advantage is claimed.
Follow [RUN.md](RUN.md) to validate the instrument and replicate the comparison.
