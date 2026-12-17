# OTP routing calibration and ranking

Read before changing OTP request parameters, transfer costs or itinerary ranking. Moved from the README. The first paragraph also covers volume storage and the scheduled refresh.

Data are stored in the `mazowian-highschool-data` Docker volume, not in Git.
Snapshots retain source URLs, retrieval times and checksums. The optional
`scheduled` profile can run the weekly update, but is not enabled by default;
regional rollback still requires validation. The interface displays each
schedule's expiry date. The scheduler does not refresh early when a feed is
about to expire. The interface lists loaded schedule sources and warns when
the selected date is outside their validity. With WKD alone, WTP/ZTM bus,
tram and metro services cannot appear in routing results. Transit searches
prefer a transit itinerary when available and identify a walking-only fallback.
Transit requests add an OTP transfer cost of 120 generalized-cost seconds
and a five-minute transfer slack. This penalty is additional to OTP's default
600 cost for every ordinary boarding, including the first; another ordinary
boarding therefore adds 720 before walking and waiting, not just 120. OTP's
default walking reluctance is 2 and waiting reluctance is 1. Server
configuration, constrained transfers and other costs can change these numbers.
See the [OTP v2.10 request defaults](https://docs.opentripplanner.org/en/v2.10.0/RouteRequest/)
and its [boarding-cost calculation](https://github.com/opentripplanner/OpenTripPlanner/blob/v2.10.0/application/src/main/java/org/opentripplanner/routing/algorithm/raptoradapter/transit/cost/DefaultCostCalculator.java).
Cost is not a predicted delay. The slack is required in addition to transfer
walking and boarding/alighting slack; it is not a guarantee against disruption
and can exclude otherwise useful connections.

Among returned transit alternatives the frontend selects the lowest OTP
generalized cost plus the time between the requested departure and itinerary
start, at weight 1, preserving OTP's order on ties. OTP can shift the access
leg later and count the waiting *within* an itinerary already. Thus only time
before its start is added; adding the whole time until boarding would double
count. In a synthetic OTP graph the same rail trip returned the same shifted
start and cost for two earlier request times, but this does not establish
behavior for all access modes or constrained transfers. Only returned results
are ranked: OTP's search window, limits, Pareto criteria and itinerary filters
may exclude alternatives that this subsequent scoring would prefer. OTP uses
zero to indicate an uncomputed generalized cost; a transit result containing
one is rejected instead of treating it as a winning score.

The hand-authored choices in `components/frontend/tests/routing-cases.json`
exercise travel time, walking, initial and transfer waiting and feasible
five-minute buffers under a simplified ordinary-transfer model. Run `npm test`
in `components/frontend` to reproduce the comparison. The following candidate
additional transfer costs produce these disagreements with the nine manually
specified outcomes (one case merely checks stable ordering when conditions
are unknown):

| Cost | 0 | 60 | 120 | 180 | 300 | 600 | 900 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Disagreements | 1 | 1 | 0 | 0 | 0 | 1 | 2 |

We choose 120 as the *smallest tested* penalty with the fewest disagreements:
among the tied candidates it adds the least deterrence on top of the existing
boarding cost. This is a conservative policy choice, not a result uniquely
determined by the examples; untested values may also tie. The examples and
expected choices are hand-authored and serve as calibration illustrations and
regressions on the same set, not independent validation, sampled user
preferences, real reliability data, or evidence of real-world optimality.
Actual OTP searches can return different sets at different costs, unlike this
fixed-alternative model. A larger empirical study and additional OTP graph
scenarios would be needed for calibration; preferences vary.

The current data do not establish whether a vehicle at its first stop is
available for early boarding, heated, or sheltered from the weather. The
ranking therefore cannot yet credit waiting in a warm vehicle or shelter;
being the first stop alone is not proof of those conditions. The synthetic
tie case deliberately supplies no inferred warmth or early-boarding benefit.
If early heated boarding were actually available, real preferences could differ.

