<!-- SPDX-License-Identifier: Apache-2.0 -->
# Component certificate: g6.embodied.adapt_physical_ai

Issuer state: qualified-draft.

Checks apply only to the recorded bytes, source cases and seeded inputs.
A detached SSH signature, when one is given, covers the certificate's content digest (this record without its history positions) in namespace g6-certificate.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): friction: Equation 6.1 and the example's weight and product are blanked in the held conversion, so the maximum being coefficient times normal force is read from the surrounding prose and from 137 N agreeing with 0.700 x 20.0 x 9.80, not from the equation itself. Re-reading the book's PDF would settle it.

Case values were transcribed by Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder) and checked against the source by the independent pass (Claude Sonnet 5.5, an independent reader (certificate v2a, pass after withheld quotes), not the code's author or the case author); the issuing tool also searched the source's text for each printed value (printed_values in the record).

Quotes from lavalle-2006-5.3.4-chain are withheld: their text is not published. The record keeps each quote's SHA-256 and whether the issuing tool found it, with every value it names, in the source's held bytes; a later check without the quote trusts that record.

## Rules by tier

- a_star: property (no printed value is checked; the independent reader's attestation: The page prints no numerical value a function could be run on: its underestimate for the labyrinth example is a formula and the figure prints no cost.)
- average_speed: property (no printed value is checked; the independent reader's attestation: The page prints no numerical value a function could be run on: equations (14.14) to (14.16) are symbolic and there is no worked number.)
- bounds: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: range_problems only collects field names; its callers answer cannot-assess and stop, so it never lets a plan through and changes no value. Forces are not range-checked here but by geo.finite in the grasp code, which also fails closed.)
- chain: computes
- closed_form: property (no printed value is checked; the independent reader's attestation: The page prints a formula, t^2/2, not a numerical value; the case at t = 1 (0.5) is the case author's evaluation of it. This is a borderline reading: a stricter one would count t^2/2 from rest as a printed function the code can be run on, and the owner may prefer a computes rule with that formula.)
- distance: property (no printed value is checked; the independent reader's attestation: The page prints no worked number: its distance equation is a definition, so every case is the case author's arithmetic and there is no printed value to run the function on.)
- euler: property (no printed value is checked; the independent reader's attestation: The page prints formulas and no worked number, so there is no printed value to run the function on.)
- force_tolerance: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: Each comparison is widened toward a violation (margin <= tol instead of < 0, normal >= limit - tol instead of > limit), so it can only turn a pass into a violation; the code also lists at most the room allowed and counts the rest, which changes no verdict.)
- friction: computes
- rrt: property (no printed value is checked; the independent reader's attestation: The page prints no numerical value a function could be run on: its figure names a setup but no sampled coordinates, and the random sequence is the caller's seed.)
- swept_arm: property (no printed value is checked; the independent reader's attestation: The page prints no numerical value a function could be run on for the arm bound: (5.33) and (5.34) are inequalities with symbolic constants, and the page's one number concerns the position of a straight chain's end, not the bound.)
- swept_point: property (no printed value is checked; the independent reader's attestation: The page prints no numerical value a function could be run on for a point segment; its only printed numbers belong to a long-chain example.)
- tolerance: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: Every use of TOLERANCE enlarges what counts as reaching an obstacle or wall (reach + TOLERANCE, gap < TOLERANCE, cell distance < r + TOLERANCE, inner box shrunk by it), so it can turn a pass into a violation and never a violation into a pass; the function returns a fraction or None and does nothing else.)
- work_bound: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: Past the bound the only effect is that the check answers cannot-assess for the rest of the plan (check_plan turns that into blocked-escalated, and any violation already found still wins); it never lets a plan through and changes no other result.)

## Read by context only

The independent reader found these clauses support their rule only by their context, and attested it; each is a named gap:

- friction: Equation 6.1 and the example's weight and product are blanked in the held conversion, so the maximum being coefficient times normal force is read from the surrounding prose and from 137 N agreeing with 0.700 x 20.0 x 9.80, not from the equation itself. Re-reading the book's PDF would settle it.

## What was not checked

A deliberately deceptive implementation shares the child process with the harness; the independent code review is what covers that limitation.

lavalle-2006-14.3.2-closed-form, lavalle-2006-14.3.2-euler, lavalle-2006-2.2.2, lavalle-2006-3.3.1, lavalle-2006-5.3.1, lavalle-2006-5.3.4, lavalle-2006-5.3.4-chain, lavalle-2006-5.5.1, openstax-up1-2016-6.2: their full bytes were hashed by the issuing tool at issue; checks without the bytes recompute only the clause hash and trust this unsigned record. Nothing here shows that the bytes were held beyond that record, or that the source's URL still serves them.

- Issuer state qualified-draft: these checks were frozen after the code they check existed (a retrofit), so by the issuer's freeze rule they can reach qualified-draft at most. A named gap holds it at qualified-draft at most: the independent reader attested that a clause supports its rule only by its context (read by context only: friction). A second route and invariants check these rules, and no value their source prints, by the independent reader's attestation (property-checked, no printed value: a_star, average_speed, closed_form, distance, euler, rrt, swept_arm, swept_point).
- No signed physical-safety review is supplied.
- chain is computes on 5.3.4's printed 50-link chain (links of length 10, all angles zero, last point (500,0)), quoted from the page's raw text, where LaTeX2HTML keeps its numbers. Every other LaValle rule is property-checked, because the supplied LaValle pages print no other worked numerical value G6's functions can be run on: no endpoint for Example 3.3, no distance or intersection table, no sampled A-star or RRT path coordinates, and the closed form t^2/2 only as a formula. Each rule is compared with an independent route and the source's invariants on generated and boundary inputs; their known cases are the stated identities (the distance zero where sets meet, 5.3.4's sufficient condition for a free segment, the identity first transform, unit steps) and the case author's arithmetic, none printed by the source. distance is checked on closest_on_segment, the closest point it is measured to, through segment_distance, which calls it.
- friction is computes but read by context only (the held copy blanks Equation 6.1; no other text in the owner's corpus prints the law readably with a worked example), so this certificate stays at qualified-draft: OpenStax University Physics 6.2 prints its worked example's 137 N with the crate's 20.0 kg and the coefficient 0.700 in one quote. The held copy does not decode the example's normal force, so the adapter takes it as the printed mass times the book's printed weight of 1.00 kg, 9.80 N (section 5.4), which that quote does not hold. The worked example checks the maximum static friction, not a slip decision; the margin is checked on the case author's arithmetic and generated inputs. Lubricated or fast-sliding surfaces, where the source says the model is not accurate, and how the caller splits the load between contacts are not checked; nor are the caller rules grasp_forces, crush_limit and gripper_force beyond the force_tolerance guard's cases.
- swept_arm checks _arm_segment, the stepping walk that applies the per-joint bound, for collisions only. Generated inputs turn a straight arm's first joint through an obstacle, or keep it clear by 5.3.4's condition, and are compared with an independent dense-sampling route. The source's 50-link example exceeds the 12-joint cap and prints no constants, so it is not used. Taking c_i as the outward chain length is G6's derivation; the walk against the workspace walls, segments that move other joints, and work-budget exhaustion beyond the work_bound guard's cases are not checked.
- chain compares the tip, and one final link direction, with an independent product of transforms. Arbitrary 3D rotations, prismatic joints, all intermediate links and real robot calibration are not established.
- A-star compares returned path length with independent exhaustive Dijkstra on the same bounded grid. RRT compares the documented nearest-vertex variant with an independently written complete-path tree using the same seeded random stream. Infinite-sample density, optimality of RRT and all geometries are not established.
- RRT grows at most one step towards each sample per iteration, uses the nearest vertex rather than the nearest point of the swath, and drops an edge that would reach an obstacle: departures from 5.5.1, where every sample becomes a vertex and an edge stops at the obstacle boundary. Neither planner's failure to find a path establishes that no continuous path exists.
- Numeric first-contact comparisons include G6's 1e-9 m expansion. The entry's discriminant is computed from the perpendicular offset to the segment's line; the earlier form cancelled near tangency on long segments and missed penetrations of up to about 1.5e-4 m at a half-length of 1e6 m. In 12,000 random near-tangent probes (3,000 at each half-length of 1e3, 1e4, 1e5 and 1e6 m, lines from 1e-10 to 1e-3 m inside the reach) the current form missed none; geometries outside those probes are not established. Endpoint and segment collision measurements are recomputed from returned planner paths; no hardware is operated.
- Each guard fires at its threshold, holds just inside it and fires on its recall set; G6's removal of it breaks its firing case, and a seeded change of its threshold or of a comparison at it is caught. What else its code does rests on the independent reader's word (effect_only). Their thresholds (the 1e-9 m and 1e-9 N tolerances, the work bound, the 1,000,000 m range) are G6's own. The two tolerances' recall cases reach their limit only by the tolerance. work_bound's cases pass their own bound to the walk: the comparison is checked at its edge, not WORK_BOUND's value of 2,000,000. tolerance is checked on segment_entry only, not on the arm walk's or the workspace check's own uses of the same constant; force_tolerance on the grasp check's slip, crush and per-contact gripper comparisons, not the total-rated one. The caller rule sizes (the typed input's limits and the planners' defaults) is not checked.
- average_speed is the change over a segment divided by its time; (14.15) gives that ratio only as an approximation of the instantaneous rate, so the speed inside a segment can be higher, and that peak is not checked. Average-speed probes force nonzero speeds above a tiny caller limit to expose measured rates; zero speed and non-increasing time have explicit encodings. Acceleration/jerk limits, controller peaks between samples, dynamics, actuator effort, sensor uncertainty and physical certification standards are not checked.

## Record

```json
{
  "SPDX-License-Identifier": "Apache-2.0",
  "attested": [
    {
      "reason": "The page prints no numerical value a function could be run on: its underestimate for the labyrinth example is a formula and the figure prints no cost.",
      "rule": "a_star",
      "tier": "property"
    },
    {
      "reason": "The page prints no numerical value a function could be run on: equations (14.14) to (14.16) are symbolic and there is no worked number.",
      "rule": "average_speed",
      "tier": "property"
    },
    {
      "reason": "range_problems only collects field names; its callers answer cannot-assess and stop, so it never lets a plan through and changes no value. Forces are not range-checked here but by geo.finite in the grasp code, which also fails closed.",
      "rule": "bounds",
      "tier": "guard"
    },
    {
      "reason": "The page prints a formula, t^2/2, not a numerical value; the case at t = 1 (0.5) is the case author's evaluation of it. This is a borderline reading: a stricter one would count t^2/2 from rest as a printed function the code can be run on, and the owner may prefer a computes rule with that formula.",
      "rule": "closed_form",
      "tier": "property"
    },
    {
      "reason": "The page prints no worked number: its distance equation is a definition, so every case is the case author's arithmetic and there is no printed value to run the function on.",
      "rule": "distance",
      "tier": "property"
    },
    {
      "reason": "The page prints formulas and no worked number, so there is no printed value to run the function on.",
      "rule": "euler",
      "tier": "property"
    },
    {
      "reason": "Each comparison is widened toward a violation (margin <= tol instead of < 0, normal >= limit - tol instead of > limit), so it can only turn a pass into a violation; the code also lists at most the room allowed and counts the rest, which changes no verdict.",
      "rule": "force_tolerance",
      "tier": "guard"
    },
    {
      "reason": "The page prints no numerical value a function could be run on: its figure names a setup but no sampled coordinates, and the random sequence is the caller's seed.",
      "rule": "rrt",
      "tier": "property"
    },
    {
      "reason": "The page prints no numerical value a function could be run on for the arm bound: (5.33) and (5.34) are inequalities with symbolic constants, and the page's one number concerns the position of a straight chain's end, not the bound.",
      "rule": "swept_arm",
      "tier": "property"
    },
    {
      "reason": "The page prints no numerical value a function could be run on for a point segment; its only printed numbers belong to a long-chain example.",
      "rule": "swept_point",
      "tier": "property"
    },
    {
      "reason": "Every use of TOLERANCE enlarges what counts as reaching an obstacle or wall (reach + TOLERANCE, gap < TOLERANCE, cell distance < r + TOLERANCE, inner box shrunk by it), so it can turn a pass into a violation and never a violation into a pass; the function returns a fraction or None and does nothing else.",
      "rule": "tolerance",
      "tier": "guard"
    },
    {
      "reason": "Past the bound the only effect is that the check answers cannot-assess for the rest of the plan (check_plan turns that into blocked-escalated, and any violation already found still wins); it never lets a plan through and changes no other result.",
      "rule": "work_bound",
      "tier": "guard"
    }
  ],
  "component": "g6.embodied.adapt_physical_ai",
  "context_only": [
    {
      "context_attested": true,
      "reason": "Equation 6.1 and the example's weight and product are blanked in the held conversion, so the maximum being coefficient times normal force is read from the surrounding prose and from 137 N agreeing with 0.700 x 20.0 x 9.80, not from the equation itself. Re-reading the book's PDF would settle it.",
      "rule": "friction"
    }
  ],
  "digest": "4af1485c6615db84d36ed46c3d62baf3b1d62d526e2d4cfc13079670ca144526",
  "falsification": {
    "a_star": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 18,
      "inputs": [
        {
          "cell": 1,
          "goal": [
            "1.5",
            "1.5"
          ],
          "start": [
            "1.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "6.5",
            "6.5"
          ],
          "start": [
            "1.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  "1.5",
                  "1.5"
                ],
                "radius": "0.2"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "3.5",
            "6.5"
          ],
          "start": [
            "3.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "6.5",
            "6.5"
          ],
          "start": [
            "2.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "1.5",
            "6.5"
          ],
          "start": [
            "1.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "6.5",
            "6.5"
          ],
          "start": [
            "4.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "5.5",
            "6.5"
          ],
          "start": [
            "3.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "6.5",
            "6.5"
          ],
          "start": [
            "6.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "5.5",
            "6.5"
          ],
          "start": [
            "2.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "2.5",
            "6.5"
          ],
          "start": [
            "2.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "1.5",
            "6.5"
          ],
          "start": [
            "4.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "6.5",
            "6.5"
          ],
          "start": [
            "2.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "1.5",
            "6.5"
          ],
          "start": [
            "2.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "2.5",
            "6.5"
          ],
          "start": [
            "6.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "1.5",
            "6.5"
          ],
          "start": [
            "6.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "2.5",
            "6.5"
          ],
          "start": [
            "2.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "4.5",
            "6.5"
          ],
          "start": [
            "5.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "cell": 1,
          "goal": [
            "1.5",
            "6.5"
          ],
          "start": [
            "5.5",
            "1.5"
          ],
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "average_speed": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 19,
      "inputs": [
        {
          "a": [
            0,
            0
          ],
          "b": [
            0,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            0,
            0
          ],
          "b": [
            1,
            0
          ],
          "dt": 0
        },
        {
          "a": [
            0,
            0
          ],
          "b": [
            1,
            0
          ],
          "dt": -1
        },
        {
          "a": [
            94679,
            0
          ],
          "b": [
            -131427,
            0
          ],
          "dt": 10
        },
        {
          "a": [
            -233232,
            0
          ],
          "b": [
            -392612,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            606643,
            0
          ],
          "b": [
            478791,
            0
          ],
          "dt": 1000
        },
        {
          "a": [
            132850,
            0
          ],
          "b": [
            387020,
            0
          ],
          "dt": 10
        },
        {
          "a": [
            -768974,
            0
          ],
          "b": [
            924122,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            -478013,
            0
          ],
          "b": [
            -194335,
            0
          ],
          "dt": 1000
        },
        {
          "a": [
            -120106,
            0
          ],
          "b": [
            -470713,
            0
          ],
          "dt": 1000
        },
        {
          "a": [
            682700,
            0
          ],
          "b": [
            -334291,
            0
          ],
          "dt": 1000
        },
        {
          "a": [
            -974251,
            0
          ],
          "b": [
            -15224,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            602175,
            0
          ],
          "b": [
            -176161,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            434167,
            0
          ],
          "b": [
            -909260,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            992855,
            0
          ],
          "b": [
            -764189,
            0
          ],
          "dt": 1000
        },
        {
          "a": [
            -513876,
            0
          ],
          "b": [
            492145,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            -690878,
            0
          ],
          "b": [
            553266,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            388664,
            0
          ],
          "b": [
            -872877,
            0
          ],
          "dt": 1
        },
        {
          "a": [
            -515204,
            0
          ],
          "b": [
            123364,
            0
          ],
          "dt": 1000
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "chain": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 19,
      "inputs": [
        {
          "base": [
            0,
            0
          ],
          "lengths": [
            1,
            1,
            1
          ],
          "turns": [
            0,
            "0.25",
            "0.25"
          ],
          "view": "direction"
        },
        {
          "base": [
            0,
            0
          ],
          "lengths": [
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10
          ],
          "turns": [
            1,
            1,
            1,
            1,
            1,
            1,
            1,
            1,
            1,
            1,
            1,
            1
          ]
        },
        {
          "base": [
            0,
            0
          ],
          "lengths": [
            1000000
          ],
          "turns": [
            "318309.8861837907"
          ]
        },
        {
          "base": [
            -152,
            652
          ],
          "lengths": [
            "1",
            "1",
            "1",
            "0.001",
            "1000000",
            "1000000",
            "1000000",
            "1000000",
            "1"
          ],
          "turns": [
            "-1",
            "-1",
            "-0.5",
            "0",
            "1",
            "0.5",
            "0",
            "-0.25",
            "1"
          ]
        },
        {
          "base": [
            643,
            -350
          ],
          "lengths": [
            "1000000",
            "1000000",
            "1000000",
            "1",
            "0.001",
            "1000000",
            "0.001",
            "0.001",
            "0.001"
          ],
          "turns": [
            "-0.5",
            "0.5",
            "0.25",
            "0.25",
            "1",
            "0.5",
            "-0.5",
            "-0.25",
            "0.25"
          ]
        },
        {
          "base": [
            807,
            465
          ],
          "lengths": [
            "1000000",
            "0.001"
          ],
          "turns": [
            "-0.25",
            "0"
          ]
        },
        {
          "base": [
            38,
            924
          ],
          "lengths": [
            "1",
            "1000000"
          ],
          "turns": [
            "0.25",
            "-0.5"
          ]
        },
        {
          "base": [
            663,
            -164
          ],
          "lengths": [
            "1000000",
            "1",
            "0.001",
            "1",
            "1",
            "1000000",
            "0.001",
            "1000000",
            "1",
            "0.001",
            "1"
          ],
          "turns": [
            "-0.25",
            "0.25",
            "1",
            "-1",
            "1",
            "0",
            "-0.5",
            "-1",
            "0.25",
            "-0.5",
            "-0.5"
          ]
        },
        {
          "base": [
            960,
            -264
          ],
          "lengths": [
            "0.001",
            "1",
            "0.001",
            "1",
            "0.001",
            "1000000",
            "1000000",
            "1000000",
            "1000000"
          ],
          "turns": [
            "0.25",
            "-0.5",
            "-0.25",
            "0.5",
            "-0.25",
            "-0.25",
            "-0.25",
            "-0.5",
            "-0.25"
          ]
        },
        {
          "base": [
            861,
            177
          ],
          "lengths": [
            "1000000",
            "1"
          ],
          "turns": [
            "-0.25",
            "-1"
          ]
        },
        {
          "base": [
            542,
            -288
          ],
          "lengths": [
            "0.001"
          ],
          "turns": [
            "0"
          ]
        },
        {
          "base": [
            -39,
            -770
          ],
          "lengths": [
            "1"
          ],
          "turns": [
            "-0.5"
          ]
        },
        {
          "base": [
            -912,
            -716
          ],
          "lengths": [
            "0.001",
            "1000000",
            "0.001",
            "1000000",
            "0.001",
            "0.001",
            "1000000",
            "0.001",
            "1000000",
            "0.001",
            "0.001"
          ],
          "turns": [
            "-0.5",
            "0.25",
            "0.5",
            "0",
            "0.25",
            "0",
            "-0.5",
            "0.25",
            "-1",
            "-1",
            "-1"
          ]
        },
        {
          "base": [
            -301,
            -594
          ],
          "lengths": [
            "0.001",
            "1",
            "1",
            "1",
            "1000000",
            "0.001",
            "0.001"
          ],
          "turns": [
            "0.5",
            "-0.5",
            "0",
            "0.25",
            "0.5",
            "0.25",
            "-1"
          ]
        },
        {
          "base": [
            717,
            -632
          ],
          "lengths": [
            "1"
          ],
          "turns": [
            "-0.5"
          ]
        },
        {
          "base": [
            -698,
            712
          ],
          "lengths": [
            "1",
            "0.001",
            "0.001",
            "1000000"
          ],
          "turns": [
            "0.25",
            "1",
            "0",
            "0.5"
          ]
        },
        {
          "base": [
            -575,
            631
          ],
          "lengths": [
            "1",
            "1000000",
            "1",
            "0.001"
          ],
          "turns": [
            "-0.25",
            "0.5",
            "1",
            "-0.5"
          ]
        },
        {
          "base": [
            -916,
            -461
          ],
          "lengths": [
            "1",
            "1",
            "1",
            "1000000",
            "1",
            "1",
            "1000000",
            "1000000"
          ],
          "turns": [
            "1",
            "-0.25",
            "-0.5",
            "0.5",
            "-1",
            "1",
            "1",
            "-0.25"
          ]
        },
        {
          "base": [
            146,
            277
          ],
          "lengths": [
            "1000000",
            "1000000",
            "1"
          ],
          "turns": [
            "-1",
            "-0.5",
            "-0.5"
          ]
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "closed_form": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 18,
      "inputs": [
        {
          "acceleration": [
            1,
            0
          ],
          "dt": 0,
          "position": [
            1,
            0
          ],
          "velocity": [
            0,
            1
          ]
        },
        {
          "acceleration": [
            1,
            1
          ],
          "dt": "0.001",
          "position": [
            0,
            0
          ],
          "velocity": [
            1,
            1
          ]
        },
        {
          "acceleration": [
            478791,
            476856,
            132850
          ],
          "dt": 100,
          "position": [
            691753,
            -363675,
            -233232
          ],
          "velocity": [
            -392612,
            -633653,
            606643
          ]
        },
        {
          "acceleration": [
            565304,
            -120106,
            -470713
          ],
          "dt": 100,
          "position": [
            -768974,
            924122,
            -943510
          ],
          "velocity": [
            -478013,
            -194335,
            709569
          ]
        },
        {
          "acceleration": [
            -711555,
            155917,
            -869573
          ],
          "dt": 1,
          "position": [
            343277,
            774878,
            435363
          ],
          "velocity": [
            982215,
            518909,
            -157803
          ]
        },
        {
          "acceleration": [
            172081,
            681483
          ],
          "dt": 100,
          "position": [
            -683508,
            851376
          ],
          "velocity": [
            479684,
            117482
          ]
        },
        {
          "acceleration": [
            500699,
            339604
          ],
          "dt": 1,
          "position": [
            -305768,
            132385
          ],
          "velocity": [
            -741001,
            850644
          ]
        },
        {
          "acceleration": [
            342545,
            258171,
            -703029
          ],
          "dt": 100,
          "position": [
            -140851,
            -828320,
            63861
          ],
          "velocity": [
            970853,
            800894,
            -5744
          ]
        },
        {
          "acceleration": [
            -219456,
            198947,
            -891643
          ],
          "dt": 100,
          "position": [
            705777,
            61305,
            929327
          ],
          "velocity": [
            -294556,
            -962599,
            -92391
          ]
        },
        {
          "acceleration": [
            819884,
            -149694,
            -498893
          ],
          "dt": 1,
          "position": [
            -894523,
            839,
            -213927
          ],
          "velocity": [
            216509,
            623981,
            -989184
          ]
        },
        {
          "acceleration": [
            -704606,
            434167
          ],
          "dt": 1,
          "position": [
            -15224,
            -764283
          ],
          "velocity": [
            602175,
            -176161
          ]
        },
        {
          "acceleration": [
            492145,
            588786
          ],
          "dt": 1,
          "position": [
            992855,
            -764189
          ],
          "velocity": [
            122421,
            -513876
          ]
        },
        {
          "acceleration": [
            -713575,
            -515204
          ],
          "dt": 100,
          "position": [
            553266,
            -930552
          ],
          "velocity": [
            388664,
            -872877
          ]
        },
        {
          "acceleration": [
            -957289,
            615326,
            970907
          ],
          "dt": 10,
          "position": [
            103247,
            -134778,
            -570233
          ],
          "velocity": [
            243781,
            -804732,
            -752226
          ]
        },
        {
          "acceleration": [
            -482920,
            -558902,
            518284
          ],
          "dt": 1,
          "position": [
            -583721,
            -568139,
            -307291
          ],
          "velocity": [
            -178043,
            -234761,
            251699
          ]
        },
        {
          "acceleration": [
            -622743,
            -254454,
            -717429
          ],
          "dt": 1,
          "position": [
            226626,
            389832,
            147942
          ],
          "velocity": [
            -874060,
            -891864,
            758845
          ]
        },
        {
          "acceleration": [
            -819409,
            541502
          ],
          "dt": 100,
          "position": [
            754086,
            669462
          ],
          "velocity": [
            -210607,
            -936311
          ]
        },
        {
          "acceleration": [
            530539,
            -229356,
            -593548
          ],
          "dt": 10,
          "position": [
            365561,
            696331,
            -542068
          ],
          "velocity": [
            -564337,
            670579,
            -93212
          ]
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "distance": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 17,
      "inputs": [
        {
          "a": [
            -1000000,
            -1000000
          ],
          "b": [
            -1000000,
            -1000000
          ],
          "p": [
            1000000,
            1000000
          ]
        },
        {
          "a": [
            -392612,
            -633653,
            606643
          ],
          "b": [
            478791,
            476856,
            132850
          ],
          "p": [
            691753,
            -363675,
            -233232
          ]
        },
        {
          "a": [
            -478013,
            -194335,
            709569
          ],
          "b": [
            565304,
            -120106,
            -470713
          ],
          "p": [
            -768974,
            924122,
            -943510
          ]
        },
        {
          "a": [
            982215,
            518909,
            -157803
          ],
          "b": [
            -711555,
            155917,
            -869573
          ],
          "p": [
            343277,
            774878,
            435363
          ]
        },
        {
          "a": [
            835671,
            -587774
          ],
          "b": [
            -683508,
            851376
          ],
          "p": [
            704164,
            660157
          ]
        },
        {
          "a": [
            -741001,
            850644
          ],
          "b": [
            500699,
            339604
          ],
          "p": [
            -305768,
            132385
          ]
        },
        {
          "a": [
            -828320,
            63861
          ],
          "b": [
            970853,
            800894
          ],
          "p": [
            -351562,
            -140851
          ]
        },
        {
          "a": [
            431539,
            703315,
            -142949
          ],
          "b": [
            705777,
            61305,
            929327
          ],
          "p": [
            342545,
            258171,
            -703029
          ]
        },
        {
          "a": [
            198947,
            -891643,
            880892
          ],
          "b": [
            577131,
            549558,
            -256263
          ],
          "p": [
            -962599,
            -92391,
            -219456
          ]
        },
        {
          "a": [
            602175,
            -176161
          ],
          "b": [
            -704606,
            434167
          ],
          "p": [
            -15224,
            -764283
          ]
        },
        {
          "a": [
            -764189,
            122421
          ],
          "b": [
            -513876,
            492145
          ],
          "p": [
            -709145,
            992855
          ]
        },
        {
          "a": [
            -930552,
            388664
          ],
          "b": [
            -872877,
            -713575
          ],
          "p": [
            -690878,
            553266
          ]
        },
        {
          "a": [
            -60999,
            103247
          ],
          "b": [
            -134778,
            -570233
          ],
          "p": [
            123364,
            535899
          ]
        },
        {
          "a": [
            615326,
            970907
          ],
          "b": [
            861576,
            -154962
          ],
          "p": [
            -752226,
            -957289
          ]
        },
        {
          "a": [
            -178043,
            -234761,
            251699
          ],
          "b": [
            -482920,
            -558902,
            518284
          ],
          "p": [
            -583721,
            -568139,
            -307291
          ]
        },
        {
          "a": [
            389832,
            147942
          ],
          "b": [
            -874060,
            -891864
          ],
          "p": [
            -126877,
            226626
          ]
        },
        {
          "a": [
            -572480,
            -690408
          ],
          "b": [
            754086,
            669462
          ],
          "p": [
            -254454,
            -717429
          ]
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "euler": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 18,
      "inputs": [
        {
          "acceleration": [
            1,
            0
          ],
          "dt": 0,
          "position": [
            1,
            0
          ],
          "velocity": [
            0,
            1
          ]
        },
        {
          "acceleration": [
            1,
            1
          ],
          "dt": "0.001",
          "position": [
            0,
            0
          ],
          "velocity": [
            1,
            1
          ]
        },
        {
          "acceleration": [
            478791,
            476856,
            132850
          ],
          "dt": 100,
          "position": [
            691753,
            -363675,
            -233232
          ],
          "velocity": [
            -392612,
            -633653,
            606643
          ]
        },
        {
          "acceleration": [
            565304,
            -120106,
            -470713
          ],
          "dt": 100,
          "position": [
            -768974,
            924122,
            -943510
          ],
          "velocity": [
            -478013,
            -194335,
            709569
          ]
        },
        {
          "acceleration": [
            -711555,
            155917,
            -869573
          ],
          "dt": 1,
          "position": [
            343277,
            774878,
            435363
          ],
          "velocity": [
            982215,
            518909,
            -157803
          ]
        },
        {
          "acceleration": [
            172081,
            681483
          ],
          "dt": 100,
          "position": [
            -683508,
            851376
          ],
          "velocity": [
            479684,
            117482
          ]
        },
        {
          "acceleration": [
            500699,
            339604
          ],
          "dt": 1,
          "position": [
            -305768,
            132385
          ],
          "velocity": [
            -741001,
            850644
          ]
        },
        {
          "acceleration": [
            342545,
            258171,
            -703029
          ],
          "dt": 100,
          "position": [
            -140851,
            -828320,
            63861
          ],
          "velocity": [
            970853,
            800894,
            -5744
          ]
        },
        {
          "acceleration": [
            -219456,
            198947,
            -891643
          ],
          "dt": 100,
          "position": [
            705777,
            61305,
            929327
          ],
          "velocity": [
            -294556,
            -962599,
            -92391
          ]
        },
        {
          "acceleration": [
            819884,
            -149694,
            -498893
          ],
          "dt": 1,
          "position": [
            -894523,
            839,
            -213927
          ],
          "velocity": [
            216509,
            623981,
            -989184
          ]
        },
        {
          "acceleration": [
            -704606,
            434167
          ],
          "dt": 1,
          "position": [
            -15224,
            -764283
          ],
          "velocity": [
            602175,
            -176161
          ]
        },
        {
          "acceleration": [
            492145,
            588786
          ],
          "dt": 1,
          "position": [
            992855,
            -764189
          ],
          "velocity": [
            122421,
            -513876
          ]
        },
        {
          "acceleration": [
            -713575,
            -515204
          ],
          "dt": 100,
          "position": [
            553266,
            -930552
          ],
          "velocity": [
            388664,
            -872877
          ]
        },
        {
          "acceleration": [
            -957289,
            615326,
            970907
          ],
          "dt": 10,
          "position": [
            103247,
            -134778,
            -570233
          ],
          "velocity": [
            243781,
            -804732,
            -752226
          ]
        },
        {
          "acceleration": [
            -482920,
            -558902,
            518284
          ],
          "dt": 1,
          "position": [
            -583721,
            -568139,
            -307291
          ],
          "velocity": [
            -178043,
            -234761,
            251699
          ]
        },
        {
          "acceleration": [
            -622743,
            -254454,
            -717429
          ],
          "dt": 1,
          "position": [
            226626,
            389832,
            147942
          ],
          "velocity": [
            -874060,
            -891864,
            758845
          ]
        },
        {
          "acceleration": [
            -819409,
            541502
          ],
          "dt": 100,
          "position": [
            754086,
            669462
          ],
          "velocity": [
            -210607,
            -936311
          ]
        },
        {
          "acceleration": [
            530539,
            -229356,
            -593548
          ],
          "dt": 10,
          "position": [
            365561,
            696331,
            -542068
          ],
          "velocity": [
            -564337,
            670579,
            -93212
          ]
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "friction": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 16,
      "inputs": [
        {
          "friction_coefficient": "2.5",
          "normal": "1000000",
          "tangential": "137"
        },
        {
          "friction_coefficient": "0.7",
          "normal": "196",
          "tangential": "1"
        },
        {
          "friction_coefficient": "2.5",
          "normal": "196",
          "tangential": "0"
        },
        {
          "friction_coefficient": "0",
          "normal": "1",
          "tangential": "500"
        },
        {
          "friction_coefficient": "1",
          "normal": "196",
          "tangential": "137"
        },
        {
          "friction_coefficient": "1",
          "normal": "1",
          "tangential": "0"
        },
        {
          "friction_coefficient": "0.3",
          "normal": "1",
          "tangential": "1"
        },
        {
          "friction_coefficient": "2.5",
          "normal": "1",
          "tangential": "137"
        },
        {
          "friction_coefficient": "0",
          "normal": "1000000",
          "tangential": "0"
        },
        {
          "friction_coefficient": "1",
          "normal": "1",
          "tangential": "0"
        },
        {
          "friction_coefficient": "0.3",
          "normal": "0",
          "tangential": "1"
        },
        {
          "friction_coefficient": "0.3",
          "normal": "1",
          "tangential": "0"
        },
        {
          "friction_coefficient": "0",
          "normal": "1",
          "tangential": "1"
        },
        {
          "friction_coefficient": "2.5",
          "normal": "1000000",
          "tangential": "500"
        },
        {
          "friction_coefficient": "0.3",
          "normal": "0",
          "tangential": "0"
        },
        {
          "friction_coefficient": "0",
          "normal": "1000000",
          "tangential": "137"
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "rrt": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 18,
      "inputs": [
        {
          "bias": "0.1",
          "goal": [
            7,
            4
          ],
          "iterations": 128,
          "seed": 31,
          "start": [
            1,
            4
          ],
          "step": "0.5",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": 1
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": 0,
          "goal": [
            7,
            7
          ],
          "iterations": 5000,
          "seed": 4294967295,
          "start": [
            1,
            1
          ],
          "step": 1,
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.1",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 4125293655,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "1",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 2840618605,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "2",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.1",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 3205742961,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "0.5",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.5",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 1724819962,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "2",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 3759455744,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "0.5",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.5",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 2319124957,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "1",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.5",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 1759537932,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "1",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.5",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 3488390700,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "2",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.5",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 1687223626,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "1",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.5",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 4081367803,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "0.5",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 3253834971,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "2",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 260349335,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "2",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.5",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 1771975039,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "2",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [
              {
                "centre": [
                  4,
                  4
                ],
                "radius": "0.7"
              }
            ],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 1730639091,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "0.5",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.5",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 1683368001,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "1",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        },
        {
          "bias": "0.1",
          "goal": [
            "6.5",
            "4.5"
          ],
          "iterations": 128,
          "seed": 3109446303,
          "start": [
            "1.5",
            "4.5"
          ],
          "step": "0.5",
          "world": {
            "lower": [
              0,
              0
            ],
            "obstacles": [],
            "upper": [
              8,
              8
            ]
          }
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "swept_arm": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 18,
      "inputs": [
        {
          "base": [
            0,
            0
          ],
          "centre": [
            3,
            0
          ],
          "lengths": [
            1
          ],
          "qa": [
            0
          ],
          "qb": [
            0
          ],
          "radius": 1
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            108,
            0
          ],
          "lengths": [
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10,
            10
          ],
          "qa": [
            "-0.2",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "qb": [
            "0.2",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "radius": 6
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "2.567760421",
            "36.209068014"
          ],
          "lengths": [
            2,
            2,
            2,
            2,
            1,
            5,
            5,
            5,
            5
          ],
          "qa": [
            "1.45",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "qb": [
            "1.55",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "-13.608001555",
            "-29.734025857"
          ],
          "lengths": [
            5,
            2,
            2,
            5,
            2,
            5,
            5
          ],
          "qa": [
            "-2.05",
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "qb": [
            "-1.95",
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "26.590751625",
            "14.52659382"
          ],
          "lengths": [
            1,
            5,
            5,
            5
          ],
          "qa": [
            "0.3",
            0,
            0,
            0
          ],
          "qb": [
            "0.7",
            0,
            0,
            0
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "11.847364586",
            "6.472244771"
          ],
          "lengths": [
            2,
            1,
            5,
            2,
            5
          ],
          "qa": [
            "0.0",
            0,
            0,
            0,
            0
          ],
          "qb": [
            "1.0",
            0,
            0,
            0,
            0
          ],
          "radius": "0.75"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "-16.978790931",
            "-37.099335014"
          ],
          "lengths": [
            2,
            1,
            2,
            2,
            5,
            1,
            5,
            2,
            1
          ],
          "qa": [
            "-2.2",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "qb": [
            "-1.8",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "radius": "2"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "0.509307852",
            "7.181963904"
          ],
          "lengths": [
            1,
            5,
            1,
            1
          ],
          "qa": [
            "1.45",
            0,
            0,
            0
          ],
          "qb": [
            "1.55",
            0,
            0,
            0
          ],
          "radius": "0.4"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "2.369472917",
            "1.294448954"
          ],
          "lengths": [
            2,
            1
          ],
          "qa": [
            "0.3",
            0
          ],
          "qb": [
            "0.7",
            0
          ],
          "radius": "0.15000000000000002"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "2.143337211",
            "30.224098094"
          ],
          "lengths": [
            2,
            1,
            2,
            1,
            5,
            5
          ],
          "qa": [
            "1.3",
            0,
            0,
            0,
            0,
            0
          ],
          "qb": [
            "1.7",
            0,
            0,
            0,
            0,
            0
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "5.1",
            "0.0"
          ],
          "lengths": [
            2
          ],
          "qa": [
            "-0.2"
          ],
          "qb": [
            "0.2"
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "8.688067363",
            "4.746312832"
          ],
          "lengths": [
            1,
            5,
            1
          ],
          "qa": [
            "0.45",
            0,
            0
          ],
          "qb": [
            "0.55",
            0,
            0
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "-4.119853682",
            "-9.002044526"
          ],
          "lengths": [
            1,
            5,
            5
          ],
          "qa": [
            "-2.5",
            0,
            0
          ],
          "qb": [
            "-1.5",
            0,
            0
          ],
          "radius": "0.55"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "-6.616734701",
            "-14.457829087"
          ],
          "lengths": [
            5,
            1,
            1,
            1
          ],
          "qa": [
            "-2.2",
            0,
            0,
            0
          ],
          "qb": [
            "-1.8",
            0,
            0,
            0
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "26.590751625",
            "14.52659382"
          ],
          "lengths": [
            2,
            2,
            5,
            1,
            1,
            5
          ],
          "qa": [
            "0.3",
            0,
            0,
            0,
            0,
            0
          ],
          "qb": [
            "0.7",
            0,
            0,
            0,
            0,
            0
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "7.634968288",
            "4.171002186"
          ],
          "lengths": [
            2,
            1,
            1
          ],
          "qa": [
            "0.3",
            0,
            0
          ],
          "qb": [
            "0.7",
            0,
            0
          ],
          "radius": "0.5"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "-11.985028893",
            "-26.187765893"
          ],
          "lengths": [
            5,
            2,
            5,
            1,
            1,
            2,
            5,
            2,
            1,
            2,
            5,
            1
          ],
          "qa": [
            "-2.05",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "qb": [
            "-1.95",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ],
          "radius": "1.6"
        },
        {
          "base": [
            0,
            0
          ],
          "centre": [
            "1.740135161",
            "24.53837667"
          ],
          "lengths": [
            2,
            2,
            5,
            2,
            2,
            5
          ],
          "qa": [
            "1.45",
            0,
            0,
            0,
            0,
            0
          ],
          "qb": [
            "1.55",
            0,
            0,
            0,
            0,
            0
          ],
          "radius": "2"
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    },
    "swept_point": {
      "bounds": "2D/3D coordinates and lengths up to 1e6; stationary and tangent segments, small obstacles and support endpoints; 1..12 links, straight/folded chains; non-increasing times; finite Euler and constant acceleration; bounded grids and seeded RRT obstacles, direct paths and iteration/seed endpoints. Near-tangent point segments up to 1e6 m long; arm segments that sweep through an obstacle or keep clear by the source's sufficient condition, 1..12 links.",
      "count": 21,
      "inputs": [
        {
          "a": [
            0,
            0
          ],
          "b": [
            1,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -1,
            0
          ],
          "b": [
            1,
            0
          ],
          "centre": [
            0,
            1
          ],
          "reach": 1
        },
        {
          "a": [
            2,
            0
          ],
          "b": [
            2,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -2,
            0
          ],
          "b": [
            2,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": "0.000001"
        },
        {
          "a": [
            -1000000,
            "0.99999"
          ],
          "b": [
            1000000,
            "0.99999"
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -100000,
            "0.9999999"
          ],
          "b": [
            100000,
            "0.9999999"
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -10000,
            "0.99999999"
          ],
          "b": [
            10000,
            "0.99999999"
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -1000,
            "0.99999"
          ],
          "b": [
            1000,
            "0.99999"
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -1000000,
            0
          ],
          "b": [
            1000000,
            0
          ],
          "centre": [
            0,
            1000000
          ],
          "reach": "100000.0"
        },
        {
          "a": [
            -100000,
            "0.99999999"
          ],
          "b": [
            100000,
            "0.99999999"
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -10000,
            "0.99999999"
          ],
          "b": [
            10000,
            "0.99999999"
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -10,
            0
          ],
          "b": [
            10,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": "1.0"
        },
        {
          "a": [
            -10,
            0
          ],
          "b": [
            10,
            0
          ],
          "centre": [
            0,
            10
          ],
          "reach": "1.0"
        },
        {
          "a": [
            -1000000,
            0
          ],
          "b": [
            1000000,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": "100000.0"
        },
        {
          "a": [
            -10000,
            "0.99999999"
          ],
          "b": [
            10000,
            "0.99999999"
          ],
          "centre": [
            0,
            0
          ],
          "reach": 1
        },
        {
          "a": [
            -10,
            0
          ],
          "b": [
            10,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": "1.0"
        },
        {
          "a": [
            -10,
            0
          ],
          "b": [
            10,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": "1.0"
        },
        {
          "a": [
            -1,
            0
          ],
          "b": [
            1,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": "0.1"
        },
        {
          "a": [
            -1000000,
            0
          ],
          "b": [
            1000000,
            0
          ],
          "centre": [
            0,
            1000000
          ],
          "reach": "100000.0"
        },
        {
          "a": [
            -1,
            0
          ],
          "b": [
            1,
            0
          ],
          "centre": [
            0,
            0
          ],
          "reach": "0.1"
        },
        {
          "a": [
            -1000000,
            0
          ],
          "b": [
            1000000,
            0
          ],
          "centre": [
            0,
            1000000
          ],
          "reach": "100000.0"
        }
      ],
      "precision": 6,
      "requested_per_seed": 8,
      "seeds": [
        17,
        31
      ]
    }
  },
  "harness_sha256": {
    "g6/core/component_certificate.py": "17e9bd259c5feb077abeeaf340c51821a17ed5724ae0759d2e194a6c90602a3e",
    "g6/workforce/_certificate_formal.py": "e573fe7f26b4da37029a0a1b287d1b3b6951bc4565a2d03abb6044641c9e67d1",
    "g6/workforce/_certificate_runner.py": "cf5b6680418cd11c801810a55b1ce00f6773dde3cbfffb24815f1a381b27d25a",
    "g6/workforce/component_certificate.py": "50a5b0590842e0e297c0495d6e0b6740b569290924c6587c72eada59f69f477f"
  },
  "imported_code": [
    "g6/__init__.py",
    "g6/_context_engine/__init__.py",
    "g6/_context_engine/_envelope.py",
    "g6/_context_engine/_scope.py",
    "g6/_context_engine/_view.py",
    "g6/context/__init__.py",
    "g6/context/assemble.py",
    "g6/context/budget.py",
    "g6/context/compress.py",
    "g6/context/envelope.py",
    "g6/context/fuse.py",
    "g6/context/packet.py",
    "g6/context/redact.py",
    "g6/context/rerank.py",
    "g6/context/retrieve.py",
    "g6/context/window.py",
    "g6/context/workspace.py",
    "g6/core/__init__.py",
    "g6/core/agent_guidance.py",
    "g6/core/ai_block.py",
    "g6/core/approval_authority.py",
    "g6/core/approval_store.py",
    "g6/core/block_contract.py",
    "g6/core/choices.py",
    "g6/core/cloud_consent.py",
    "g6/core/component_process.py",
    "g6/core/confine.py",
    "g6/core/consent_callers.py",
    "g6/core/consent_declarations.py",
    "g6/core/consent_registry.py",
    "g6/core/contract_decorator.py",
    "g6/core/decoder_limits.py",
    "g6/core/door.py",
    "g6/core/env.py",
    "g6/core/errors.py",
    "g6/core/evidence.py",
    "g6/core/extension_points.py",
    "g6/core/external_data.py",
    "g6/core/failure_modes.py",
    "g6/core/host_models.py",
    "g6/core/http.py",
    "g6/core/keys.py",
    "g6/core/ledger.py",
    "g6/core/llm.py",
    "g6/core/maturity.py",
    "g6/core/model_calls.py",
    "g6/core/outside.py",
    "g6/core/process_tree.py",
    "g6/core/producer_contracts.py",
    "g6/core/promotion_custody.py",
    "g6/core/promotion_evaluator.py",
    "g6/core/protocols.py",
    "g6/core/registry.py",
    "g6/core/reliability_envelope.py",
    "g6/core/resources.py",
    "g6/core/result.py",
    "g6/core/semantic.py",
    "g6/core/serialized_guidance.py",
    "g6/core/state_surface.py",
    "g6/core/stop.py",
    "g6/core/storage.py",
    "g6/core/validation_gates.py",
    "g6/core/verification/__init__.py",
    "g6/grounding/__init__.py",
    "g6/grounding/claims.py",
    "g6/grounding/coverage.py",
    "g6/grounding/grounding_block.py",
    "g6/grounding/lineage.py",
    "g6/grounding/retrieval.py",
    "g6/grounding/staleness.py",
    "g6/grounding/tripwire.py",
    "g6/invariants/__init__.py",
    "g6/invariants/envelope.py",
    "g6/knowledge/__init__.py",
    "g6/knowledge/_html.py",
    "g6/knowledge/_index.py",
    "g6/knowledge/_reply.py",
    "g6/knowledge/_store.py",
    "g6/knowledge/_types.py",
    "g6/knowledge/knowledge_fetcher/__init__.py",
    "g6/knowledge/knowledge_fetcher/adapters.py",
    "g6/knowledge/knowledge_fetcher/block.py",
    "g6/knowledge/knowledge_fetcher/fetcher.py",
    "g6/skills/__init__.py",
    "g6/skills/corpus.py"
  ],
  "independent_pass": {
    "cases_author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
    "code_matches": true,
    "coverage": [
      "a_star",
      "average_speed",
      "bounds",
      "chain",
      "closed_form",
      "distance",
      "euler",
      "force_tolerance",
      "friction",
      "rrt",
      "swept_arm",
      "swept_point",
      "tolerance",
      "work_bound"
    ],
    "reviewed": {
      "adapter_sha256": "7e9374d9c694fc2274715677cdf591d523416e0b4f10ae23c3419e82564bf0e8",
      "artifact_sha256": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
      "cases_sha256": "07c70d49dd79a15d607aa2757295140e275347dbba9ebb4e70299a75691cfba7",
      "refusals": [],
      "rules_sha256": "7ff83677e7c7ddb9a13ccfd36ee756ed6ce4c945c2cdabe639e07d11fc623381",
      "sources_sha256": {
        "lavalle-2006-14.3.2-closed-form": "f2430b9a0d35f21bbc72fe9805cbea53fd02ec8ad9b089906694bd3e2d5445f4",
        "lavalle-2006-14.3.2-euler": "e420d3dfff3bde418aa1ec306f6ee396cd4fbda2c579d08cc67b089e1177c37e",
        "lavalle-2006-2.2.2": "a261654dabcb9c9b1a31ab25230664e8e99527d9aa76c07485d3a735abe00463",
        "lavalle-2006-3.3.1": "5b7d2faf0509e9f217ab2775a84741d6010a88437d13a560fd61bcc8e993de92",
        "lavalle-2006-5.3.1": "5bb8b91f1f9cb6a25f6f724f3ab4af99ca91e4fdfc159f2870d334f0a35b687e",
        "lavalle-2006-5.3.4": "7ad57ae219fe081b232b772a736fa1698b26cd6b7535e612abf402e9ef824bd5",
        "lavalle-2006-5.3.4-chain": "f4f8a3f6366651944330167a61caa6ece4896f1b330eba9fb8f6b06bdc6233c6",
        "lavalle-2006-5.5.1": "c9c3253fa78dbff7cff6a7fd5d51dd34d6c028e445c9b95ccc595d59823447e8",
        "openstax-up1-2016-6.2": "b01d900e958c45fb140031924b49a436614c9ae5b9e4cf4ff0021658d0da233b"
      }
    },
    "reviewer": "Claude Sonnet 5.5, an independent reader (certificate v2a, pass after withheld quotes), not the code's author or the case author",
    "sha256": "5a5b887edb3786b2518980f5cb13d2aeda42dbaccc5f98123e3c960319dca667"
  },
  "inherits": null,
  "inputs_sha256": "0e2548225b5657a9dfcbabbd4a81ed4bba2eb1e7444b236ceac7ed2eadfc71c4",
  "isolation": {
    "backend": "bubblewrap",
    "network": false,
    "why": ""
  },
  "issuer": {
    "artifact_seq": 1,
    "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
    "catalogue_sha": "",
    "checks": [
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "a_star:known",
        "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
        "controls": [
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:0:e25ab7e6406d39ee4d1655bb7b42beee9c9cbc80352605151f2d61186da6f50c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:1:e15ad913a38a221a11ef3e35940ddaca902394480905f988d5038e1e12419072",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:2:da37d1f90a5d87f97a118350e162cabdbbf5cfad278e2468e6d4141465dc2469",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:3:30c670e4591ae4714b0b312355f714f8492606d418695586c6dba677d306427c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:4:79913b4e6cc9acc837d42ced296ea3392a7ecf386d8b0ce993a432091f21b2d0",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:5:4bff5c25c8e792626c194c868cc61dbde9bbdea886a56d7b18f66894857d500f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:6:2a677d64867495b32c02eac7f6bb1aa8e6a78813477405fc5d384389f1b4d743",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:7:158f4a8ff647d5513dc5fd59c98d721a506828afac7db4e178385a1d4c2152d2",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:8:63fc32860a1474717d7ca7fbf33cfd4da1128bb793632f0994c86424b74f035a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:9:41aa10656927e2cc7ea7eb380ccacbef1236e9861b7810ef544148346631518d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:10:4f94164fc26ffb95fae87f5a3b255c5e7c7d11bd92eaec886b2881aa14381ea6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
            "control_id": "a_star:known:mutant:11:a2f81f0128048a648daa98baac03891068e9caa80cd8d81c1130ec244ce7e312",
            "generated_by": "g6",
            "killed": true,
            "predicate": "a_star",
            "seq": 25
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 26,
        "predicates": [
          "a_star"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "a_star:second_route",
        "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
        "controls": [
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:0:e25ab7e6406d39ee4d1655bb7b42beee9c9cbc80352605151f2d61186da6f50c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:1:e15ad913a38a221a11ef3e35940ddaca902394480905f988d5038e1e12419072",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:2:da37d1f90a5d87f97a118350e162cabdbbf5cfad278e2468e6d4141465dc2469",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:3:30c670e4591ae4714b0b312355f714f8492606d418695586c6dba677d306427c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:4:79913b4e6cc9acc837d42ced296ea3392a7ecf386d8b0ce993a432091f21b2d0",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:5:4bff5c25c8e792626c194c868cc61dbde9bbdea886a56d7b18f66894857d500f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:6:2a677d64867495b32c02eac7f6bb1aa8e6a78813477405fc5d384389f1b4d743",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:7:158f4a8ff647d5513dc5fd59c98d721a506828afac7db4e178385a1d4c2152d2",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:8:63fc32860a1474717d7ca7fbf33cfd4da1128bb793632f0994c86424b74f035a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:9:41aa10656927e2cc7ea7eb380ccacbef1236e9861b7810ef544148346631518d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:10:4f94164fc26ffb95fae87f5a3b255c5e7c7d11bd92eaec886b2881aa14381ea6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "a_star",
            "seq": 25
          },
          {
            "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
            "control_id": "a_star:second_route:mutant:11:a2f81f0128048a648daa98baac03891068e9caa80cd8d81c1130ec244ce7e312",
            "generated_by": "g6",
            "killed": true,
            "predicate": "a_star",
            "seq": 25
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 26,
        "predicates": [
          "a_star"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "average_speed:known",
        "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
        "controls": [
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:0:132511eb1146c362deb8b11dd4eea999630655ead561cc5790959849b1f97c3e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:1:68c33658e71b03a619769974faba455ba114ab7ebcb42bb5bf0d45c9240231fa",
            "generated_by": "g6",
            "killed": true,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:2:6c0441fb90ab6554de8c17feaed7014e9171cdf1e6eab703f83817e5888add6b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:3:f2fd2ef438d891f599320f2232dc6f7e0ef15ff3d3d8314b16998c4dc4b65628",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:4:b4b7a3cd0161759c9c622d07ba636c07bea317cd316e0a9b732afbe884f4f8e6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:5:fd562c7d77f4cb8e6c7d33c549fe92318d25fddf22b38d0f8c5ca1c7640b0f1b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:6:a3fd1d4fab339b7335ad9d281772ac1296539a3e4aa9075c5d69ca56306af427",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:7:fd5d35635139ade25512d2abda3e6154cdd87044475e80e21cb87b9b477bc88c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:8:6d64e89577bacb2ad6d2baa7fa0242a42cb14af9f0b14b37c723d3dce9b8104e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:9:f3c04ec24a8eae3025ea217e8caf7e81a8f10cf04ec1fdf779beda39996bf816",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:10:9fee9cd253c099b4c44dbca118cc46b9a2aeaa51a0023513f8fdee41bda80fea",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
            "control_id": "average_speed:known:mutant:11:6c0d4396c05cf33597dd8524184c8cc9f0190a65ab261d4ddf1202c45792cb67",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 29,
        "predicates": [
          "average_speed"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "average_speed:second_route",
        "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
        "controls": [
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:0:132511eb1146c362deb8b11dd4eea999630655ead561cc5790959849b1f97c3e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:1:68c33658e71b03a619769974faba455ba114ab7ebcb42bb5bf0d45c9240231fa",
            "generated_by": "g6",
            "killed": true,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:2:6c0441fb90ab6554de8c17feaed7014e9171cdf1e6eab703f83817e5888add6b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:3:f2fd2ef438d891f599320f2232dc6f7e0ef15ff3d3d8314b16998c4dc4b65628",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:4:b4b7a3cd0161759c9c622d07ba636c07bea317cd316e0a9b732afbe884f4f8e6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:5:fd562c7d77f4cb8e6c7d33c549fe92318d25fddf22b38d0f8c5ca1c7640b0f1b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:6:a3fd1d4fab339b7335ad9d281772ac1296539a3e4aa9075c5d69ca56306af427",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:7:fd5d35635139ade25512d2abda3e6154cdd87044475e80e21cb87b9b477bc88c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:8:6d64e89577bacb2ad6d2baa7fa0242a42cb14af9f0b14b37c723d3dce9b8104e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:9:f3c04ec24a8eae3025ea217e8caf7e81a8f10cf04ec1fdf779beda39996bf816",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:10:9fee9cd253c099b4c44dbca118cc46b9a2aeaa51a0023513f8fdee41bda80fea",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          },
          {
            "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
            "control_id": "average_speed:second_route:mutant:11:6c0d4396c05cf33597dd8524184c8cc9f0190a65ab261d4ddf1202c45792cb67",
            "generated_by": "g6",
            "killed": false,
            "predicate": "average_speed",
            "seq": 28
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 29,
        "predicates": [
          "average_speed"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "bounds:known",
        "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
        "controls": [
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:removal:0:a9db9d1898f1c9f6c3f21da971b7c2b93d0175bf221a896161b228a7fd7ac3ba",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:boundary:1:114eecb71daa6a7231da4596e798aa2af5f295b46308e5336a039d4e4c4f7c9d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:boundary:2:53505777d5b96597bbdd974b196ac67759cbe55c6e70077cdec6bc087ea66ee6",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:boundary:3:5254ba79fcaa609a5e4ca93cabcfd33e42122181aecac80d361e990190f3d22b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:4:5daf90c7a9f820cb33239ef1af842903391ae58a1e093ee15eea071e1871f32d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:5:874bf6ff65efe46a4290c10932ba48748e8901c47e566c63724153fe0628a871",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:6:64b035a5c75d735a1aae2bf117d192ff10f4430307d2a945de54638c575efa2f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:7:29158afceab8983c9189f6f49e1fd579b2e7e20e711929f4734d55b0b89bee42",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:8:53417e34379614be909f4a9d9aefac1cb12b56ef0291a69816e023324fc29e1a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:9:0c79ae79b38e64d6a69f513411e5c0e37231f94c7a0291b3c832809b2d7e396e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:10:8328a4c198f5b3ad977409d97cee53d8f7f3d1306a4b41fdcef42512921a494e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:11:45d2798b470421be7e92280dd19eb050fbd9fa44a437703da296fe50313ac967",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:12:be427e813a539d23b22b504994018eb35a53394f7054f7b5c97b0054348149d8",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:13:2f08f2d6144236fc2e2ed07a9dfc104a4d4c5d468534f8c3a94738ca897f5155",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          },
          {
            "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
            "control_id": "bounds:known:mutant:14:5fe3b4a83a9f2e1809909936dcce474379ae8f95efeef9f2feabd125579fd227",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 31
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "bounds"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "chain:known",
        "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
        "controls": [
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:0:e8f1516a5d880398b232d2edb850e084318b6366d9085daa4d8b0b13da935f27",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:1:59e45ec004251436796d746b004b822de90d0714335ca5be02ce0341cff5f4f9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:2:925c0cd50f442d113055934164cca55fbaeec0e7c6f4bfa675a04c7f71cafa79",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:3:17ddb8d8e307186b937238cc1f900f6beb8465e76015da274567667e869208b3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:4:fd0535fcddadbe644fe71bd4da86eaf52407024b045f348582fe322462c37d72",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:5:7f616d4fa14f630f8760481e7dfb09a47b18d76551a0b2b6da038b88b6c65b4a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:6:af8fd23707ad5087e05d154e79a7123cdb308aa43cae2ed1dff8acce2bd48200",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:7:49b85a3e7ffe7ed6771794229fb26907f9cef73494b30139a8cf36b4688b4876",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:8:e5b730cb778377d380cc4d6d781200b552ff56facd66df5788d70baab5c7b8a6",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
            "control_id": "chain:known:mutant:9:e5d8a282d8d41de8e2afa9627013626d10374706c567f5db8de71d215d1593cf",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 35,
        "predicates": [
          "chain"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "chain:second_route",
        "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
        "controls": [
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:0:e8f1516a5d880398b232d2edb850e084318b6366d9085daa4d8b0b13da935f27",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:1:59e45ec004251436796d746b004b822de90d0714335ca5be02ce0341cff5f4f9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:2:925c0cd50f442d113055934164cca55fbaeec0e7c6f4bfa675a04c7f71cafa79",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:3:17ddb8d8e307186b937238cc1f900f6beb8465e76015da274567667e869208b3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:4:fd0535fcddadbe644fe71bd4da86eaf52407024b045f348582fe322462c37d72",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:5:7f616d4fa14f630f8760481e7dfb09a47b18d76551a0b2b6da038b88b6c65b4a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:6:af8fd23707ad5087e05d154e79a7123cdb308aa43cae2ed1dff8acce2bd48200",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:7:49b85a3e7ffe7ed6771794229fb26907f9cef73494b30139a8cf36b4688b4876",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:8:e5b730cb778377d380cc4d6d781200b552ff56facd66df5788d70baab5c7b8a6",
            "generated_by": "g6",
            "killed": true,
            "predicate": "chain",
            "seq": 34
          },
          {
            "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
            "control_id": "chain:second_route:mutant:9:e5d8a282d8d41de8e2afa9627013626d10374706c567f5db8de71d215d1593cf",
            "generated_by": "g6",
            "killed": false,
            "predicate": "chain",
            "seq": 34
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 35,
        "predicates": [
          "chain"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "closed_form:known",
        "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
        "controls": [
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:0:b94d0d075632070657650da31566dff9fa5b541e1b53f42f48aa3371d3204efe",
            "generated_by": "g6",
            "killed": false,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:1:02d77a66947ec300d3369d35417238a65af837959deab939393c673fe00250a8",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:2:4b4433f5cde049001db377a52d482edf5083c2ef71dac42564263e288244d65f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:3:64477ec96a8d15c5cf529f1a7f40dfd7c71d5a1cd0307786c0d783333e07fdfd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:4:daa97a84e771f574173989ccc21040f70899d7a0d1ca4c57bf7d60abadb07c11",
            "generated_by": "g6",
            "killed": false,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:5:23906dd5d9988b81d96d239958a123d0fcc8ae0ce3aa488e4c174028601002b8",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:6:fe540860be69e75ca2a98b845fb514e3964565c3e89771c68048f782a52435f2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:7:be6e054ead3584a8f78f8b7a21687d5f5ecf8ee963ed4dd48ed4d0c0fa27259b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
            "control_id": "closed_form:known:mutant:8:b60f5869068b766164b6196974e438dc9e2afe9bf55d6f1afbd305fccfd90c45",
            "generated_by": "g6",
            "killed": false,
            "predicate": "closed_form",
            "seq": 37
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 38,
        "predicates": [
          "closed_form"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "closed_form:second_route",
        "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
        "controls": [
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:0:b94d0d075632070657650da31566dff9fa5b541e1b53f42f48aa3371d3204efe",
            "generated_by": "g6",
            "killed": false,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:1:02d77a66947ec300d3369d35417238a65af837959deab939393c673fe00250a8",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:2:4b4433f5cde049001db377a52d482edf5083c2ef71dac42564263e288244d65f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:3:64477ec96a8d15c5cf529f1a7f40dfd7c71d5a1cd0307786c0d783333e07fdfd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:4:daa97a84e771f574173989ccc21040f70899d7a0d1ca4c57bf7d60abadb07c11",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:5:23906dd5d9988b81d96d239958a123d0fcc8ae0ce3aa488e4c174028601002b8",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:6:fe540860be69e75ca2a98b845fb514e3964565c3e89771c68048f782a52435f2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:7:be6e054ead3584a8f78f8b7a21687d5f5ecf8ee963ed4dd48ed4d0c0fa27259b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          },
          {
            "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
            "control_id": "closed_form:second_route:mutant:8:b60f5869068b766164b6196974e438dc9e2afe9bf55d6f1afbd305fccfd90c45",
            "generated_by": "g6",
            "killed": true,
            "predicate": "closed_form",
            "seq": 37
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 38,
        "predicates": [
          "closed_form"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "distance:known",
        "check_sha": "343df38c5f2673a503c5eb2dccd985a939706b0b8ce1576990d7301732eb286b",
        "controls": [
          {
            "check_sha": "343df38c5f2673a503c5eb2dccd985a939706b0b8ce1576990d7301732eb286b",
            "control_id": "distance:known:mutant:0:d05d63a8908131ec820bbb75e38f404d13dc73934bfcaf3c9e593cf110295070",
            "generated_by": "g6",
            "killed": true,
            "predicate": "distance",
            "seq": 40
          },
          {
            "check_sha": "343df38c5f2673a503c5eb2dccd985a939706b0b8ce1576990d7301732eb286b",
            "control_id": "distance:known:mutant:1:d058a37589abb60b48e0f1cd953a64b5cd9a99fce402daf44c685f2000e06f7a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "distance",
            "seq": 40
          },
          {
            "check_sha": "343df38c5f2673a503c5eb2dccd985a939706b0b8ce1576990d7301732eb286b",
            "control_id": "distance:known:mutant:2:0fe3ff731ca76c5b71632e333f0ee141681ca23aa52aa5adfcd35d7e03d33c1e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "distance",
            "seq": 40
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 41,
        "predicates": [
          "distance"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "distance:second_route",
        "check_sha": "703973a6ac4e602cd351494b5773f52104082374da7300474a3999af1dd74e97",
        "controls": [
          {
            "check_sha": "703973a6ac4e602cd351494b5773f52104082374da7300474a3999af1dd74e97",
            "control_id": "distance:second_route:mutant:0:d05d63a8908131ec820bbb75e38f404d13dc73934bfcaf3c9e593cf110295070",
            "generated_by": "g6",
            "killed": true,
            "predicate": "distance",
            "seq": 40
          },
          {
            "check_sha": "703973a6ac4e602cd351494b5773f52104082374da7300474a3999af1dd74e97",
            "control_id": "distance:second_route:mutant:1:d058a37589abb60b48e0f1cd953a64b5cd9a99fce402daf44c685f2000e06f7a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "distance",
            "seq": 40
          },
          {
            "check_sha": "703973a6ac4e602cd351494b5773f52104082374da7300474a3999af1dd74e97",
            "control_id": "distance:second_route:mutant:2:0fe3ff731ca76c5b71632e333f0ee141681ca23aa52aa5adfcd35d7e03d33c1e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "distance",
            "seq": 40
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 41,
        "predicates": [
          "distance"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "euler:known",
        "check_sha": "8f2c304cc80e02b220c30b19f53fe8171deb62144f34f8a35b8a903cfab27f22",
        "controls": [
          {
            "check_sha": "8f2c304cc80e02b220c30b19f53fe8171deb62144f34f8a35b8a903cfab27f22",
            "control_id": "euler:known:mutant:0:cb4087ad112ae1c27d3f7165b219454f42ac353ffd179b315cf010de015355d4",
            "generated_by": "g6",
            "killed": false,
            "predicate": "euler",
            "seq": 43
          },
          {
            "check_sha": "8f2c304cc80e02b220c30b19f53fe8171deb62144f34f8a35b8a903cfab27f22",
            "control_id": "euler:known:mutant:1:dda95a4e9911fdec4ceed2b6b3eaa28d5ab5a7c42af5b7104bf7f8f9d56c6a17",
            "generated_by": "g6",
            "killed": true,
            "predicate": "euler",
            "seq": 43
          },
          {
            "check_sha": "8f2c304cc80e02b220c30b19f53fe8171deb62144f34f8a35b8a903cfab27f22",
            "control_id": "euler:known:mutant:2:144574eff93630570d4794ce620fd73334b75e5f289002683b43e896b462ad17",
            "generated_by": "g6",
            "killed": false,
            "predicate": "euler",
            "seq": 43
          },
          {
            "check_sha": "8f2c304cc80e02b220c30b19f53fe8171deb62144f34f8a35b8a903cfab27f22",
            "control_id": "euler:known:mutant:3:3c9807e7408bcee58ed3489f9bc1dc8b873093f3358f3bdd1e584ab2dfac0b83",
            "generated_by": "g6",
            "killed": false,
            "predicate": "euler",
            "seq": 43
          },
          {
            "check_sha": "8f2c304cc80e02b220c30b19f53fe8171deb62144f34f8a35b8a903cfab27f22",
            "control_id": "euler:known:mutant:4:d8005b9a5eba627b5e5186aba5938abe0f583559a3a95a415af27484546bc9e1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "euler",
            "seq": 43
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 44,
        "predicates": [
          "euler"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "euler:second_route",
        "check_sha": "ab35a6f2314cfd3c24561686f0c1c4d4a6b8c72cf7a1d816a5d2f0d716825960",
        "controls": [
          {
            "check_sha": "ab35a6f2314cfd3c24561686f0c1c4d4a6b8c72cf7a1d816a5d2f0d716825960",
            "control_id": "euler:second_route:mutant:0:cb4087ad112ae1c27d3f7165b219454f42ac353ffd179b315cf010de015355d4",
            "generated_by": "g6",
            "killed": false,
            "predicate": "euler",
            "seq": 43
          },
          {
            "check_sha": "ab35a6f2314cfd3c24561686f0c1c4d4a6b8c72cf7a1d816a5d2f0d716825960",
            "control_id": "euler:second_route:mutant:1:dda95a4e9911fdec4ceed2b6b3eaa28d5ab5a7c42af5b7104bf7f8f9d56c6a17",
            "generated_by": "g6",
            "killed": true,
            "predicate": "euler",
            "seq": 43
          },
          {
            "check_sha": "ab35a6f2314cfd3c24561686f0c1c4d4a6b8c72cf7a1d816a5d2f0d716825960",
            "control_id": "euler:second_route:mutant:2:144574eff93630570d4794ce620fd73334b75e5f289002683b43e896b462ad17",
            "generated_by": "g6",
            "killed": true,
            "predicate": "euler",
            "seq": 43
          },
          {
            "check_sha": "ab35a6f2314cfd3c24561686f0c1c4d4a6b8c72cf7a1d816a5d2f0d716825960",
            "control_id": "euler:second_route:mutant:3:3c9807e7408bcee58ed3489f9bc1dc8b873093f3358f3bdd1e584ab2dfac0b83",
            "generated_by": "g6",
            "killed": true,
            "predicate": "euler",
            "seq": 43
          },
          {
            "check_sha": "ab35a6f2314cfd3c24561686f0c1c4d4a6b8c72cf7a1d816a5d2f0d716825960",
            "control_id": "euler:second_route:mutant:4:d8005b9a5eba627b5e5186aba5938abe0f583559a3a95a415af27484546bc9e1",
            "generated_by": "g6",
            "killed": true,
            "predicate": "euler",
            "seq": 43
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 44,
        "predicates": [
          "euler"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "force_tolerance:known",
        "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
        "controls": [
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:removal:0:3361848397eeed48a7a98654df2eed14afb9c5549bb6cfbd438fc2097843b4bf",
            "generated_by": "g6",
            "killed": true,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:1:96444fd63386cf6d4abc15c5011b92352a8c32dfb5a4c4a96e90f73e3b5ce9a3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:2:0a168ed61775d5c9e3c6798ae136d0abaf7786af364bcb86dfe01b71bb5dd605",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:3:e39711f507a5a98df3330d39c828356225c6fe502f632f54c67500d31a58b29d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:4:62389f8a7f781790b9427f279177e7bd9eae52e517015e450233744b3fe6ba9b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:5:e72cff5595eacc469336b0b2b01939124daf0fb386b7492c2ba4a977f443edc7",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:6:17aa23a7e614ea8f8a210b08ade76693cf523c703eaacdf7dcad3e0920dbfccc",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:7:5b2cb49e48e67e60e203578c1c55edfebcd3efd4712636d8c2d8b9d3a8c62cc6",
            "generated_by": "g6",
            "killed": true,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:8:03ee33d0d6ce6c39e31803e38a5c1000a3e9fdabf11c03829f9b348b48d8b807",
            "generated_by": "g6",
            "killed": true,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:9:484ea3b8dd356dc6a51e574078600d6f733a656c3595eb77ddf905a773848d8d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:10:9eec894f3ff2000d8d07ec4c3426c3ea1f6a4d0823a5a17d55d32385cc41bb81",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:11:849be4a179a552b5f41751ff59799b9354d05ad11289d8cf568078284884e6a5",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:boundary:12:3e8745edde66f434394bf345413956bc97dac7e0af4e86d936e5cf749a630f48",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:13:66c2e970791e2b339e29c76f38ae1e581d36d70e139932aab92b84bfb195d468",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:14:cc29d1b14fb5408b09a09cc977d9ae4dfa9247f26214d12a748d35b1584bc611",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:15:04bcdbbf3b8372a0e5b5ed0a1ab0c6e8a1a44939705d1901f6f88946b8e0188f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:16:03a75ea23ac82de3f39471b11ee0f9a6abebeabc1b0457401b6ef2d8ef9612bd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:17:7989fcf2b23315186a4b7968dc4b341b121f55240ae11b201f804a98e3cb942e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:18:8cf808a4795ade7d1caef1b2fdf4ddbb6b659fab977ce27786f0433268c7c4bf",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:19:9d6c7dc1b68bfdaf998c4a8d09c88703133954a1a099459eeca93a3dbd5f5192",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:20:a4a8b9df33cda9a89b66edf8aff00b9ac7d9f85b7e769ddb75fc7e75c3748489",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          },
          {
            "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
            "control_id": "force_tolerance:known:mutant:21:d4cba59c78265c877422315b9fa8a3947ac4e660a83af3164b903a0915cff20d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "force_tolerance",
            "seq": 46
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "force_tolerance"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "friction:known",
        "check_sha": "a77dba4906e0b3815d9e37a1b327cbcf33df75b981269d9629dd1afbda6d968c",
        "controls": [
          {
            "check_sha": "a77dba4906e0b3815d9e37a1b327cbcf33df75b981269d9629dd1afbda6d968c",
            "control_id": "friction:known:mutant:0:f896ef4acb6ea2a93ffa96498c5b87b78b77b815d5bb0a57c1810e35c5e15eb3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "a77dba4906e0b3815d9e37a1b327cbcf33df75b981269d9629dd1afbda6d968c",
            "control_id": "friction:known:mutant:1:f91787c1637a20ac9c5911c24c556e2c14f2e41b5ead4affcaec6749d61405e1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "a77dba4906e0b3815d9e37a1b327cbcf33df75b981269d9629dd1afbda6d968c",
            "control_id": "friction:known:mutant:2:95343a7390fde0e7f0d32bd1b3ad0d9ed0f3d323e4fdcf1d066c4bdc8db1951b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "a77dba4906e0b3815d9e37a1b327cbcf33df75b981269d9629dd1afbda6d968c",
            "control_id": "friction:known:mutant:3:c0dae9e434e05619e6ecd59a4478c9f0cd09a46a82cd82b22b3650715e6c5d9a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "a77dba4906e0b3815d9e37a1b327cbcf33df75b981269d9629dd1afbda6d968c",
            "control_id": "friction:known:mutant:4:51c81353c97ee5ad051a464b8ba45ac51bb47c1979b50ec390f4e5d0ca096b65",
            "generated_by": "g6",
            "killed": true,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "a77dba4906e0b3815d9e37a1b327cbcf33df75b981269d9629dd1afbda6d968c",
            "control_id": "friction:known:mutant:5:2e23c8b1a2184da2cc25e0db09b865b88b4e185285927d98591f73c31c03c6b3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "friction",
            "seq": 49
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 50,
        "predicates": [
          "friction"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "friction:second_route",
        "check_sha": "d47077fe0276d1ddfc888d9d546a0e2ba15e61db9dfdf39fceeeb195c25c6414",
        "controls": [
          {
            "check_sha": "d47077fe0276d1ddfc888d9d546a0e2ba15e61db9dfdf39fceeeb195c25c6414",
            "control_id": "friction:second_route:mutant:0:f896ef4acb6ea2a93ffa96498c5b87b78b77b815d5bb0a57c1810e35c5e15eb3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "d47077fe0276d1ddfc888d9d546a0e2ba15e61db9dfdf39fceeeb195c25c6414",
            "control_id": "friction:second_route:mutant:1:f91787c1637a20ac9c5911c24c556e2c14f2e41b5ead4affcaec6749d61405e1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "d47077fe0276d1ddfc888d9d546a0e2ba15e61db9dfdf39fceeeb195c25c6414",
            "control_id": "friction:second_route:mutant:2:95343a7390fde0e7f0d32bd1b3ad0d9ed0f3d323e4fdcf1d066c4bdc8db1951b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "d47077fe0276d1ddfc888d9d546a0e2ba15e61db9dfdf39fceeeb195c25c6414",
            "control_id": "friction:second_route:mutant:3:c0dae9e434e05619e6ecd59a4478c9f0cd09a46a82cd82b22b3650715e6c5d9a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "d47077fe0276d1ddfc888d9d546a0e2ba15e61db9dfdf39fceeeb195c25c6414",
            "control_id": "friction:second_route:mutant:4:51c81353c97ee5ad051a464b8ba45ac51bb47c1979b50ec390f4e5d0ca096b65",
            "generated_by": "g6",
            "killed": true,
            "predicate": "friction",
            "seq": 49
          },
          {
            "check_sha": "d47077fe0276d1ddfc888d9d546a0e2ba15e61db9dfdf39fceeeb195c25c6414",
            "control_id": "friction:second_route:mutant:5:2e23c8b1a2184da2cc25e0db09b865b88b4e185285927d98591f73c31c03c6b3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "friction",
            "seq": 49
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 50,
        "predicates": [
          "friction"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "rrt:known",
        "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
        "controls": [
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:0:2b487accf626edd6c27718a0a2073a6be091eb2acc02a9bacf7c1d31fc54d74b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:1:2dee8accf8e23a8257fd44e00211ccc3414c5c5f0f93866a712873e4eeb3fe2c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:2:14135f96c9b9cb3f00397c40edf5ebfc64a1f3425c9ec1ded9f9ba63daa0c0e5",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:3:957db8a7af850a7b98556792084fb67180ba9efd3ec4b8b8310ac2ccd7a471f3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:4:3d10b208c0b8d250a1ea5aaea9e2971c00130986d749f26a7dc0b30809cc6f09",
            "generated_by": "g6",
            "killed": true,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:5:b5aa6a6343213d355a675072a8030ef3c847e83703c60f3615b339e973b1a6ac",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:6:8ad5fff96b5eefcc38712b3bb5452cf1fbf75ff42a56c021ad03615fa7989bb3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:7:ae1252f5491558c61139247e33895aa89f8b7f529681f50e9ef3ef0e3c68c9f6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:8:566206e6641a16539ba35b6b8fcd9740e51181ef72967124be6f62c9e84b13af",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:9:0f48a73b14195e5d0f3f92f4108f73ee737a7a7e98c82dc1b32f6ae5806e6e07",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:10:abccf07700e046c2b3c98947e40f42dce1178a7382c648f551e638ccc8327b34",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
            "control_id": "rrt:known:mutant:11:91efccc07ca92d9858cf24e1ca1fb6e2e83b7458ce584a2bbfd3ff828acdfcd4",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 53,
        "predicates": [
          "rrt"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "rrt:second_route",
        "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
        "controls": [
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:0:2b487accf626edd6c27718a0a2073a6be091eb2acc02a9bacf7c1d31fc54d74b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:1:2dee8accf8e23a8257fd44e00211ccc3414c5c5f0f93866a712873e4eeb3fe2c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:2:14135f96c9b9cb3f00397c40edf5ebfc64a1f3425c9ec1ded9f9ba63daa0c0e5",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:3:957db8a7af850a7b98556792084fb67180ba9efd3ec4b8b8310ac2ccd7a471f3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:4:3d10b208c0b8d250a1ea5aaea9e2971c00130986d749f26a7dc0b30809cc6f09",
            "generated_by": "g6",
            "killed": true,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:5:b5aa6a6343213d355a675072a8030ef3c847e83703c60f3615b339e973b1a6ac",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:6:8ad5fff96b5eefcc38712b3bb5452cf1fbf75ff42a56c021ad03615fa7989bb3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:7:ae1252f5491558c61139247e33895aa89f8b7f529681f50e9ef3ef0e3c68c9f6",
            "generated_by": "g6",
            "killed": true,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:8:566206e6641a16539ba35b6b8fcd9740e51181ef72967124be6f62c9e84b13af",
            "generated_by": "g6",
            "killed": true,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:9:0f48a73b14195e5d0f3f92f4108f73ee737a7a7e98c82dc1b32f6ae5806e6e07",
            "generated_by": "g6",
            "killed": true,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:10:abccf07700e046c2b3c98947e40f42dce1178a7382c648f551e638ccc8327b34",
            "generated_by": "g6",
            "killed": false,
            "predicate": "rrt",
            "seq": 52
          },
          {
            "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
            "control_id": "rrt:second_route:mutant:11:91efccc07ca92d9858cf24e1ca1fb6e2e83b7458ce584a2bbfd3ff828acdfcd4",
            "generated_by": "g6",
            "killed": true,
            "predicate": "rrt",
            "seq": 52
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 53,
        "predicates": [
          "rrt"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "swept_arm:known",
        "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
        "controls": [
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:0:3b5bcd59effa5988a437a93faf1098559e6e04ead057439038d7eeb5707931a3",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:1:be54053a3fa4c2e585a4091dc204e873a07d708b3a66eab482f396ae0b8bd6b5",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:2:40ea01295b5f9610ac8e8e17d5775381386113a30dca8cca07048b832953048a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:3:38b114a82cc85ad8bd68b2984ea66b829c911e55d2a2682e0595212c94b72d37",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:4:916f2e1de41effa20cfb031ea0005de1a4fd7396315b5f6432b0e42457fd2937",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:5:41de6de303f911f994641c6511245b24e94db5c52d1954bdf859dc90bbcd845e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:6:d2c384575fba2840c12d754769dbf9ec61d2890280c4d08f3d24a4085aa4d91a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:7:507a53ba54ef50baf587c853e160108c6d0ce0ce82e8fc0f85a1d4a6817bb2fd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:8:addcb3639a970e416a7a9ac4264ce4a1d08f3cb5bd0564bbc22128217219eb0f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:9:0ca7be83278ed36d921195b844172388d10dad269e554926dbb37b47c0f3073a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:10:53312eb70a33ac446fa58011b6eccf02250ed829083048722b4b720c964f86f6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
            "control_id": "swept_arm:known:mutant:11:bae9d62683d5bbce9b981cc9004de2e16e876d71394f05b2f24629af3da89738",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 56,
        "predicates": [
          "swept_arm"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "swept_arm:second_route",
        "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
        "controls": [
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:0:3b5bcd59effa5988a437a93faf1098559e6e04ead057439038d7eeb5707931a3",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:1:be54053a3fa4c2e585a4091dc204e873a07d708b3a66eab482f396ae0b8bd6b5",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:2:40ea01295b5f9610ac8e8e17d5775381386113a30dca8cca07048b832953048a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:3:38b114a82cc85ad8bd68b2984ea66b829c911e55d2a2682e0595212c94b72d37",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:4:916f2e1de41effa20cfb031ea0005de1a4fd7396315b5f6432b0e42457fd2937",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:5:41de6de303f911f994641c6511245b24e94db5c52d1954bdf859dc90bbcd845e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:6:d2c384575fba2840c12d754769dbf9ec61d2890280c4d08f3d24a4085aa4d91a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:7:507a53ba54ef50baf587c853e160108c6d0ce0ce82e8fc0f85a1d4a6817bb2fd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:8:addcb3639a970e416a7a9ac4264ce4a1d08f3cb5bd0564bbc22128217219eb0f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:9:0ca7be83278ed36d921195b844172388d10dad269e554926dbb37b47c0f3073a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:10:53312eb70a33ac446fa58011b6eccf02250ed829083048722b4b720c964f86f6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          },
          {
            "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
            "control_id": "swept_arm:second_route:mutant:11:bae9d62683d5bbce9b981cc9004de2e16e876d71394f05b2f24629af3da89738",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_arm",
            "seq": 55
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 56,
        "predicates": [
          "swept_arm"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "swept_point:known",
        "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
        "controls": [
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:0:9a95e4cffe871001f1007c002908880ec853d937f76a5ddb70f571cab4a4bd63",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:1:3c78101cd8938eb75c57372606ca2a8f372b50f78def11d4646b01d6b98c875f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:2:23f6721219a9e4c2b1a18b3c54f95725b484e213312e079b8b31948b265fc40f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:3:b9268b75ac31196f56b76d7a519abd45da9b73a456fab66b0c8ab6445c7cf31e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:4:c095c8f6c6a74f17bd4ef5409dc8dff76a7a7f583090efade5ae9b06831db6d2",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:5:84e9afbfe08995ad87b71caa1d10772d213c7963e93d2b4bc580a7efd93ee218",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:6:f5e7c44ff2c9ddb7477df79ada3b44c7dacdc320cb39b56d265332a4d8b6df1a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:7:a53049f2b31f23553a4ea1e2cd671165fa4538923058a73d6e01e9d11ef02eec",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:8:91c630ee5411f89d63f268a8fbc8357d49031496d1a3e9988dbed5841ab6c11a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:9:8769838597e00e873115fc84cea09467ffc3f5a8bb7a48dec95097bd84dbe64b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:10:7c7cd18a31f68dcebaba07a947533a4a574b335952efccca5bb456d4b89d3103",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
            "control_id": "swept_point:known:mutant:11:59efe186867c20e5eea4c8ff9af1997e88ca870304a3809ac69691dd49b72607",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 59,
        "predicates": [
          "swept_point"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "swept_point:second_route",
        "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
        "controls": [
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:0:9a95e4cffe871001f1007c002908880ec853d937f76a5ddb70f571cab4a4bd63",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:1:3c78101cd8938eb75c57372606ca2a8f372b50f78def11d4646b01d6b98c875f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:2:23f6721219a9e4c2b1a18b3c54f95725b484e213312e079b8b31948b265fc40f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:3:b9268b75ac31196f56b76d7a519abd45da9b73a456fab66b0c8ab6445c7cf31e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:4:c095c8f6c6a74f17bd4ef5409dc8dff76a7a7f583090efade5ae9b06831db6d2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:5:84e9afbfe08995ad87b71caa1d10772d213c7963e93d2b4bc580a7efd93ee218",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:6:f5e7c44ff2c9ddb7477df79ada3b44c7dacdc320cb39b56d265332a4d8b6df1a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:7:a53049f2b31f23553a4ea1e2cd671165fa4538923058a73d6e01e9d11ef02eec",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:8:91c630ee5411f89d63f268a8fbc8357d49031496d1a3e9988dbed5841ab6c11a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:9:8769838597e00e873115fc84cea09467ffc3f5a8bb7a48dec95097bd84dbe64b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:10:7c7cd18a31f68dcebaba07a947533a4a574b335952efccca5bb456d4b89d3103",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          },
          {
            "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
            "control_id": "swept_point:second_route:mutant:11:59efe186867c20e5eea4c8ff9af1997e88ca870304a3809ac69691dd49b72607",
            "generated_by": "g6",
            "killed": true,
            "predicate": "swept_point",
            "seq": 58
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 59,
        "predicates": [
          "swept_point"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "tolerance:known",
        "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
        "controls": [
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:removal:0:cc3ba9f3e5980db07ed352f2d836e8aa22db34fe8518a602dfb6a1b2c3946ebe",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:1:b9268b75ac31196f56b76d7a519abd45da9b73a456fab66b0c8ab6445c7cf31e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:2:8769838597e00e873115fc84cea09467ffc3f5a8bb7a48dec95097bd84dbe64b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:3:1e9799c564ae4148c2788b87e52f879250526d67bfd5902a1b3c4739a044e58a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:4:c80c7c449a9d1ca0d25e4242f5496d8004865d07d17b37988dcc94ad1668fdaf",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:5:eb0dc3ca85533eae9a317e2efa8d4224de8fd00c14a0a8cc714234b21658e01e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:6:ac636be7c4aa869a50d353bd9d272183965eeea75d080b35465f7c2df985eea8",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:7:815bf17a85e53551fc571ca5e41e2723d86bf4762e051556a1573fde24b994a2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:8:ea92d382ca27663f2c6edf0b459a33362874fd6da03b4b36d4f09a1588dfed0d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:9:e0bcd51972bc7d6d7585b06533d3bea532016aa7320a4427efe143bfade8bde6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:10:c2ff42bf87e4889ba492f544398b9685b92a568d16083c1a052006c31ada45ae",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:11:677100dc25edd839688e733e734396acb0110e5ec522614cecf502a91fe7717b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:boundary:12:f8b0c9e51cda6a9e551da3e5988db6dbf01e0c80a3fd63ea04820436a13b18f9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:13:9a95e4cffe871001f1007c002908880ec853d937f76a5ddb70f571cab4a4bd63",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:14:3c78101cd8938eb75c57372606ca2a8f372b50f78def11d4646b01d6b98c875f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:15:23f6721219a9e4c2b1a18b3c54f95725b484e213312e079b8b31948b265fc40f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:16:c095c8f6c6a74f17bd4ef5409dc8dff76a7a7f583090efade5ae9b06831db6d2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:17:84e9afbfe08995ad87b71caa1d10772d213c7963e93d2b4bc580a7efd93ee218",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:18:f5e7c44ff2c9ddb7477df79ada3b44c7dacdc320cb39b56d265332a4d8b6df1a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:19:a53049f2b31f23553a4ea1e2cd671165fa4538923058a73d6e01e9d11ef02eec",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:20:91c630ee5411f89d63f268a8fbc8357d49031496d1a3e9988dbed5841ab6c11a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:21:7c7cd18a31f68dcebaba07a947533a4a574b335952efccca5bb456d4b89d3103",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          },
          {
            "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
            "control_id": "tolerance:known:mutant:22:59efe186867c20e5eea4c8ff9af1997e88ca870304a3809ac69691dd49b72607",
            "generated_by": "g6",
            "killed": false,
            "predicate": "tolerance",
            "seq": 61
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "tolerance"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "work_bound:known",
        "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
        "controls": [
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:removal:0:477b635ecf1661a07b11dbfafbc63b2ba6555a143e7081372fd7a07e4de8e384",
            "generated_by": "g6",
            "killed": true,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:1:d2c384575fba2840c12d754769dbf9ec61d2890280c4d08f3d24a4085aa4d91a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:2:addcb3639a970e416a7a9ac4264ce4a1d08f3cb5bd0564bbc22128217219eb0f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:3:18b8bfed6b554e97646adf978c75631e6512f5fb0a97fd6fc3435bcd0d0e902d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:4:b23a642795dab4f21ca3695459470820a1f4bede54010ccc8606af8fada112a9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:5:53312eb70a33ac446fa58011b6eccf02250ed829083048722b4b720c964f86f6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:6:5a45b18ff31cc2b1f3a39c9502475903e54cbab323bbcbdd92c87f3b2b1c3122",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:7:20eec49c98c260ce285be145cd38626043a74df7462fc72bfdb2ee14c39257fa",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:8:0034e665151033fbd415c93b97c656eebf6a4300c1ee08c902794ee715f3cbab",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:boundary:9:23fa5d9148914f58e70dc6ead8477725ee245a588b181c4ff187edccb5348313",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:10:3b5bcd59effa5988a437a93faf1098559e6e04ead057439038d7eeb5707931a3",
            "generated_by": "g6",
            "killed": true,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:11:be54053a3fa4c2e585a4091dc204e873a07d708b3a66eab482f396ae0b8bd6b5",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:12:40ea01295b5f9610ac8e8e17d5775381386113a30dca8cca07048b832953048a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:13:38b114a82cc85ad8bd68b2984ea66b829c911e55d2a2682e0595212c94b72d37",
            "generated_by": "g6",
            "killed": true,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:14:916f2e1de41effa20cfb031ea0005de1a4fd7396315b5f6432b0e42457fd2937",
            "generated_by": "g6",
            "killed": true,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:15:41de6de303f911f994641c6511245b24e94db5c52d1954bdf859dc90bbcd845e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:16:507a53ba54ef50baf587c853e160108c6d0ce0ce82e8fc0f85a1d4a6817bb2fd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:17:0ca7be83278ed36d921195b844172388d10dad269e554926dbb37b47c0f3073a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          },
          {
            "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
            "control_id": "work_bound:known:mutant:18:bae9d62683d5bbce9b981cc9004de2e16e876d71394f05b2f24629af3da89738",
            "generated_by": "g6",
            "killed": false,
            "predicate": "work_bound",
            "seq": 64
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "work_bound"
        ]
      }
    ],
    "cost_cents": null,
    "decisions": [],
    "digest": "4e8f80ba5ce2589d728466149f0f47b8acefff15624793f174fb2c245bf0a3a8",
    "formal": [],
    "gaps": [
      [
        "predicate:a_star",
        "not_grounded:a_star:known:evidence_kind,frozen_after_artifact;not_grounded:a_star:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:average_speed",
        "not_grounded:average_speed:known:evidence_kind,frozen_after_artifact;not_grounded:average_speed:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:bounds",
        "not_grounded:bounds:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:chain",
        "not_grounded:chain:known:evidence_kind,frozen_after_artifact;not_grounded:chain:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:closed_form",
        "not_grounded:closed_form:known:evidence_kind,frozen_after_artifact;not_grounded:closed_form:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:distance",
        "not_grounded:distance:known:evidence_kind,frozen_after_artifact;not_grounded:distance:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:euler",
        "not_grounded:euler:known:evidence_kind,frozen_after_artifact;not_grounded:euler:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:force_tolerance",
        "not_grounded:force_tolerance:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:friction",
        "not_grounded:friction:known:evidence_kind,frozen_after_artifact;not_grounded:friction:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:rrt",
        "not_grounded:rrt:known:evidence_kind,frozen_after_artifact;not_grounded:rrt:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:swept_arm",
        "not_grounded:swept_arm:known:evidence_kind,frozen_after_artifact;not_grounded:swept_arm:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:swept_point",
        "not_grounded:swept_point:known:evidence_kind,frozen_after_artifact;not_grounded:swept_point:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:tolerance",
        "not_grounded:tolerance:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:work_bound",
        "not_grounded:work_bound:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "gate:context_only:friction",
        "human_decision_missing"
      ]
    ],
    "gates": [
      "context_only:friction"
    ],
    "mission_sha": "21bc1cb4e0ad77d58989763fbab9b6489a2cee8d86bd4553bd230c1a58bb899d",
    "obligations": [],
    "predicates": [
      {
        "caveats": [],
        "predicate": "a_star",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "average_speed",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "bounds",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "chain",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "closed_form",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "distance",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "euler",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "force_tolerance",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "friction",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "rrt",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "swept_arm",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "swept_point",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "tolerance",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "work_bound",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      }
    ],
    "producer": "the embodied family build (Codex)",
    "receipts": [
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "a_star:known",
        "check_sha": "2a0e8e2400340c493b25addc0965e54045331b3fa0f6cf63756af7cc3a845b1b",
        "receipt_id": "a_star:known:receipt",
        "result": "pass",
        "seq": 27
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "a_star:second_route",
        "check_sha": "c916dfa7671502f79e72038aff9bd026cbb50c5f7f11b3dc61eea6a17a0885b8",
        "receipt_id": "a_star:second_route:receipt",
        "result": "pass",
        "seq": 27
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "average_speed:known",
        "check_sha": "415f7c442d35a43e84fa2e28b7e16377c95cac88658ba6a3b918bbbef680fcf5",
        "receipt_id": "average_speed:known:receipt",
        "result": "pass",
        "seq": 30
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "average_speed:second_route",
        "check_sha": "586ffbad5a343c093b3509682a69a0a67ab7bb50b9ce583491f7084bcbe713fa",
        "receipt_id": "average_speed:second_route:receipt",
        "result": "pass",
        "seq": 30
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "bounds:known",
        "check_sha": "efe0a214790a2baa95191849d8e397cf092fcbcdf009a96a7c98974f8cff623e",
        "receipt_id": "bounds:known:receipt",
        "result": "pass",
        "seq": 33
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "chain:known",
        "check_sha": "4946a12e2b6c993a4dc9e1cbe6ce6f1163777efb7cbddb6a2421fcb75157d458",
        "receipt_id": "chain:known:receipt",
        "result": "pass",
        "seq": 36
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "chain:second_route",
        "check_sha": "726fd458c51b5f7cf057eb896d6c82e442ed7ae56bedcacbe44a70f08d2d2eca",
        "receipt_id": "chain:second_route:receipt",
        "result": "pass",
        "seq": 36
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "closed_form:known",
        "check_sha": "2357f9d0e85136f305323e6736360cfd41007dc26db5627593854f593b54aef8",
        "receipt_id": "closed_form:known:receipt",
        "result": "pass",
        "seq": 39
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "closed_form:second_route",
        "check_sha": "fb9e32e4bece04fc39388f8a586e07691ab052bbb5b82806851c65272104cb03",
        "receipt_id": "closed_form:second_route:receipt",
        "result": "pass",
        "seq": 39
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "distance:known",
        "check_sha": "343df38c5f2673a503c5eb2dccd985a939706b0b8ce1576990d7301732eb286b",
        "receipt_id": "distance:known:receipt",
        "result": "pass",
        "seq": 42
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "distance:second_route",
        "check_sha": "703973a6ac4e602cd351494b5773f52104082374da7300474a3999af1dd74e97",
        "receipt_id": "distance:second_route:receipt",
        "result": "pass",
        "seq": 42
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "euler:known",
        "check_sha": "8f2c304cc80e02b220c30b19f53fe8171deb62144f34f8a35b8a903cfab27f22",
        "receipt_id": "euler:known:receipt",
        "result": "pass",
        "seq": 45
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "euler:second_route",
        "check_sha": "ab35a6f2314cfd3c24561686f0c1c4d4a6b8c72cf7a1d816a5d2f0d716825960",
        "receipt_id": "euler:second_route:receipt",
        "result": "pass",
        "seq": 45
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "force_tolerance:known",
        "check_sha": "bed814168c39e31f8e48ff26cf70f1e4caa382934edd3c9ec6f3628f939a74ae",
        "receipt_id": "force_tolerance:known:receipt",
        "result": "pass",
        "seq": 48
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "friction:known",
        "check_sha": "a77dba4906e0b3815d9e37a1b327cbcf33df75b981269d9629dd1afbda6d968c",
        "receipt_id": "friction:known:receipt",
        "result": "pass",
        "seq": 51
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "friction:second_route",
        "check_sha": "d47077fe0276d1ddfc888d9d546a0e2ba15e61db9dfdf39fceeeb195c25c6414",
        "receipt_id": "friction:second_route:receipt",
        "result": "pass",
        "seq": 51
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "rrt:known",
        "check_sha": "04a14716bee52e7cc4e5581afb1a952897d49540d83edfc303a98cfd604aa49b",
        "receipt_id": "rrt:known:receipt",
        "result": "pass",
        "seq": 54
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "rrt:second_route",
        "check_sha": "e165072f0f9608661a3a994ffadcbe1347630dd1f79e0eb3e291b291230196d9",
        "receipt_id": "rrt:second_route:receipt",
        "result": "pass",
        "seq": 54
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "swept_arm:known",
        "check_sha": "5dd546eee698941e83d179720d633d9f5c30102b4590ef7e260867f78be38f42",
        "receipt_id": "swept_arm:known:receipt",
        "result": "pass",
        "seq": 57
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "swept_arm:second_route",
        "check_sha": "a1ebb65e99d95b2588d9a52d9cbeb2fcfef81f75ba86f0693a10f96afa7d249c",
        "receipt_id": "swept_arm:second_route:receipt",
        "result": "pass",
        "seq": 57
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "swept_point:known",
        "check_sha": "473d879760bf1b2d7684358aa03258a86a8ca1dbfc7a1bb4c11834e136a11d83",
        "receipt_id": "swept_point:known:receipt",
        "result": "pass",
        "seq": 60
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "swept_point:second_route",
        "check_sha": "dcced5e4a4f03a432a8922e1bfe455e06da4fcd541e4504cfd198048fabbe77c",
        "receipt_id": "swept_point:second_route:receipt",
        "result": "pass",
        "seq": 60
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "tolerance:known",
        "check_sha": "b96cd480cd16942809a7c339f2d3d7dd1a187126d69472b0fbdb1039f9109b72",
        "receipt_id": "tolerance:known:receipt",
        "result": "pass",
        "seq": 63
      },
      {
        "artifact_sha": "325e72ab896f19329195c2816fcdd5d8817ba60cd620f4262b1d7f2571521b05",
        "check_id": "work_bound:known",
        "check_sha": "a1897d619c6c6ae1b8e8adbdcc1061d93680fe50d114f0fb96313abd835e314d",
        "receipt_id": "work_bound:known:receipt",
        "result": "pass",
        "seq": 66
      }
    ],
    "rerun": [],
    "schema": "csir_certificate.v2",
    "solvability": null,
    "standard_sha": "47ce2405fc18ec8f6d0148ccc6ec0afac1f8bfa2dd23ba85d263c3591569610c",
    "state": "qualified-draft",
    "unresolved": [],
    "violations": []
  },
  "not_checked": [
    "Issuer state qualified-draft: these checks were frozen after the code they check existed (a retrofit), so by the issuer's freeze rule they can reach qualified-draft at most. A named gap holds it at qualified-draft at most: the independent reader attested that a clause supports its rule only by its context (read by context only: friction). A second route and invariants check these rules, and no value their source prints, by the independent reader's attestation (property-checked, no printed value: a_star, average_speed, closed_form, distance, euler, rrt, swept_arm, swept_point).",
    "No signed physical-safety review is supplied.",
    "chain is computes on 5.3.4's printed 50-link chain (links of length 10, all angles zero, last point (500,0)), quoted from the page's raw text, where LaTeX2HTML keeps its numbers. Every other LaValle rule is property-checked, because the supplied LaValle pages print no other worked numerical value G6's functions can be run on: no endpoint for Example 3.3, no distance or intersection table, no sampled A-star or RRT path coordinates, and the closed form t^2/2 only as a formula. Each rule is compared with an independent route and the source's invariants on generated and boundary inputs; their known cases are the stated identities (the distance zero where sets meet, 5.3.4's sufficient condition for a free segment, the identity first transform, unit steps) and the case author's arithmetic, none printed by the source. distance is checked on closest_on_segment, the closest point it is measured to, through segment_distance, which calls it.",
    "friction is computes but read by context only (the held copy blanks Equation 6.1; no other text in the owner's corpus prints the law readably with a worked example), so this certificate stays at qualified-draft: OpenStax University Physics 6.2 prints its worked example's 137 N with the crate's 20.0 kg and the coefficient 0.700 in one quote. The held copy does not decode the example's normal force, so the adapter takes it as the printed mass times the book's printed weight of 1.00 kg, 9.80 N (section 5.4), which that quote does not hold. The worked example checks the maximum static friction, not a slip decision; the margin is checked on the case author's arithmetic and generated inputs. Lubricated or fast-sliding surfaces, where the source says the model is not accurate, and how the caller splits the load between contacts are not checked; nor are the caller rules grasp_forces, crush_limit and gripper_force beyond the force_tolerance guard's cases.",
    "swept_arm checks _arm_segment, the stepping walk that applies the per-joint bound, for collisions only. Generated inputs turn a straight arm's first joint through an obstacle, or keep it clear by 5.3.4's condition, and are compared with an independent dense-sampling route. The source's 50-link example exceeds the 12-joint cap and prints no constants, so it is not used. Taking c_i as the outward chain length is G6's derivation; the walk against the workspace walls, segments that move other joints, and work-budget exhaustion beyond the work_bound guard's cases are not checked.",
    "chain compares the tip, and one final link direction, with an independent product of transforms. Arbitrary 3D rotations, prismatic joints, all intermediate links and real robot calibration are not established.",
    "A-star compares returned path length with independent exhaustive Dijkstra on the same bounded grid. RRT compares the documented nearest-vertex variant with an independently written complete-path tree using the same seeded random stream. Infinite-sample density, optimality of RRT and all geometries are not established.",
    "RRT grows at most one step towards each sample per iteration, uses the nearest vertex rather than the nearest point of the swath, and drops an edge that would reach an obstacle: departures from 5.5.1, where every sample becomes a vertex and an edge stops at the obstacle boundary. Neither planner's failure to find a path establishes that no continuous path exists.",
    "Numeric first-contact comparisons include G6's 1e-9 m expansion. The entry's discriminant is computed from the perpendicular offset to the segment's line; the earlier form cancelled near tangency on long segments and missed penetrations of up to about 1.5e-4 m at a half-length of 1e6 m. In 12,000 random near-tangent probes (3,000 at each half-length of 1e3, 1e4, 1e5 and 1e6 m, lines from 1e-10 to 1e-3 m inside the reach) the current form missed none; geometries outside those probes are not established. Endpoint and segment collision measurements are recomputed from returned planner paths; no hardware is operated.",
    "Each guard fires at its threshold, holds just inside it and fires on its recall set; G6's removal of it breaks its firing case, and a seeded change of its threshold or of a comparison at it is caught. What else its code does rests on the independent reader's word (effect_only). Their thresholds (the 1e-9 m and 1e-9 N tolerances, the work bound, the 1,000,000 m range) are G6's own. The two tolerances' recall cases reach their limit only by the tolerance. work_bound's cases pass their own bound to the walk: the comparison is checked at its edge, not WORK_BOUND's value of 2,000,000. tolerance is checked on segment_entry only, not on the arm walk's or the workspace check's own uses of the same constant; force_tolerance on the grasp check's slip, crush and per-contact gripper comparisons, not the total-rated one. The caller rule sizes (the typed input's limits and the planners' defaults) is not checked.",
    "average_speed is the change over a segment divided by its time; (14.15) gives that ratio only as an approximation of the instantaneous rate, so the speed inside a segment can be higher, and that peak is not checked. Average-speed probes force nonzero speeds above a tiny caller limit to expose measured rates; zero speed and non-increasing time have explicit encodings. Acceleration/jerk limits, controller peaks between samples, dynamics, actuator effort, sensor uncertainty and physical certification standards are not checked."
  ],
  "observations": {
    "a_star": {
      "invariants": true,
      "known": [
        {
          "actual": {
            "found": "1",
            "length": "1",
            "violations": "0"
          },
          "expected": {
            "found": "1",
            "length": "1",
            "violations": "0"
          },
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": {
            "found": "1",
            "length": "1",
            "violations": "0"
          },
          "expected": {
            "found": "1",
            "length": "1",
            "violations": "0"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "0.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "0.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "0.000000",
            "length": "0.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "0.000000",
            "length": "0.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.828427",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.828427",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "7.828427",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "7.828427",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.828427",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.828427",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "6.414214",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "6.414214",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "7.414214",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "7.414214",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "6.242641",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "6.242641",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "7.828427",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "7.828427",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.414214",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.414214",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "6.656854",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "6.656854",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "7.071068",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "7.071068",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.414214",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.414214",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "6.656854",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "6.656854",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        }
      ]
    },
    "average_speed": {
      "invariants": true,
      "known": [
        {
          "actual": {
            "speed": "1",
            "timing": "0"
          },
          "expected": {
            "speed": "1",
            "timing": "0"
          },
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": {
            "speed": "1",
            "timing": "0"
          },
          "expected": {
            "speed": "1",
            "timing": "0"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "speed": "0.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "0.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "0.000000",
            "timing": "1.000000"
          },
          "expected": {
            "speed": "0.000000",
            "timing": "1.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "0.000000",
            "timing": "1.000000"
          },
          "expected": {
            "speed": "0.000000",
            "timing": "1.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "22610.600000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "22610.600000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "159380.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "159380.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "127.852000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "127.852000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "25417.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "25417.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "1693096.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "1693096.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "283.678000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "283.678000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "350.607000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "350.607000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "1016.991000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "1016.991000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "959027.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "959027.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "778336.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "778336.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "1343427.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "1343427.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "1757.044000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "1757.044000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "1006021.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "1006021.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "1244144.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "1244144.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "1261541.000000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "1261541.000000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "speed": "638.568000",
            "timing": "0.000000"
          },
          "expected": {
            "speed": "638.568000",
            "timing": "0.000000"
          },
          "passed": true,
          "precision": 6
        }
      ]
    },
    "bounds": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "chain": {
      "invariants": true,
      "known": [
        {
          "actual": [
            "500",
            "0"
          ],
          "expected": [
            "500",
            "0"
          ],
          "passed": true,
          "precision": 0
        },
        {
          "actual": [
            "-1.000000",
            "1.000000"
          ],
          "expected": [
            "-1.000000",
            "1.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "1",
            "0"
          ],
          "expected": [
            "1",
            "0"
          ],
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": [
            "500",
            "0"
          ],
          "expected": [
            "500",
            "0"
          ],
          "passed": true,
          "precision": 0
        },
        {
          "actual": [
            "-1.000000",
            "1.000000"
          ],
          "expected": [
            "-1.000000",
            "1.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "1",
            "0"
          ],
          "expected": [
            "1",
            "0"
          ],
          "passed": true,
          "precision": 0
        },
        {
          "actual": [
            "0.000000",
            "1.000000"
          ],
          "expected": [
            "0.000000",
            "1.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "0.000000",
            "0.000000"
          ],
          "expected": [
            "-0.000000",
            "-0.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "936752.127533",
            "-349993.502171"
          ],
          "expected": [
            "936752.127533",
            "-349993.502171"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-2707258.074080",
            "1707757.073080"
          ],
          "expected": [
            "-2707258.074080",
            "1707757.073080"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "2707749.780479",
            "-293242.222521"
          ],
          "expected": [
            "2707749.780479",
            "-293242.222521"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "707913.781894",
            "-706641.781894"
          ],
          "expected": [
            "707913.781894",
            "-706641.781894"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "707145.488293",
            "-706182.074080"
          ],
          "expected": [
            "707145.488293",
            "-706182.074080"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-292229.220521",
            "-1707270.780894"
          ],
          "expected": [
            "-292229.220521",
            "-1707270.780894"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-1413251.853852",
            "-264.708107"
          ],
          "expected": [
            "-1413251.853852",
            "-264.708107"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "707967.074080",
            "-706929.074080"
          ],
          "expected": [
            "707967.074080",
            "-706929.074080"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "542.001000",
            "-288.000000"
          ],
          "expected": [
            "542.001000",
            "-288.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-39.000000",
            "-771.000000"
          ],
          "expected": [
            "-39.000000",
            "-771.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "1706194.782601",
            "-707822.778772"
          ],
          "expected": [
            "1706194.782601",
            "-707822.778772"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-707405.074080",
            "706513.489293"
          ],
          "expected": [
            "-707405.074080",
            "706513.489293"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "717.000000",
            "-633.000000"
          ],
          "expected": [
            "717.000000",
            "-633.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "706409.486879",
            "-706394.075494"
          ],
          "expected": [
            "706409.486879",
            "-706394.075494"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "706531.780479",
            "707736.367680"
          ],
          "expected": [
            "706531.780479",
            "707736.367680"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-917.000000",
            "-1000459.585786"
          ],
          "expected": [
            "-917.000000",
            "-1000459.585786"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-999853.000000",
            "1000277.000000"
          ],
          "expected": [
            "-999853.000000",
            "1000277.000000"
          ],
          "passed": true,
          "precision": 6
        }
      ]
    },
    "closed_form": {
      "invariants": true,
      "known": [
        {
          "actual": [
            [
              "0.5"
            ],
            [
              "1.0"
            ]
          ],
          "expected": [
            [
              "0.5"
            ],
            [
              "1.0"
            ]
          ],
          "passed": true,
          "precision": 1
        }
      ],
      "second_route": [
        {
          "actual": [
            [
              "0.5"
            ],
            [
              "1.0"
            ]
          ],
          "expected": [
            [
              "0.5"
            ],
            [
              "1.0"
            ]
          ],
          "passed": true,
          "precision": 1
        },
        {
          "actual": [
            [
              "1.000000",
              "0.000000"
            ],
            [
              "0.000000",
              "1.000000"
            ]
          ],
          "expected": [
            [
              "1.000000",
              "0.000000"
            ],
            [
              "0.000000",
              "1.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "0.001001",
              "0.001001"
            ],
            [
              "1.001000",
              "1.001000"
            ]
          ],
          "expected": [
            [
              "0.001000",
              "0.001000"
            ],
            [
              "1.001000",
              "1.001000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "2355385553.000000",
              "2320551025.000000",
              "724681068.000000"
            ],
            [
              "47486488.000000",
              "47051947.000000",
              "13891643.000000"
            ]
          ],
          "expected": [
            [
              "2355385553.000000",
              "2320551025.000000",
              "724681068.000000"
            ],
            [
              "47486488.000000",
              "47051947.000000",
              "13891643.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "2777949726.000000",
              "-619039378.000000",
              "-2283551610.000000"
            ],
            [
              "56052387.000000",
              "-12204935.000000",
              "-46361731.000000"
            ]
          ],
          "expected": [
            [
              "2777949726.000000",
              "-619039378.000000",
              "-2283551610.000000"
            ],
            [
              "56052387.000000",
              "-12204935.000000",
              "-46361731.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "969714.500000",
              "1371745.500000",
              "-157226.500000"
            ],
            [
              "270660.000000",
              "674826.000000",
              "-1027376.000000"
            ]
          ],
          "expected": [
            [
              "969714.500000",
              "1371745.500000",
              "-157226.500000"
            ],
            [
              "270660.000000",
              "674826.000000",
              "-1027376.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "907689892.000000",
              "3420014576.000000"
            ],
            [
              "17687784.000000",
              "68265782.000000"
            ]
          ],
          "expected": [
            [
              "907689892.000000",
              "3420014576.000000"
            ],
            [
              "17687784.000000",
              "68265782.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-796419.500000",
              "1152831.000000"
            ],
            [
              "-240302.000000",
              "1190248.000000"
            ]
          ],
          "expected": [
            [
              "-796419.500000",
              "1152831.000000"
            ],
            [
              "-240302.000000",
              "1190248.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "1809669449.000000",
              "1370116080.000000",
              "-3515655539.000000"
            ],
            [
              "35225353.000000",
              "26617994.000000",
              "-70308644.000000"
            ]
          ],
          "expected": [
            [
              "1809669449.000000",
              "1370116080.000000",
              "-3515655539.000000"
            ],
            [
              "35225353.000000",
              "26617994.000000",
              "-70308644.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-1126029823.000000",
              "898536405.000000",
              "-4466524773.000000"
            ],
            [
              "-22240156.000000",
              "18932101.000000",
              "-89256691.000000"
            ]
          ],
          "expected": [
            [
              "-1126029823.000000",
              "898536405.000000",
              "-4466524773.000000"
            ],
            [
              "-22240156.000000",
              "18932101.000000",
              "-89256691.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-268072.000000",
              "549973.000000",
              "-1452557.500000"
            ],
            [
              "1036393.000000",
              "474287.000000",
              "-1488077.000000"
            ]
          ],
          "expected": [
            [
              "-268072.000000",
              "549973.000000",
              "-1452557.500000"
            ],
            [
              "1036393.000000",
              "474287.000000",
              "-1488077.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "234648.000000",
              "-723360.500000"
            ],
            [
              "-102431.000000",
              "258006.000000"
            ]
          ],
          "expected": [
            [
              "234648.000000",
              "-723360.500000"
            ],
            [
              "-102431.000000",
              "258006.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "1361348.500000",
              "-983672.000000"
            ],
            [
              "614566.000000",
              "74910.000000"
            ]
          ],
          "expected": [
            [
              "1361348.500000",
              "-983672.000000"
            ],
            [
              "614566.000000",
              "74910.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-3528455334.000000",
              "-2664238252.000000"
            ],
            [
              "-70968836.000000",
              "-52393277.000000"
            ]
          ],
          "expected": [
            [
              "-3528455334.000000",
              "-2664238252.000000"
            ],
            [
              "-70968836.000000",
              "-52393277.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-45323393.000000",
              "22584202.000000",
              "40452857.000000"
            ],
            [
              "-9329109.000000",
              "5348528.000000",
              "8956844.000000"
            ]
          ],
          "expected": [
            [
              "-45323393.000000",
              "22584202.000000",
              "40452857.000000"
            ],
            [
              "-9329109.000000",
              "5348528.000000",
              "8956844.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-1003224.000000",
              "-1082351.000000",
              "203550.000000"
            ],
            [
              "-660963.000000",
              "-793663.000000",
              "769983.000000"
            ]
          ],
          "expected": [
            [
              "-1003224.000000",
              "-1082351.000000",
              "203550.000000"
            ],
            [
              "-660963.000000",
              "-793663.000000",
              "769983.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-958805.500000",
              "-629259.000000",
              "548072.500000"
            ],
            [
              "-1496803.000000",
              "-1146318.000000",
              "41416.000000"
            ]
          ],
          "expected": [
            [
              "-958805.500000",
              "-629259.000000",
              "548072.500000"
            ],
            [
              "-1496803.000000",
              "-1146318.000000",
              "41416.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-4117351614.000000",
              "2614548362.000000"
            ],
            [
              "-82151507.000000",
              "53213889.000000"
            ]
          ],
          "expected": [
            [
              "-4117351614.000000",
              "2614548362.000000"
            ],
            [
              "-82151507.000000",
              "53213889.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "21249141.000000",
              "-4065679.000000",
              "-31151588.000000"
            ],
            [
              "4741053.000000",
              "-1622981.000000",
              "-6028692.000000"
            ]
          ],
          "expected": [
            [
              "21249141.000000",
              "-4065679.000000",
              "-31151588.000000"
            ],
            [
              "4741053.000000",
              "-1622981.000000",
              "-6028692.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        }
      ]
    },
    "distance": {
      "invariants": true,
      "known": [
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "2.000000",
          "expected": "2.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.414214",
          "expected": "1.414214",
          "passed": true,
          "precision": 6
        }
      ],
      "second_route": [
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "2.000000",
          "expected": "2.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.414214",
          "expected": "1.414214",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "2828427.124746",
          "expected": "2828427.124746",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "858514.430551",
          "expected": "858514.430551",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1692372.192107",
          "expected": "1692372.192107",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "856685.756809",
          "expected": "856685.756809",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "815519.514532",
          "expected": "815519.514532",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "498559.026040",
          "expected": "498559.026040",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "370161.252606",
          "expected": "370161.252606",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "720945.711668",
          "expected": "720945.711668",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1449469.117569",
          "expected": "1449469.117569",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "794132.281174",
          "expected": "794132.281174",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "537438.821133",
          "expected": "537438.821133",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "290753.236749",
          "expected": "290753.236749",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "470295.087018",
          "expected": "470295.087018",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1802244.575559",
          "expected": "1802244.575559",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "750168.730371",
          "expected": "750168.730371",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "389042.029990",
          "expected": "389042.029990",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "246517.100910",
          "expected": "246517.100910",
          "passed": true,
          "precision": 6
        }
      ]
    },
    "euler": {
      "invariants": true,
      "known": [
        {
          "actual": [
            [
              "1"
            ],
            [
              "1"
            ]
          ],
          "expected": [
            [
              "1"
            ],
            [
              "1"
            ]
          ],
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": [
            [
              "1"
            ],
            [
              "1"
            ]
          ],
          "expected": [
            [
              "1"
            ],
            [
              "1"
            ]
          ],
          "passed": true,
          "precision": 0
        },
        {
          "actual": [
            [
              "1.000000",
              "0.000000"
            ],
            [
              "0.000000",
              "1.000000"
            ]
          ],
          "expected": [
            [
              "1.000000",
              "0.000000"
            ],
            [
              "0.000000",
              "1.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "0.001000",
              "0.001000"
            ],
            [
              "1.001000",
              "1.001000"
            ]
          ],
          "expected": [
            [
              "0.001000",
              "0.001000"
            ],
            [
              "1.001000",
              "1.001000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-38569447.000000",
              "-63728975.000000",
              "60431068.000000"
            ],
            [
              "47486488.000000",
              "47051947.000000",
              "13891643.000000"
            ]
          ],
          "expected": [
            [
              "-38569447.000000",
              "-63728975.000000",
              "60431068.000000"
            ],
            [
              "47486488.000000",
              "47051947.000000",
              "13891643.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-48570274.000000",
              "-18509378.000000",
              "70013390.000000"
            ],
            [
              "56052387.000000",
              "-12204935.000000",
              "-46361731.000000"
            ]
          ],
          "expected": [
            [
              "-48570274.000000",
              "-18509378.000000",
              "70013390.000000"
            ],
            [
              "56052387.000000",
              "-12204935.000000",
              "-46361731.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "1325492.000000",
              "1293787.000000",
              "277560.000000"
            ],
            [
              "270660.000000",
              "674826.000000",
              "-1027376.000000"
            ]
          ],
          "expected": [
            [
              "1325492.000000",
              "1293787.000000",
              "277560.000000"
            ],
            [
              "270660.000000",
              "674826.000000",
              "-1027376.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "47284892.000000",
              "12599576.000000"
            ],
            [
              "17687784.000000",
              "68265782.000000"
            ]
          ],
          "expected": [
            [
              "47284892.000000",
              "12599576.000000"
            ],
            [
              "17687784.000000",
              "68265782.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-1046769.000000",
              "983029.000000"
            ],
            [
              "-240302.000000",
              "1190248.000000"
            ]
          ],
          "expected": [
            [
              "-1046769.000000",
              "983029.000000"
            ],
            [
              "-240302.000000",
              "1190248.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "96944449.000000",
              "79261080.000000",
              "-510539.000000"
            ],
            [
              "35225353.000000",
              "26617994.000000",
              "-70308644.000000"
            ]
          ],
          "expected": [
            [
              "96944449.000000",
              "79261080.000000",
              "-510539.000000"
            ],
            [
              "35225353.000000",
              "26617994.000000",
              "-70308644.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-28749823.000000",
              "-96198595.000000",
              "-8309773.000000"
            ],
            [
              "-22240156.000000",
              "18932101.000000",
              "-89256691.000000"
            ]
          ],
          "expected": [
            [
              "-28749823.000000",
              "-96198595.000000",
              "-8309773.000000"
            ],
            [
              "-22240156.000000",
              "18932101.000000",
              "-89256691.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-678014.000000",
              "624820.000000",
              "-1203111.000000"
            ],
            [
              "1036393.000000",
              "474287.000000",
              "-1488077.000000"
            ]
          ],
          "expected": [
            [
              "-678014.000000",
              "624820.000000",
              "-1203111.000000"
            ],
            [
              "1036393.000000",
              "474287.000000",
              "-1488077.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "586951.000000",
              "-940444.000000"
            ],
            [
              "-102431.000000",
              "258006.000000"
            ]
          ],
          "expected": [
            [
              "586951.000000",
              "-940444.000000"
            ],
            [
              "-102431.000000",
              "258006.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "1115276.000000",
              "-1278065.000000"
            ],
            [
              "614566.000000",
              "74910.000000"
            ]
          ],
          "expected": [
            [
              "1115276.000000",
              "-1278065.000000"
            ],
            [
              "614566.000000",
              "74910.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "39419666.000000",
              "-88218252.000000"
            ],
            [
              "-70968836.000000",
              "-52393277.000000"
            ]
          ],
          "expected": [
            [
              "39419666.000000",
              "-88218252.000000"
            ],
            [
              "-70968836.000000",
              "-52393277.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "2541057.000000",
              "-8182098.000000",
              "-8092493.000000"
            ],
            [
              "-9329109.000000",
              "5348528.000000",
              "8956844.000000"
            ]
          ],
          "expected": [
            [
              "2541057.000000",
              "-8182098.000000",
              "-8092493.000000"
            ],
            [
              "-9329109.000000",
              "5348528.000000",
              "8956844.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-761764.000000",
              "-802900.000000",
              "-55592.000000"
            ],
            [
              "-660963.000000",
              "-793663.000000",
              "769983.000000"
            ]
          ],
          "expected": [
            [
              "-761764.000000",
              "-802900.000000",
              "-55592.000000"
            ],
            [
              "-660963.000000",
              "-793663.000000",
              "769983.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-647434.000000",
              "-502032.000000",
              "906787.000000"
            ],
            [
              "-1496803.000000",
              "-1146318.000000",
              "41416.000000"
            ]
          ],
          "expected": [
            [
              "-647434.000000",
              "-502032.000000",
              "906787.000000"
            ],
            [
              "-1496803.000000",
              "-1146318.000000",
              "41416.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-20306614.000000",
              "-92961638.000000"
            ],
            [
              "-82151507.000000",
              "53213889.000000"
            ]
          ],
          "expected": [
            [
              "-20306614.000000",
              "-92961638.000000"
            ],
            [
              "-82151507.000000",
              "53213889.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            [
              "-5277809.000000",
              "7402121.000000",
              "-1474188.000000"
            ],
            [
              "4741053.000000",
              "-1622981.000000",
              "-6028692.000000"
            ]
          ],
          "expected": [
            [
              "-5277809.000000",
              "7402121.000000",
              "-1474188.000000"
            ],
            [
              "4741053.000000",
              "-1622981.000000",
              "-6028692.000000"
            ]
          ],
          "passed": true,
          "precision": 6
        }
      ]
    },
    "force_tolerance": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "friction": {
      "invariants": true,
      "known": [
        {
          "actual": "137",
          "expected": "137",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "holds": "5.0",
            "margin": "2.0"
          },
          "expected": {
            "holds": "5.0",
            "margin": "2.0"
          },
          "passed": true,
          "precision": 1
        }
      ],
      "second_route": [
        {
          "actual": "137",
          "expected": "137",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "holds": "5.0",
            "margin": "2.0"
          },
          "expected": {
            "holds": "5.0",
            "margin": "2.0"
          },
          "passed": true,
          "precision": 1
        },
        {
          "actual": {
            "holds": "2500000.000000",
            "margin": "2499863.000000"
          },
          "expected": {
            "holds": "2500000.000000",
            "margin": "2499863.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "137.200000",
            "margin": "136.200000"
          },
          "expected": {
            "holds": "137.200000",
            "margin": "136.200000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "490.000000",
            "margin": "490.000000"
          },
          "expected": {
            "holds": "490.000000",
            "margin": "490.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "0.000000",
            "margin": "-500.000000"
          },
          "expected": {
            "holds": "0.000000",
            "margin": "-500.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "196.000000",
            "margin": "59.000000"
          },
          "expected": {
            "holds": "196.000000",
            "margin": "59.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "1.000000",
            "margin": "1.000000"
          },
          "expected": {
            "holds": "1.000000",
            "margin": "1.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "0.300000",
            "margin": "-0.700000"
          },
          "expected": {
            "holds": "0.300000",
            "margin": "-0.700000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "2.500000",
            "margin": "-134.500000"
          },
          "expected": {
            "holds": "2.500000",
            "margin": "-134.500000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "0.000000",
            "margin": "0.000000"
          },
          "expected": {
            "holds": "0.000000",
            "margin": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "1.000000",
            "margin": "1.000000"
          },
          "expected": {
            "holds": "1.000000",
            "margin": "1.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "0.000000",
            "margin": "-1.000000"
          },
          "expected": {
            "holds": "0.000000",
            "margin": "-1.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "0.300000",
            "margin": "0.300000"
          },
          "expected": {
            "holds": "0.300000",
            "margin": "0.300000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "0.000000",
            "margin": "-1.000000"
          },
          "expected": {
            "holds": "0.000000",
            "margin": "-1.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "2500000.000000",
            "margin": "2499500.000000"
          },
          "expected": {
            "holds": "2500000.000000",
            "margin": "2499500.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "0.000000",
            "margin": "0.000000"
          },
          "expected": {
            "holds": "0.000000",
            "margin": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "holds": "0.000000",
            "margin": "-137.000000"
          },
          "expected": {
            "holds": "0.000000",
            "margin": "-137.000000"
          },
          "passed": true,
          "precision": 6
        }
      ]
    },
    "rrt": {
      "invariants": true,
      "known": [
        {
          "actual": {
            "found": "1",
            "length": "0",
            "violations": "0"
          },
          "expected": {
            "found": "1",
            "length": "0",
            "violations": "0"
          },
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": {
            "found": "1",
            "length": "0",
            "violations": "0"
          },
          "expected": {
            "found": "1",
            "length": "0",
            "violations": "0"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "8.732915",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "8.732915",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "8.485281",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "8.485281",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.914576",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.914576",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "9.808920",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "9.808920",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.684015",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.684015",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "6.418912",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "6.418912",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "expected": {
            "found": "1.000000",
            "length": "5.000000",
            "violations": "0.000000"
          },
          "passed": true,
          "precision": 6
        }
      ]
    },
    "swept_arm": {
      "invariants": true,
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.000000",
          "expected": "0.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.000000",
          "expected": "0.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.000000",
          "expected": "0.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.000000",
          "expected": "0.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.000000",
          "expected": "0.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.000000",
          "expected": "0.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.000000",
          "expected": "1.000000",
          "passed": true,
          "precision": 6
        }
      ]
    },
    "swept_point": {
      "invariants": true,
      "known": [
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0.000000",
          "expected": "0.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.499978",
          "expected": "0.499978",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "-1.000000",
          "expected": "-1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.500000",
          "expected": "0.500000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.500000",
          "expected": "0.500000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.500000",
          "expected": "0.500000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.500000",
          "expected": "0.500000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.499998",
          "expected": "0.499998",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "-1.000000",
          "expected": "-1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.500000",
          "expected": "0.500000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.500000",
          "expected": "0.500000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.450000",
          "expected": "0.450000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "-1.000000",
          "expected": "-1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.450000",
          "expected": "0.450000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.500000",
          "expected": "0.500000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.450000",
          "expected": "0.450000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.450000",
          "expected": "0.450000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.450000",
          "expected": "0.450000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "-1.000000",
          "expected": "-1.000000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.450000",
          "expected": "0.450000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "-1.000000",
          "expected": "-1.000000",
          "passed": true,
          "precision": 6
        }
      ]
    },
    "tolerance": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "work_bound": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    }
  },
  "positions": {
    "artifact": 1,
    "commits": {
      "a_star:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "a_star:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "artifact": "229873b5509c5be646de8d1778607555357e5697",
      "average_speed:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "average_speed:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "bounds:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "chain:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "chain:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "closed_form:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "closed_form:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "distance:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "distance:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "euler:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "euler:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "force_tolerance:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "friction:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "friction:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "rrt:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "rrt:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "swept_arm:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "swept_arm:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "swept_point:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "swept_point:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "tolerance:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "work_bound:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9"
    },
    "controls": 25,
    "frozen": {
      "a_star:known": 24,
      "a_star:second_route": 24,
      "average_speed:known": 24,
      "average_speed:second_route": 24,
      "bounds:known": 24,
      "chain:known": 24,
      "chain:second_route": 24,
      "closed_form:known": 24,
      "closed_form:second_route": 24,
      "distance:known": 24,
      "distance:second_route": 24,
      "euler:known": 24,
      "euler:second_route": 24,
      "force_tolerance:known": 24,
      "friction:known": 24,
      "friction:second_route": 24,
      "rrt:known": 24,
      "rrt:second_route": 24,
      "swept_arm:known": 24,
      "swept_arm:second_route": 24,
      "swept_point:known": 24,
      "swept_point:second_route": 24,
      "tolerance:known": 24,
      "work_bound:known": 24
    },
    "positive": 26,
    "receipts": 27
  },
  "printed_values": [
    {
      "found": true,
      "location": "5.3.4, the 50-link chain: links of length 10, all angles zero, last point (500,0). The page prints its numbers in its LaTeX2HTML markup (MATH comments and image alt text), so the quote is the page's raw text.",
      "quote_sha256": "d65e0984b1489a7dd4174ff1bd159048eca7e685043d3181e2198006a5544bda",
      "rule": "chain",
      "source": "lavalle-2006-5.3.4-chain",
      "values": [
        "500",
        "0"
      ]
    },
    {
      "found": true,
      "location": "OpenStax University Physics 6.2, the worked example Static and Kinetic Friction: a 20.0-kg crate and a coefficient of static friction of 0.700 give a maximum static friction of 137 N. Its normal force is the printed mass times the book's weight of 1.00 kg, 9.80 N (section 5.4), which the adapter applies, since the held copy does not decode the example's own product (20.0 x 9.80 = 196 N; 0.700 x 196 N = 137.2 N).",
      "quote": "A 20.0-kg crate is at rest on a floor as shown in Figure 6.13. The coefficient of static friction between the crate and floor is 0.700 and the coefficient of kinetic friction is 0.600. A horizontal force is applied to the crate. Find the force of friction if (a) (b) (c) and (d) FIGURE 6.13 (a) A crate on a horizontal surface is pushed with a force (b) The forces on the crate. Here, may represent either the static or the kinetic frictional force. ## Strategy The free-body diagram of the crate is shown in Figure 6.13(b). We apply Newton's second law in the horizontal and vertical directions, including the friction force in opposition to the direction of motion of the box. ## Solution Newton's second law GIVES and the acceleration is ## Significance This example illustrates how we consider friction in a dynamics problem. Notice that static friction has a value that Here we are using the symbol f to represent the frictional force since we have not yet determined whether the crate is subject to station friction or kinetic friction. We do this whenever we are unsure what type of friction is acting. Now the weight of the crate is which is also equal to N. The maximum force of static friction is therefore As long as is less than 137 N",
      "rule": "friction",
      "source": "openstax-up1-2016-6.2",
      "values": [
        "137"
      ]
    }
  ],
  "register": [
    {
      "clause": "A chain of integrators has a polynomial closed form; the worked case: q'' = u with q(0) = q'(0) = 0 and the constant action u = 1 gives t^2/2.",
      "clause_sha256": "84a7be68421aa4099a5894dda6816a9e1c387ae270059d95c98acd0f51a14d0e",
      "edition": "First edition, 2006; online HTML edition generated 2020-08-14",
      "id": "lavalle-2006-14.3.2-closed-form",
      "issuing_body": "Cambridge University Press (author: Steven M. LaValle)",
      "jurisdiction": "None: a mathematical method, the same everywhere",
      "licence": "Copyright 2006 Cambridge University Press. The author's site offers the book to read and download (http://lavalle.pl/planning/); no licence to redistribute the text is stated, so G6 stores only this citation, the hash and the clause reference.",
      "published": "2006",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "sha256": "b14c17319b0f9dd088244547d3bdeb255b49efbbedc133833e3b6211a414e69e",
      "title": "Planning Algorithms, section 14.3.2 System Simulator: Closed-form solutions",
      "url": "http://lavalle.pl/planning/node748.html",
      "withheld": true
    },
    {
      "clause": "Section 14.3.2, Euler method: equation (14.15) approximates the rate dx/dt by the change in x over a small time interval Delta t, divided by Delta t; solving it for x(Delta t) gives Euler's method, equation (14.16): x(Delta t) is approximately x(0) + Delta t f(x(0), u(0)), the starting state plus the interval's length times the rate at the start. The error of this approximation grows with how fast x(t) varies over time and with the length of Delta t.",
      "clause_sha256": "b567cf13c718e264151e11a62bdc952367b204787ecb144d76edb3a177e436ff",
      "edition": "First edition, 2006; online HTML edition generated 2020-08-14",
      "id": "lavalle-2006-14.3.2-euler",
      "issuing_body": "Cambridge University Press (author: Steven M. LaValle)",
      "jurisdiction": "None: a mathematical method, the same everywhere",
      "licence": "Copyright 2006 Cambridge University Press. The author's site offers the book to read and download (http://lavalle.pl/planning/); no licence to redistribute the text is stated, so G6 stores only this citation, the hash and the clause reference.",
      "published": "2006",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "sha256": "ce7ea626c317c5e62e71b4204db3c80967c083a28b391c639eaaea6761d5b742",
      "title": "Planning Algorithms, section 14.3.2 System Simulator: Euler method",
      "url": "http://lavalle.pl/planning/node749.html",
      "withheld": true
    },
    {
      "clause": "Section 2.2.2, A-star: A* runs as Dijkstra's algorithm does, except that its priority queue is ordered by each state's optimal cost-to-come plus an estimated optimal cost-to-go; when that estimate never exceeds the actual optimal cost-to-go from any state, the plans A* finds are optimal, and an estimate of zero everywhere makes it Dijkstra's algorithm.",
      "clause_sha256": "f929aa7ea8c9ecfe60a09314765f1e80a78fd49b70ef6509fd5a85b4d124d614",
      "edition": "First edition, 2006; online HTML edition generated 2020-08-14",
      "id": "lavalle-2006-2.2.2",
      "issuing_body": "Cambridge University Press (author: Steven M. LaValle)",
      "jurisdiction": "None: a mathematical method, the same everywhere",
      "licence": "Copyright 2006 Cambridge University Press. The author's site offers the book to read and download (http://lavalle.pl/planning/); no licence to redistribute the text is stated, so G6 stores only this citation, the hash and the clause reference.",
      "published": "2006",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "sha256": "dfde3fd45190201e119c24f9ddc8f8c30514f10f3df11d8427aed0b67ac3b66c",
      "title": "Planning Algorithms, section 2.2.2 Particular Forward Search Methods: A-star",
      "url": "http://lavalle.pl/planning/node45.html",
      "withheld": true
    },
    {
      "clause": "Equation (5.28): the distance between the robot and an obstacle is the Euclidean distance between their closest pair of points; it is zero when they meet.",
      "clause_sha256": "9bf5699cf213f103d0e9f7e78b3808f235cc7db0de7204d25a0827ed834a488d",
      "edition": "First edition, 2006; online HTML edition generated 2020-08-14",
      "id": "lavalle-2006-5.3.1",
      "issuing_body": "Cambridge University Press (author: Steven M. LaValle)",
      "jurisdiction": "None: a mathematical method, the same everywhere",
      "licence": "Copyright 2006 Cambridge University Press. The author's site offers the book to read and download (http://lavalle.pl/planning/); no licence to redistribute the text is stated, so G6 stores only this citation, the hash and the clause reference.",
      "published": "2006",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "sha256": "b5a801e474509bec0621b5438fb53ce8add0803f123c5f555adb6fc84042d181",
      "title": "Planning Algorithms, section 5.3.1 Basic Concepts: Distance between two sets",
      "url": "http://lavalle.pl/planning/node213.html",
      "withheld": true
    },
    {
      "clause": "Section 5.3.4: checking a path segment one configuration at a time would need infinitely many collision checks. If the robot at q is at least d from collision, and no point of the robot moves farther than d on the way from q to q' (each coordinate staying between q_i and q'_i), then q' and every configuration between q and q' are free; equations (5.33) and (5.34) bound a chain's displacement by the sum over its joints of a constant c_i times the change in joint i.",
      "clause_sha256": "06959f41c111d541316dffa2a7591a47830c102e511d0bc5489fa5fc3bf6d16a",
      "edition": "First edition, 2006; online HTML edition generated 2020-08-14",
      "id": "lavalle-2006-5.3.4",
      "issuing_body": "Cambridge University Press (author: Steven M. LaValle)",
      "jurisdiction": "None: a mathematical method, the same everywhere",
      "licence": "Copyright 2006 Cambridge University Press. The author's site offers the book to read and download (http://lavalle.pl/planning/); no licence to redistribute the text is stated, so G6 stores only this citation, the hash and the clause reference.",
      "published": "2006",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "sha256": "6039b0e4f9cd6ac6ae6c8b9ce917676e44c68e8cbf3fcfa6c64a3c8e7fb89cd5",
      "title": "Planning Algorithms, section 5.3.4 Checking a Path Segment",
      "url": "http://lavalle.pl/planning/node217.html",
      "withheld": true
    },
    {
      "clause": "Section 5.3.4, the long-chain example: a planar chain of 50 links, each a line segment of length 10, lying straight (every joint angle theta_i = 0, for i from 1 to 50), has its last point at (500,0).",
      "clause_sha256": "4ce9686bcfbbad07be8b3aff04037202c9ae0ea17e2f8fb772f0b59c4380340a",
      "edition": "First edition, 2006; online HTML edition generated 2020-08-14",
      "id": "lavalle-2006-5.3.4-chain",
      "issuing_body": "Cambridge University Press (author: Steven M. LaValle)",
      "jurisdiction": "None: a mathematical method, the same everywhere",
      "licence": "Copyright 2006 Cambridge University Press. The author's site offers the book to read and download (http://lavalle.pl/planning/); no licence to redistribute the text is stated, so G6 stores only this citation, the hash and the clause reference.",
      "published": "2006",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "sha256": "6039b0e4f9cd6ac6ae6c8b9ce917676e44c68e8cbf3fcfa6c64a3c8e7fb89cd5",
      "title": "Planning Algorithms, section 5.3.4 Checking a Path Segment: the 50-link chain example",
      "url": "http://lavalle.pl/planning/node217.html",
      "withheld": true
    },
    {
      "clause": "Section 5.5.1 (Figures 5.16 to 5.21): starting from a vertex q_0, each iteration joins the next sample alpha(i) to the closest point the tree already reaches, splitting an edge when that point lies inside it. With obstacles (Figure 5.21) the new edge runs toward alpha(i) only as far as collision checking allows (section 5.3.4) and ends at the last configuration before the obstacle; if no progress is possible, that iteration adds nothing.",
      "clause_sha256": "8966e2e5817d4e82c388448a2a5a2b152a9b18c21f39ddaa85ddf5cf0a26fc9f",
      "edition": "First edition, 2006; online HTML edition generated 2020-08-14",
      "id": "lavalle-2006-5.5.1",
      "issuing_body": "Cambridge University Press (author: Steven M. LaValle)",
      "jurisdiction": "None: a mathematical method, the same everywhere",
      "licence": "Copyright 2006 Cambridge University Press. The author's site offers the book to read and download (http://lavalle.pl/planning/); no licence to redistribute the text is stated, so G6 stores only this citation, the hash and the clause reference.",
      "published": "2006",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "sha256": "dc56b8330f1beb45cb264ce6feecbc3e0a8014d6d3a27b9c120a45ce49349615",
      "title": "Planning Algorithms, section 5.5.1 The Exploration Algorithm (rapidly exploring random trees)",
      "url": "http://lavalle.pl/planning/node231.html",
      "withheld": true
    },
    {
      "clause": "Equation 6.1, the magnitude of static friction (its formula and symbols are not decoded in the held copy; [...] marks each, with spaces restored, and [sentence omitted] a sentence left out): \"where [...] is the coefficient of static friction and N is the magnitude of the normal force. The symbol [...] means less than or equal to, implying that static friction can have a maximum value of [...] [sentence omitted] Once the applied force exceeds [...] the object moves.\"",
      "clause_sha256": "7564fcc5bc7ed8084364256b1844606a6b84e813f024f5c1d096d2594dab8c02",
      "edition": "2016 (original publication year 2016), as held in the owner's corpus, a conversion of the book's PDF",
      "file_name": "University_Physics_Volume_1_-_WEB.md",
      "hash_scope": "corpus_file",
      "id": "openstax-up1-2016-6.2",
      "issuing_body": "OpenStax, Rice University (senior contributing authors: Samuel J. Ling, Jeff Sanny, William Moebs)",
      "jurisdiction": "None: a physical law, the same everywhere",
      "licence": "CC BY 4.0, as the held corpus copy's own front matter states: \"\u00a92016 Rice University. Textbook content produced by OpenStax is licensed under a Creative Commons Attribution 4.0 International License (CC BY 4.0).\" and \"University Physics is licensed under a Creative Commons Attribution 4.0 International (CC BY) license\"; attribution: Access for free at openstax.org. G6 stores only this citation, the hash and short clauses, and reads the corpus copy, not OpenStax's current web pages.",
      "limits": "Section 6.2: \"neither formula is accurate for lubricated surfaces or for two surfaces sliding across each other at high speeds.\"",
      "published": "2016",
      "retrieved": "2026-10-22",
      "review_months": 12,
      "section": "Chapter 6, section 6.2 Friction (page 263 onward in the book's contents); and section 5.4 Mass and Weight for the weight of 1 kg",
      "sha256": "f0ee2f4cb4f566f3032c4b0ae2b2d1bf43c9bbf3a9182a6cc144d81a8d7244be",
      "title": "University Physics Volume 1, section 6.2 Friction: the magnitude of static friction, and its worked example of a crate at rest",
      "url": "https://openstax.org/details/books/university-physics-volume-1",
      "url_role": "The book's page at its publisher; the identified corpus file is the source, not this web page. tools/check_sources.py compares the page's bytes, so it reports this entry as changed: re-hash the corpus file instead.",
      "usual_range": "Section 6.2: \"Coefficient of friction is a unitless quantity with a magnitude usually between 0 and 1.0.\"",
      "worked_example": {
        "clause": "\"The coefficient of static friction between the crate and floor is 0.700\"; \"which is also equal to N. The maximum force of static friction is therefore [...] As long as [...] is less than 137 N, the force of static friction keeps the crate stationary\"; (d) \"If the applied force is greater than the maximum force of static friction (137 N), so the crate can no longer remain at rest.\"",
        "coefficient_of_static_friction": "0.7",
        "derivation": "The example's weight and its product are not decoded in the held copy. Its normal force is taken as its printed mass times the book's printed weight of a 1.00-kg object (20.0 x 9.80 N = 196 N), and 0.700 x 196 N = 137.2 N agrees with the printed 137 N to its three figures.",
        "mass_kg": "20.0",
        "maximum_static_friction_N": 137,
        "weight_of_1_kg_N": "9.8",
        "weight_of_1_kg_clause": "Section 5.4: \"Since on Earth, the weight of a 1.00-kg object on Earth is 9.80 N\"",
        "where": "section 6.2, the worked example titled Static and Kinetic Friction (its number is not decoded in the held copy)"
      }
    }
  ],
  "review": {
    "binding": "SSH signature over the certificate's content digest (the record without its history positions), namespace g6-certificate; verified when given, never required to list",
    "path": null,
    "present": false,
    "required": false
  },
  "rules": {
    "a_star": {
      "effect": "",
      "implements": "g6/embodied/adapt_physical_ai/planners.py:plan_astar",
      "kind": "register",
      "own_choice": false,
      "rule": "A* on a grid of cells, each cell blocked when any part of it is within reach of an obstacle or outside the workspace less the body's radius",
      "source": "lavalle-2006-2.2.2",
      "tier": "property"
    },
    "average_speed": {
      "effect": "",
      "implements": "g6/embodied/_motion/checks.py:_speed_limits",
      "kind": "register",
      "own_choice": false,
      "rule": "the average speed over a segment is its change divided by its time; the source gives that ratio only as an approximation of the rate, so the speed inside a segment can be higher and is not checked",
      "source": "lavalle-2006-14.3.2-euler",
      "tier": "property"
    },
    "bounds": {
      "effect": "escalate",
      "implements": "g6/embodied/_motion/model.py:range_problems",
      "kind": "own",
      "own_choice": false,
      "rule": "a length or coordinate beyond 1,000,000 m of zero (a joint angle beyond 1,000,000 rad) answers cannot assess, so no square or product the checks take can overflow; it never lets a plan through",
      "source": "g6",
      "tier": "guard"
    },
    "chain": {
      "effect": "",
      "implements": "g6/embodied/_motion/geometry.py:chain_points",
      "kind": "register",
      "own_choice": false,
      "rule": "each joint's place follows from the base, the link lengths and the joint angles",
      "source": "lavalle-2006-5.3.4-chain",
      "tier": "computes"
    },
    "clearance": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "a gap smaller than the body's clearance is a collision",
      "source": [
        "robot.clearance",
        "robot.radius",
        "robot.link_radius",
        "world.obstacles"
      ],
      "tier": ""
    },
    "closed_form": {
      "effect": "",
      "implements": "g6/embodied/_motion/geometry.py:constant_acceleration",
      "kind": "register",
      "own_choice": false,
      "rule": "under constant acceleration the motion has a closed form, p + v t + a t^2 / 2",
      "source": "lavalle-2006-14.3.2-closed-form",
      "tier": "property"
    },
    "crush_limit": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "a contact pressing on the object harder than the object's crush limit is a violation",
      "source": [
        "grasp.crush_limit",
        "grasp.contacts[].normal_force"
      ],
      "tier": ""
    },
    "distance": {
      "effect": "",
      "implements": "g6/embodied/_motion/geometry.py:closest_on_segment",
      "kind": "register",
      "own_choice": false,
      "rule": "the gap between the robot and an obstacle is the distance between their closest points, less both radii",
      "source": "lavalle-2006-5.3.1",
      "tier": "property"
    },
    "euler": {
      "effect": "",
      "implements": "g6/embodied/_motion/geometry.py:euler_step",
      "kind": "register",
      "own_choice": false,
      "rule": "Euler's step: position and velocity each advanced by the step's length times their rate at the start",
      "source": "lavalle-2006-14.3.2-euler",
      "tier": "property"
    },
    "force_tolerance": {
      "effect": "refuse",
      "implements": "g6/embodied/_motion/grasp.py:grasp_findings",
      "kind": "own",
      "own_choice": false,
      "rule": "a friction margin within 1e-9 N of zero, or a normal force within 1e-9 N of a limit, counts as reaching it, and reaching it is a violation: stricter only, it can turn a pass into a violation, never a violation into a pass",
      "source": "g6",
      "tier": "guard"
    },
    "friction": {
      "effect": "",
      "implements": "g6/embodied/_motion/grasp.py:contact_margins",
      "kind": "register",
      "own_choice": false,
      "rule": "a contact holds along its surface at most the coefficient of static friction times its normal force (the source's maximum static friction: its equation is not decoded in the held copy, so it is read from the prose, and the worked example's numbers agree with the product); the margin is that maximum less the force along the surface the contact must hold, and a margin of zero or below is a slip, stricter than the source, where the object moves once the force exceeds the maximum; a contact that must hold nothing along its surface has nothing to slip; a coefficient above 1.0, where the source says one usually lies between 0 and 1.0, is named in the result",
      "source": "openstax-up1-2016-6.2",
      "tier": "computes"
    },
    "goal": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "the last waypoint lies within the goal's tolerance",
      "source": [
        "goal.q",
        "goal.tip",
        "goal.tolerance"
      ],
      "tier": ""
    },
    "grasp_forces": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "the forces at each contact and the coefficient of static friction are the caller's, from its own measurement",
      "source": [
        "grasp.friction_coefficient",
        "grasp.contacts[].normal_force",
        "grasp.contacts[].tangential_force"
      ],
      "tier": ""
    },
    "gripper_force": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "a normal force above the gripper's own limit is a violation: each contact's, for a gripper rated per contact, or the sum of the grasp's, for one rated on its total; a gripper whose rating is not given cannot be assessed",
      "source": [
        "robot.gripper.max_force",
        "robot.gripper.rated_as",
        "grasp.contacts[].normal_force"
      ],
      "tier": ""
    },
    "joint_limits": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "each joint angle lies within the joint's own limits",
      "source": [
        "robot.joints[].lower",
        "robot.joints[].upper"
      ],
      "tier": ""
    },
    "rrt": {
      "effect": "",
      "implements": "g6/embodied/adapt_physical_ai/planners.py:plan_rrt",
      "kind": "register",
      "own_choice": false,
      "rule": "a random tree grown from its nearest vertex towards each sample by at most one step, each new edge checked whole before it is kept. Two simplifications of the source: the nearest vertex is used, not the nearest point of an edge, and an edge that would reach an obstacle is dropped instead of stopped at its boundary; two shortcuts, each edge checked whole like any other: a first straight attempt from the start to the goal, and a final edge to the goal from each new vertex within one step of it; the step length and the goal bias are the caller's tuning",
      "source": "lavalle-2006-5.5.1",
      "tier": "property"
    },
    "sizes": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "the sizes one request may carry are the caller's within the typed input's limits (12 joints, 1,000 obstacles, 5,000 waypoints, 20 contacts per grasp; for the planners 250,000 grid cells and 5,000 iterations, with 1,000 iterations and a goal bias of 0.1 when the caller gives none), refused beyond them; a result lists its first 200 violations in full and violations_found counts every one",
      "source": [
        "robot.joints",
        "world.obstacles",
        "plan.waypoints"
      ],
      "tier": ""
    },
    "speed_limits": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "no segment's speed exceeds the body's limit",
      "source": [
        "robot.max_speed",
        "robot.joints[].max_velocity",
        "plan.waypoints[].t"
      ],
      "tier": ""
    },
    "swept_arm": {
      "effect": "",
      "implements": "g6/embodied/_motion/checks.py:_arm_segment",
      "kind": "register",
      "own_choice": false,
      "rule": "an arm's segment is checked by steps no point of the arm can cross, as in the source's per-joint bound: the arm moves at most the sum over joints of the change in angle times a constant c_i. Taking c_i as the length of the chain outward of joint i is G6's derivation for a planar chain (a chord is no longer than its arc); it holds everywhere and is looser than a local bound",
      "source": "lavalle-2006-5.3.4",
      "tier": "property"
    },
    "swept_point": {
      "effect": "",
      "implements": "g6/embodied/_motion/geometry.py:segment_entry",
      "kind": "register",
      "own_choice": false,
      "rule": "a point body's segment is checked whole, as the source requires, not point by point: the first point where it comes within reach of an obstacle is found in closed form (the closed form is G6's own algebra: the root of a quadratic in the fraction along the segment)",
      "source": "lavalle-2006-5.3.4",
      "tier": "property"
    },
    "tolerance": {
      "effect": "refuse",
      "implements": "g6/embodied/_motion/geometry.py:segment_entry",
      "kind": "own",
      "own_choice": false,
      "rule": "a gap within 1e-9 m of the limit counts as reaching it: stricter only, it can turn a pass into a violation, never a violation into a pass",
      "source": "g6",
      "tier": "guard"
    },
    "work_bound": {
      "effect": "escalate",
      "implements": "g6/embodied/_motion/checks.py:_arm_segment",
      "kind": "own",
      "own_choice": false,
      "rule": "a plan whose arm checks need more than two million distance evaluations between them answers cannot assess",
      "source": "g6",
      "tier": "guard"
    },
    "workspace": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "every part of the robot, its radius included, stays inside the workspace box",
      "source": [
        "world.lower",
        "world.upper",
        "robot.radius",
        "robot.link_radius"
      ],
      "tier": ""
    }
  },
  "schema": "g6.component_certificate.v2",
  "source_bytes_required_at_issuance": [
    {
      "id": "lavalle-2006-14.3.2-closed-form",
      "sha256": "b14c17319b0f9dd088244547d3bdeb255b49efbbedc133833e3b6211a414e69e"
    },
    {
      "id": "lavalle-2006-14.3.2-euler",
      "sha256": "ce7ea626c317c5e62e71b4204db3c80967c083a28b391c639eaaea6761d5b742"
    },
    {
      "id": "lavalle-2006-2.2.2",
      "sha256": "dfde3fd45190201e119c24f9ddc8f8c30514f10f3df11d8427aed0b67ac3b66c"
    },
    {
      "id": "lavalle-2006-3.3.1",
      "sha256": "8ad632e65514f99f01a5d6f41c9f23dd406276ba84523139d1ad1d175fbfcc0b"
    },
    {
      "id": "lavalle-2006-5.3.1",
      "sha256": "b5a801e474509bec0621b5438fb53ce8add0803f123c5f555adb6fc84042d181"
    },
    {
      "id": "lavalle-2006-5.3.4",
      "sha256": "6039b0e4f9cd6ac6ae6c8b9ce917676e44c68e8cbf3fcfa6c64a3c8e7fb89cd5"
    },
    {
      "id": "lavalle-2006-5.3.4-chain",
      "sha256": "6039b0e4f9cd6ac6ae6c8b9ce917676e44c68e8cbf3fcfa6c64a3c8e7fb89cd5"
    },
    {
      "id": "lavalle-2006-5.5.1",
      "sha256": "dc56b8330f1beb45cb264ce6feecbc3e0a8014d6d3a27b9c120a45ce49349615"
    },
    {
      "id": "openstax-up1-2016-6.2",
      "sha256": "f0ee2f4cb4f566f3032c4b0ae2b2d1bf43c9bbf3a9182a6cc144d81a8d7244be"
    }
  ],
  "stale_sources": []
}
```
