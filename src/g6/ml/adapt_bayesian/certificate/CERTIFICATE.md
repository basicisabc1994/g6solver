<!-- SPDX-License-Identifier: Apache-2.0 -->
# Component certificate: g6.ml.adapt_bayesian

Issuer state: qualified-draft.

Checks apply only to the recorded bytes, source cases and seeded inputs.
A detached SSH signature, when one is given, covers the certificate's content digest (this record without its history positions) in namespace g6-certificate.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): convergence: Judged on the new wording: the register's clause now says the authors propose an R-hat on rank-normalized, folded draws (their section 4) and recommend using the sample only when it is below 1.01, with four or more chains as the default; that they recommend requiring the rank-normalized ESS to exceed 400; and that their software bounds the ESS estimate by S log10(S). I checked each against pages 4, 5 and 8 of the held paper (SHA-256 equal to the register's): it now says what the paper says, with the recommending tone and the modified R-hat, so the earlier tone and R-hat objections are gone and clause_fair would be true for what the clause states. It stays 'by context only' because the rule names more than the clause carries: splitting, the pooled ranks transform, folding, and the bulk and tail ESS definitions (sections 3.1, 3.2 and 4.1 to 4.3), and a 400 line for tail-ESS, which the running text does not give; its support is the captions of the figures from page 13 on, which mark 400 as the recommended line on plots that include tail-ESS.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): credible_interval: The clause states only the update and the beta mean and variance. The rule is the median and the equal-tail credible interval. I read section 8.6 (the interval from the lower and upper tail percentiles of the posterior, chosen for convenience over the shortest interval) and the percentile and median definitions in section 8.4; Table 8.2 prints the medians used in the cases.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): gamma: The clause states the positive-uniform case only (shape equal to the total plus one, rate equal to the count, and Example 17's gamma(27,8)). The code also applies the update for a general gamma prior (add the total to the shape, the count to the rate), which the book gives a page later in the same chapter and adds that the same step also covers the flat positive prior; I read it. The clause omits it.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): gamma_cdf: The register's own-words clause for page 8.9 gives the continued fraction 8.9.2 for the upper incomplete gamma function with its phase condition, and says outright that the series 8.7.1 for the lower function is on a page not held. I confirmed 8.9.2 against the page's TeX, term by term as far as the page prints it. The rule also names the power series for the lower function, which I could not read in the held bytes; I rely on its being the standard series and on the numerical agreement with mpmath.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): mh: The clause states the general Metropolis-Hastings ratio, the accept-if-at-least-one and compare-with-a-uniform steps of Algorithm 27.3, and the acceptance function of equation 27.4.7. The rule is the symmetric random-walk case, which the source reaches in the next paragraphs (a Gaussian proposal with equal forward and reverse densities makes the ratio p*(x')/p*(x), equations 27.4.11-27.4.12). The clause does not state that reduction; I read it.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): moments: The clause states the update and the beta mean and variance (the mean and variance formulas numbered 8.3 and, separately, 8.5). It says nothing of a mode or a standard deviation, and nothing of gamma or normal posteriors. I read the book's summary section: it gives the beta mode, defines the standard deviation as the root of the variance, and Table 8.2 prints the means and spreads used in the cases. The gamma mean, mode and spread are in chapter 10 and the normal ones in chapter 11, outside this entry.

Case values were transcribed by Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder) and checked against the source by the independent pass (Claude Sonnet 5.5 (fresh independent reader after the cited-only change, 2026-10-25); the records of the other rules are kept from the earlier readers); the issuing tool also searched the source's text for each printed value (printed_values in the record).

Quotes from barber-beta, bolstad-14, bolstad-17, bolstad-20 are withheld: their text is not published. The record keeps each quote's SHA-256 and whether the issuing tool found it, with every value it names, in the source's held bytes; a later check without the quote trusts that record.

## Rules by tier

- barber_example: computes
- beta: computes
- beta_cdf: property (no printed value is checked; the independent reader's attestation: The DLMF page defines the continued fraction and its coefficients and prints no worked numerical value of the function, so no printed value is available to check this rule. The one printed value G6 can be run on is in Barber, and the separate barber_example rule carries it.)
- bounds: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: observations() either returns the observations as floats or raises an MLError; it does not alter values. The shared row check likewise only raises.)
- convergence: property (no printed value is checked; the independent reader's attestation: The paper's examples are plots of simulated chains whose draws are not printed, and it has no table of diagnostic values from published data. It does print a few values for an eight-schools run (page 25), but they come from a sampler's draws that the paper does not print, so G6's functions cannot be run on them and no printed value checks this rule.)
- credible_interval: computes
- evidence: property (no printed value is checked; the independent reader's attestation: Example 12.2 prints the evidence for 5 heads and 2 tails and for 50 heads and 20 tails, but the fair-coin prior parameters appear in the text about 3,200 characters earlier, with equations and a figure between them, so no single quote of at most 1,500 characters holds the inputs and the printed value together. The cases are transcribed with printed set to false.)
- gamma: computes
- gamma_cdf: property (no printed value is checked; the independent reader's attestation: The held page gives the fraction and no numerical value to run the function on, and the series page is not held, so no printed value checks this rule.)
- mh: property (no printed value is checked; the independent reader's attestation: Algorithm 27.3 and its text print no numerical output that G6's seeded sampler could be run on; its examples are plots of random draws. Only identities (a unit ratio accepts) can be checked, and those are printed: false.)
- misfit: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: check() computes the predictive interval and returns descriptive numbers beside the misfit flag; it changes no posterior and no label, and its only other effects are the refusals the rule lists plus a refusal for a non-finite replicated statistic and the Poisson arrival cap. I take the flag and the refusals to be its whole effect.)
- moments: computes
- normal: computes
- numerics: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: bisect_quantile returns the midpoint once the CDF residual is at most 1e-12 and otherwise raises NotConverged after 200 bisections; it has no other effect. Refusal is its effect.)
- prediction: property (no printed value is checked; the independent reader's attestation: Equation 18.1.45 is a general weighting principle for a regression predictor with hyperparameters and prints no numerical example, so no printed value can be run on G6's posterior-predictive replication.)
- prior_shift: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: prior_shift only subtracts two posterior means, divides by the baseline sd and sets a boolean flag; it changes no posterior, label or draw. The flag is the 'note' effect.)
- sampler_metadata: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: checked() raises MLError for the faults the rule lists. When nothing is wrong it also computes the draws' mean, variance, sd and an empirical equal-tailed interval and returns them with the diagnostics; that summary is the sampler's descriptive output and changes no draw or label. I take refusal as its guarding effect, and that the summary changes nothing rests on my reading.)

## Read by context only

The independent reader found these clauses support their rule only by their context, and attested it; each is a named gap:

- convergence: Judged on the new wording: the register's clause now says the authors propose an R-hat on rank-normalized, folded draws (their section 4) and recommend using the sample only when it is below 1.01, with four or more chains as the default; that they recommend requiring the rank-normalized ESS to exceed 400; and that their software bounds the ESS estimate by S log10(S). I checked each against pages 4, 5 and 8 of the held paper (SHA-256 equal to the register's): it now says what the paper says, with the recommending tone and the modified R-hat, so the earlier tone and R-hat objections are gone and clause_fair would be true for what the clause states. It stays 'by context only' because the rule names more than the clause carries: splitting, the pooled ranks transform, folding, and the bulk and tail ESS definitions (sections 3.1, 3.2 and 4.1 to 4.3), and a 400 line for tail-ESS, which the running text does not give; its support is the captions of the figures from page 13 on, which mark 400 as the recommended line on plots that include tail-ESS.
- credible_interval: The clause states only the update and the beta mean and variance. The rule is the median and the equal-tail credible interval. I read section 8.6 (the interval from the lower and upper tail percentiles of the posterior, chosen for convenience over the shortest interval) and the percentile and median definitions in section 8.4; Table 8.2 prints the medians used in the cases.
- gamma: The clause states the positive-uniform case only (shape equal to the total plus one, rate equal to the count, and Example 17's gamma(27,8)). The code also applies the update for a general gamma prior (add the total to the shape, the count to the rate), which the book gives a page later in the same chapter and adds that the same step also covers the flat positive prior; I read it. The clause omits it.
- gamma_cdf: The register's own-words clause for page 8.9 gives the continued fraction 8.9.2 for the upper incomplete gamma function with its phase condition, and says outright that the series 8.7.1 for the lower function is on a page not held. I confirmed 8.9.2 against the page's TeX, term by term as far as the page prints it. The rule also names the power series for the lower function, which I could not read in the held bytes; I rely on its being the standard series and on the numerical agreement with mpmath.
- mh: The clause states the general Metropolis-Hastings ratio, the accept-if-at-least-one and compare-with-a-uniform steps of Algorithm 27.3, and the acceptance function of equation 27.4.7. The rule is the symmetric random-walk case, which the source reaches in the next paragraphs (a Gaussian proposal with equal forward and reverse densities makes the ratio p*(x')/p*(x), equations 27.4.11-27.4.12). The clause does not state that reduction; I read it.
- moments: The clause states the update and the beta mean and variance (the mean and variance formulas numbered 8.3 and, separately, 8.5). It says nothing of a mode or a standard deviation, and nothing of gamma or normal posteriors. I read the book's summary section: it gives the beta mode, defines the standard deviation as the root of the variance, and Table 8.2 prints the means and spreads used in the cases. The gamma mean, mode and spread are in chapter 10 and the normal ones in chapter 11, outside this entry.

## What was not checked

A deliberately deceptive implementation shares the child process with the harness; the independent code review is what covers that limitation.

barber-beta, barber-evidence, barber-mh, barber-prediction, bolstad-14, bolstad-17, bolstad-20, dlmf-beta, dlmf-gamma, vehtari-2021: their full bytes were hashed by the issuing tool at issue; checks without the bytes recompute only the clause hash and trust this unsigned record. Nothing here shows that the bytes were held beyond that record, or that the source's URL still serves them.

- Issuer state qualified-draft: these checks were frozen after the code they check existed (a retrofit), so by the issuer's freeze rule they can reach qualified-draft at most. A named gap holds it at qualified-draft at most: the independent reader attested that a clause supports its rule only by its context (read by context only: convergence, credible_interval, gamma, gamma_cdf, mh, moments). A second route and invariants check these rules, and no value their source prints, by the independent reader's attestation (property-checked, no printed value: beta_cdf, convergence, evidence, gamma_cdf, mh, prediction).
- Each printed case quotes its source with its inputs and values in one passage: beta from Bolstad Example 28 (Archie's posterior), gamma from Example 17 (Aretha's), normal from Example 29 (Andrea's posterior mean, through her prior's standard deviation and the sample mean; its printed standard deviation is lost to the conversion) and barber_example from Barber 9.1.31. Bolstad's Example 14 and 20 posteriors and Table 10.2's moments are printed away from their data, so they stay as known cases the case author transcribed (printed: false), not machine-quoted ones.
- evidence is property-checked: Barber Example 12.2 prints the fair-coin evidences 0.0079 and 9.4 x 10^-21, but states their Beta(50,50) prior some 3,300 characters before them in the held file, beyond one quote, so no printed value can be quoted with its inputs; both stay as transcribed known cases. Evidence cases and generated inputs cover the beta-binomial model only; gamma-Poisson and normal evidence and Bayes factors remain outside this certificate. The posterior's moments and its median and equal-tailed interval are their own rules, moments (on exact.summary) and credible_interval (on exact.quantile): Bolstad Table 8.2's printed means, standard deviations and medians, and transcribed values of the second route for the gamma and normal posteriors and the interval's ends. evidence is checked on its beta-binomial form only.
- Property-checked, because their sources print no value G6's functions can be run on: beta_cdf and gamma_cdf (DLMF 8.17 and 8.9, held as page bytes, state the functions, their fractions and their identities, not values; the series, the continued fractions and the switch between them are compared with SciPy on generated and boundary inputs; Barber's printed 0.9673 checks beta_cdf's function under barber_example), mh (Barber prints the algorithm, not a run: draws are compared with an independently written route using the same seeded standard-library random stream), convergence (the paper, held as PDF bytes, states the thresholds and the S log10(S) bound; no computed R-hat or ESS is compared with a printed value: rank and folded R-hat and bulk and tail ESS are compared with an independent route; lag autocovariances use the 1/N normalisation, which equation 10 does not fix; tail ESS above 400 is G6's stricter extension) and prediction (the normal posterior mixture only, not beta-binomial or gamma-Poisson replication, alternate statistics or calibration). Their known cases are identities and the case author's arithmetic, none printed by the source.
- Each guard fires at its threshold, holds just inside it and fires on its recall set; G6's removal of it breaks its firing case, and a seeded change of its threshold or of a comparison at it is caught. What else its code does rests on the independent reader's word (effect_only). Their thresholds are G6's own. numerics checks the bisection bound of g6.core.special only (MAX_BISECTIONS); the 10,000-term bound of the series and fractions and the 128 bracket doublings are not reached by any case. bounds checks the observations' limits, not the typed input's ranges (the caller rule inputs). prior_shift checks the shift rule G6's prior-sensitivity reply applies (exact.prior_shift), not the reply's card.
- PyMC's execute/child_main path requires an action-gated compiler and starts a further process; the certificate sandbox forbids further processes. PyMC sampling, divergences as PyMC reports them and optional-library compilation are not checked here.
- Public request validation, dataset adaptation, large workloads, deadline enforcement, all quantile tails and accuracy over the entire continuous parameter space are not established by these finite cases.

## Record

```json
{
  "SPDX-License-Identifier": "Apache-2.0",
  "attested": [
    {
      "reason": "The DLMF page defines the continued fraction and its coefficients and prints no worked numerical value of the function, so no printed value is available to check this rule. The one printed value G6 can be run on is in Barber, and the separate barber_example rule carries it.",
      "rule": "beta_cdf",
      "tier": "property"
    },
    {
      "reason": "observations() either returns the observations as floats or raises an MLError; it does not alter values. The shared row check likewise only raises.",
      "rule": "bounds",
      "tier": "guard"
    },
    {
      "reason": "The paper's examples are plots of simulated chains whose draws are not printed, and it has no table of diagnostic values from published data. It does print a few values for an eight-schools run (page 25), but they come from a sampler's draws that the paper does not print, so G6's functions cannot be run on them and no printed value checks this rule.",
      "rule": "convergence",
      "tier": "property"
    },
    {
      "reason": "Example 12.2 prints the evidence for 5 heads and 2 tails and for 50 heads and 20 tails, but the fair-coin prior parameters appear in the text about 3,200 characters earlier, with equations and a figure between them, so no single quote of at most 1,500 characters holds the inputs and the printed value together. The cases are transcribed with printed set to false.",
      "rule": "evidence",
      "tier": "property"
    },
    {
      "reason": "The held page gives the fraction and no numerical value to run the function on, and the series page is not held, so no printed value checks this rule.",
      "rule": "gamma_cdf",
      "tier": "property"
    },
    {
      "reason": "Algorithm 27.3 and its text print no numerical output that G6's seeded sampler could be run on; its examples are plots of random draws. Only identities (a unit ratio accepts) can be checked, and those are printed: false.",
      "rule": "mh",
      "tier": "property"
    },
    {
      "reason": "check() computes the predictive interval and returns descriptive numbers beside the misfit flag; it changes no posterior and no label, and its only other effects are the refusals the rule lists plus a refusal for a non-finite replicated statistic and the Poisson arrival cap. I take the flag and the refusals to be its whole effect.",
      "rule": "misfit",
      "tier": "guard"
    },
    {
      "reason": "bisect_quantile returns the midpoint once the CDF residual is at most 1e-12 and otherwise raises NotConverged after 200 bisections; it has no other effect. Refusal is its effect.",
      "rule": "numerics",
      "tier": "guard"
    },
    {
      "reason": "Equation 18.1.45 is a general weighting principle for a regression predictor with hyperparameters and prints no numerical example, so no printed value can be run on G6's posterior-predictive replication.",
      "rule": "prediction",
      "tier": "property"
    },
    {
      "reason": "prior_shift only subtracts two posterior means, divides by the baseline sd and sets a boolean flag; it changes no posterior, label or draw. The flag is the 'note' effect.",
      "rule": "prior_shift",
      "tier": "guard"
    },
    {
      "reason": "checked() raises MLError for the faults the rule lists. When nothing is wrong it also computes the draws' mean, variance, sd and an empirical equal-tailed interval and returns them with the diagnostics; that summary is the sampler's descriptive output and changes no draw or label. I take refusal as its guarding effect, and that the summary changes nothing rests on my reading.",
      "rule": "sampler_metadata",
      "tier": "guard"
    }
  ],
  "component": "g6.ml.adapt_bayesian",
  "context_only": [
    {
      "context_attested": true,
      "reason": "Judged on the new wording: the register's clause now says the authors propose an R-hat on rank-normalized, folded draws (their section 4) and recommend using the sample only when it is below 1.01, with four or more chains as the default; that they recommend requiring the rank-normalized ESS to exceed 400; and that their software bounds the ESS estimate by S log10(S). I checked each against pages 4, 5 and 8 of the held paper (SHA-256 equal to the register's): it now says what the paper says, with the recommending tone and the modified R-hat, so the earlier tone and R-hat objections are gone and clause_fair would be true for what the clause states. It stays 'by context only' because the rule names more than the clause carries: splitting, the pooled ranks transform, folding, and the bulk and tail ESS definitions (sections 3.1, 3.2 and 4.1 to 4.3), and a 400 line for tail-ESS, which the running text does not give; its support is the captions of the figures from page 13 on, which mark 400 as the recommended line on plots that include tail-ESS.",
      "rule": "convergence"
    },
    {
      "context_attested": true,
      "reason": "The clause states only the update and the beta mean and variance. The rule is the median and the equal-tail credible interval. I read section 8.6 (the interval from the lower and upper tail percentiles of the posterior, chosen for convenience over the shortest interval) and the percentile and median definitions in section 8.4; Table 8.2 prints the medians used in the cases.",
      "rule": "credible_interval"
    },
    {
      "context_attested": true,
      "reason": "The clause states the positive-uniform case only (shape equal to the total plus one, rate equal to the count, and Example 17's gamma(27,8)). The code also applies the update for a general gamma prior (add the total to the shape, the count to the rate), which the book gives a page later in the same chapter and adds that the same step also covers the flat positive prior; I read it. The clause omits it.",
      "rule": "gamma"
    },
    {
      "context_attested": true,
      "reason": "The register's own-words clause for page 8.9 gives the continued fraction 8.9.2 for the upper incomplete gamma function with its phase condition, and says outright that the series 8.7.1 for the lower function is on a page not held. I confirmed 8.9.2 against the page's TeX, term by term as far as the page prints it. The rule also names the power series for the lower function, which I could not read in the held bytes; I rely on its being the standard series and on the numerical agreement with mpmath.",
      "rule": "gamma_cdf"
    },
    {
      "context_attested": true,
      "reason": "The clause states the general Metropolis-Hastings ratio, the accept-if-at-least-one and compare-with-a-uniform steps of Algorithm 27.3, and the acceptance function of equation 27.4.7. The rule is the symmetric random-walk case, which the source reaches in the next paragraphs (a Gaussian proposal with equal forward and reverse densities makes the ratio p*(x')/p*(x), equations 27.4.11-27.4.12). The clause does not state that reduction; I read it.",
      "rule": "mh"
    },
    {
      "context_attested": true,
      "reason": "The clause states the update and the beta mean and variance (the mean and variance formulas numbered 8.3 and, separately, 8.5). It says nothing of a mode or a standard deviation, and nothing of gamma or normal posteriors. I read the book's summary section: it gives the beta mode, defines the standard deviation as the root of the variance, and Table 8.2 prints the means and spreads used in the cases. The gamma mean, mode and spread are in chapter 10 and the normal ones in chapter 11, outside this entry.",
      "rule": "moments"
    }
  ],
  "digest": "48c0a82af6fd67d281c59511dcb05520ac7aa6e3c38b9a81bf6553dcc3c20cc2",
  "falsification": {
    "barber_example": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "a": "10000",
          "b": "10000",
          "x": "1"
        },
        {
          "a": "0.3114717308212884",
          "b": "10000",
          "x": "0"
        },
        {
          "a": "4689.898967876938",
          "b": "0.01",
          "x": "0.640524810897766"
        },
        {
          "a": "1",
          "b": "0.01",
          "x": "0"
        },
        {
          "a": "0.026005850058467627",
          "b": "0.030987256338403196",
          "x": "0.8824561068087002"
        },
        {
          "a": "0.07073638213322793",
          "b": "10000",
          "x": "0.6401753797853453"
        },
        {
          "a": "10000",
          "b": "0.020034291724155877",
          "x": "1"
        },
        {
          "a": "1",
          "b": "1",
          "x": "0"
        },
        {
          "a": "0.01",
          "b": "10000",
          "x": "0.9573921803278458"
        },
        {
          "a": "1",
          "b": "10000",
          "x": "0.19274750163795618"
        },
        {
          "a": "0.01",
          "b": "10000",
          "x": "1"
        },
        {
          "a": "10000",
          "b": "10000",
          "x": "0"
        },
        {
          "a": "1",
          "b": "1",
          "x": "0"
        },
        {
          "a": "1",
          "b": "0.01",
          "x": "0.9502674871120121"
        },
        {
          "a": "0.24378965751658196",
          "b": "1",
          "x": "0"
        },
        {
          "a": "0.05115512585606966",
          "b": "1",
          "x": "0"
        },
        {
          "a": "1",
          "b": "1",
          "x": "1"
        },
        {
          "a": "0.01",
          "b": "10000",
          "x": "0.4163377701111207"
        },
        {
          "a": "1043.4729272845375",
          "b": "0.015213119870376697",
          "x": "0"
        },
        {
          "a": "0.17637771403591124",
          "b": "1",
          "x": "0"
        },
        {
          "a": "10000",
          "b": "10000",
          "x": "0"
        },
        {
          "a": "10000",
          "b": "0.01",
          "x": "1"
        },
        {
          "a": "10000",
          "b": "1",
          "x": "1"
        },
        {
          "a": "0.01",
          "b": "10000",
          "x": "0.028757675893732237"
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "beta": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "model": {
            "alpha": "10000",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            4,
            2,
            8,
            10,
            4,
            1
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            4,
            8,
            5,
            10,
            10,
            6,
            2
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            0,
            1,
            0
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1,
            0,
            1,
            0,
            1
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1,
            0,
            1,
            0,
            1,
            1,
            0
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            0,
            1,
            0,
            1,
            0,
            1,
            0,
            0
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            5,
            2,
            5,
            1,
            9,
            9
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            7762,
            884,
            3248,
            5075,
            4228
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            338,
            9243,
            8605,
            2267,
            6602,
            7944,
            9668,
            6415
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            10,
            1,
            3
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            5,
            0,
            2,
            6,
            1,
            4
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            2237
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            8619,
            6759,
            3357,
            9717,
            1525,
            1935,
            333,
            6601
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1,
            1,
            0,
            0,
            0,
            1
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            844
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            1,
            0,
            0
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            3,
            3,
            6,
            5,
            3,
            5,
            10,
            3,
            7,
            0,
            4
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            6,
            7,
            10,
            10,
            5,
            3,
            1,
            4,
            2,
            8
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            1532,
            2843,
            3158,
            471,
            9853
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1,
            1,
            1,
            0,
            0,
            1,
            0,
            1,
            1,
            1,
            0
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            0,
            0,
            0,
            1
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            1,
            1,
            1,
            1,
            0,
            0,
            1
          ]
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "beta_cdf": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 28,
      "inputs": [
        {
          "a": "0.01",
          "b": 10000,
          "x": 0
        },
        {
          "a": 10000,
          "b": "0.01",
          "x": 1
        },
        {
          "a": 10000,
          "b": 10000,
          "x": "0.5"
        },
        {
          "a": "2.5",
          "b": 1,
          "x": "0.4"
        },
        {
          "a": "10000",
          "b": "10000",
          "x": "1"
        },
        {
          "a": "0.3114717308212884",
          "b": "10000",
          "x": "0"
        },
        {
          "a": "4689.898967876938",
          "b": "0.01",
          "x": "0.640524810897766"
        },
        {
          "a": "1",
          "b": "0.01",
          "x": "0"
        },
        {
          "a": "0.026005850058467627",
          "b": "0.030987256338403196",
          "x": "0.8824561068087002"
        },
        {
          "a": "0.07073638213322793",
          "b": "10000",
          "x": "0.6401753797853453"
        },
        {
          "a": "10000",
          "b": "0.020034291724155877",
          "x": "1"
        },
        {
          "a": "1",
          "b": "1",
          "x": "0"
        },
        {
          "a": "0.01",
          "b": "10000",
          "x": "0.9573921803278458"
        },
        {
          "a": "1",
          "b": "10000",
          "x": "0.19274750163795618"
        },
        {
          "a": "0.01",
          "b": "10000",
          "x": "1"
        },
        {
          "a": "10000",
          "b": "10000",
          "x": "0"
        },
        {
          "a": "1",
          "b": "1",
          "x": "0"
        },
        {
          "a": "1",
          "b": "0.01",
          "x": "0.9502674871120121"
        },
        {
          "a": "0.24378965751658196",
          "b": "1",
          "x": "0"
        },
        {
          "a": "0.05115512585606966",
          "b": "1",
          "x": "0"
        },
        {
          "a": "1",
          "b": "1",
          "x": "1"
        },
        {
          "a": "0.01",
          "b": "10000",
          "x": "0.4163377701111207"
        },
        {
          "a": "1043.4729272845375",
          "b": "0.015213119870376697",
          "x": "0"
        },
        {
          "a": "0.17637771403591124",
          "b": "1",
          "x": "0"
        },
        {
          "a": "10000",
          "b": "10000",
          "x": "0"
        },
        {
          "a": "10000",
          "b": "0.01",
          "x": "1"
        },
        {
          "a": "10000",
          "b": "1",
          "x": "1"
        },
        {
          "a": "0.01",
          "b": "10000",
          "x": "0.028757675893732237"
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "convergence": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 26,
      "inputs": [
        {
          "chains": [
            [
              1,
              1,
              1,
              1,
              1,
              1,
              1,
              1
            ],
            [
              1,
              1,
              1,
              1,
              1,
              1,
              1,
              1
            ]
          ]
        },
        {
          "chains": [
            [
              0,
              1,
              2,
              3,
              4,
              5,
              6,
              7
            ],
            [
              1,
              2,
              3,
              4,
              5,
              6,
              7,
              8
            ]
          ]
        },
        {
          "chains": [
            [
              "0.21017285757189352",
              "1.629676876733571",
              "0.8396562475895424",
              "0.24060876537704523",
              "0.5079393053084216",
              "-0.3762989827368788",
              "0.6286830299036819",
              "-0.18902391962380172",
              "-1.2368682521899537",
              "0.16730540739663713",
              "0.21570181962493162",
              "0.6498769970323206",
              "-0.06937031772398061",
              "0.36565073526058534",
              "-0.16648596887965628",
              "0.5409160218099984",
              "-1.9334907866116282",
              "-0.41359721622168344",
              "0.8986024546379241",
              "-1.34846686185975",
              "0.3129457221802907",
              "0.9244763642461189",
              "-1.0111724358931156",
              "0.39738753914533476",
              "0.8544665704439476",
              "1.4160089211911657",
              "-1.0310878174266076",
              "-1.8536981445920206",
              "1.1621247211668502",
              "0.10863612234960662",
              "-1.2627224226752647",
              "-1.8588200342007948",
              "1.1275845970832723",
              "-1.7177958728787415",
              "-0.282089453897024",
              "-0.7623170055477546",
              "-1.4339217458026692",
              "1.5921933551156382",
              "-1.207303439466255",
              "0.6568617298325883",
              "-1.715746380803143",
              "-2.4378936357643983",
              "-0.2422059457054626",
              "-0.1470710949714622",
              "0.8404413687816259",
              "-0.001177984486812278",
              "-0.33155043147397834",
              "1.132997880525756",
              "0.3034247683911273",
              "-1.2724246573741302",
              "0.5472775478608769",
              "0.3454886712151648",
              "-0.2576458131662118",
              "1.034977088644987",
              "-0.3760435724370712",
              "0.6278144101348513",
              "-1.222357808998277",
              "-0.7487857387157622",
              "0.6459954713145812",
              "-0.8449541921486041",
              "-0.18914278688901476",
              "-0.09859150523495863",
              "1.1539136774861394",
              "-0.05752118029710118"
            ],
            [
              "0.29281444837177695",
              "-0.07808764302770221",
              "-2.6903360424336995",
              "-0.31260645112159935",
              "0.5823833452801157",
              "-0.5895258824663454",
              "0.10017849254372901",
              "2.3795162427289345",
              "-1.4703193260370382",
              "0.10131695309777111",
              "0.31075312279937606",
              "0.33636927165736275",
              "1.198174716464079",
              "1.3089193150151957",
              "-0.6418912035600863",
              "-0.14800772886153535",
              "0.9834918955755558",
              "-0.268155462850995",
              "-0.43276622819546695",
              "-0.21384461244995556",
              "1.3356556492655542",
              "-0.6864919856456559",
              "-0.28441399587354077",
              "2.214527378971166",
              "-0.5244575349844061",
              "1.5509429556420482",
              "1.202432656121843",
              "-1.0184873410484103",
              "-1.7994242469366188",
              "1.7802718648297757",
              "-0.9361484716892328",
              "1.0669628604174397",
              "-0.5809520282502403",
              "-1.2911931130551864",
              "0.59529605312557",
              "0.3676014913049226",
              "0.012079737260828338",
              "-0.2242116567349841",
              "-0.09830530466649012",
              "1.258451763900462",
              "-0.6795200330860913",
              "0.9704768417014069",
              "-0.4655903501125094",
              "1.9734827603772533",
              "1.1224606866338185",
              "1.1186867354656087",
              "-0.5239115666476932",
              "-0.858620885402158",
              "0.07995695095549316",
              "-0.0956636380230389",
              "-0.5114968845400609",
              "-0.46592468448032864",
              "1.0095951274181818",
              "-1.2767155258601068",
              "0.2723660642857624",
              "-0.6197565143672303",
              "-1.105427497810168",
              "-0.695492372501481",
              "-0.22015981031430787",
              "0.21411563812553425",
              "0.15838191774285892",
              "0.3174548805497448",
              "-0.3759387738347595",
              "1.0940740435532987"
            ],
            [
              "0.010517880489955722",
              "0.7334270058899914",
              "-0.36301041244107246",
              "-1.4279464457935767",
              "0.4686912865959698",
              "-0.9565376499455622",
              "-0.7213878079299798",
              "-0.14809115110645532",
              "0.2561410959679389",
              "-0.132836921967443",
              "-0.3237126136418773",
              "1.1440091063002962",
              "-1.5096861306073972",
              "-2.0589598483546125",
              "-0.26837339311419317",
              "0.535782726803709",
              "2.1189474260805508",
              "2.3057841604726015",
              "0.23605693575326026",
              "-0.2812698183074538",
              "1.8995569540008566",
              "0.7152813204424993",
              "0.6693273752976427",
              "-0.6988649371430595",
              "-1.4548475901482236",
              "-1.0166168876208541",
              "0.0580038223951469",
              "0.33301038505912217",
              "-0.14422199231045685",
              "0.35152013848630226",
              "1.3403762588547803",
              "1.0283294935525644",
              "0.3801582888082553",
              "0.4101797036184358",
              "-0.4524844334434919",
              "-0.4947881252989319",
              "0.8459447492065992",
              "0.6849563450576728",
              "0.4809597385808111",
              "0.1024542543222644",
              "0.5201586144919252",
              "0.630395864406557",
              "-0.07820693286331881",
              "-0.7976055221913603",
              "-0.49335720147399265",
              "-0.2798979336115819",
              "0.4687139173639352",
              "0.9374072464508698",
              "0.8170150527797375",
              "-0.39573712439617026",
              "-0.8649702138957291",
              "1.8608424691639414",
              "-0.2647601541115767",
              "0.6755952065011162",
              "-1.9549303967803837",
              "-1.3153124510508327",
              "-0.7927797817719684",
              "2.060106289566571",
              "0.6449933777173511",
              "0.2610421434711032",
              "-1.0789641805240553",
              "-0.09141595802346636",
              "-0.12632948942936117",
              "0.27452907086781586"
            ],
            [
              "0.6046754027686472",
              "1.3014954960404772",
              "1.6145511801558063",
              "1.9045710396093813",
              "-0.10044678073395641",
              "0.26216061400406154",
              "-0.17901410679371388",
              "0.15245751926598583",
              "0.4496140722490729",
              "-1.1527316591799863",
              "-0.460361111335561",
              "-1.1707049077778624",
              "-1.3786846962487127",
              "1.0458372243572525",
              "0.87169737745766",
              "0.14180925641929942",
              "3.0413479905349625",
              "0.05861101760963017",
              "-0.5123132373187547",
              "-1.4388955365806915",
              "-1.2306767998772612",
              "1.2240323500087058",
              "0.4398508203641054",
              "-0.22666487311833183",
              "1.8291868814066747",
              "0.04950369069758764",
              "-0.29451092119051303",
              "0.8565410453387026",
              "-0.36178038831649495",
              "-0.3119228473934905",
              "-0.32270151835341565",
              "-1.1708204223475684",
              "-0.5696013649140799",
              "1.0381143904773715",
              "0.23020633486275965",
              "1.2147540448053196",
              "-1.989796162273639",
              "0.061245245180936436",
              "0.8006533095061323",
              "0.3236768222070596",
              "-0.17325144457659736",
              "-0.7426779084613004",
              "-0.21966341239571108",
              "0.4771341499443311",
              "-1.3389711676164984",
              "0.5026722605623091",
              "0.4257598817856465",
              "0.7395229040944651",
              "-0.33988612331010426",
              "-0.38743513213491987",
              "0.4584157937949076",
              "-0.013223278435253505",
              "0.2942534050937784",
              "0.24029375427204425",
              "0.5388275664725786",
              "-0.48715353028781827",
              "-1.0714615894707862",
              "0.030951841615804554",
              "-1.1957462622852546",
              "-2.2837005800645183",
              "-0.4107315725948739",
              "-0.4053083483492763",
              "-0.0032375666646728973",
              "0.2383125073625978"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.4771784731161137",
              "-1.761055430619301",
              "0.15627491928870807",
              "0.1705700197837139",
              "-0.10089780762847855",
              "-0.8314336201389487",
              "2.2766277572350315",
              "0.07110311989305629",
              "-0.3329319686737202",
              "-0.6697635166495912",
              "0.45287453003920497",
              "0.04627823260998376",
              "-0.10334399116925663",
              "0.5920514783912081",
              "0.8035823449174098",
              "-1.6051247751667788",
              "1.438891938158383",
              "1.9778083178438486",
              "1.216411795243146",
              "-0.49914571519092377",
              "-0.2805022452313377",
              "0.6751938759984286",
              "0.8553360113150141",
              "1.7091453163816732",
              "-0.6825101517526608",
              "-0.5494792093487337",
              "-0.9322656997006185",
              "1.5006812227092734",
              "0.2649925268532085",
              "-0.1841896267541605",
              "0.5314097033302518",
              "-1.7807179456336595"
            ],
            [
              "1.0783842747015404",
              "0.36444275209560306",
              "2.3154727573641365",
              "3.1349131458345525",
              "1.4177371502553457",
              "-0.7043070583513442",
              "-0.1608247006197736",
              "0.3673896232351659",
              "-0.3381629044288008",
              "1.7457822728476318",
              "0.8925068845864201",
              "-0.5224365680767526",
              "1.6139821482587866",
              "0.038986136260863447",
              "0.5693272777024996",
              "2.1381363215823157",
              "1.1116760346679104",
              "-0.10999896975265955",
              "-0.7160402314291634",
              "0.28388496199651403",
              "1.8673271057762708",
              "0.29063305184743093",
              "-0.4274790777873241",
              "0.5472633685660355",
              "3.3083173257571605",
              "0.558441977690511",
              "0.28142270024222693",
              "2.021562963525998",
              "1.6916756294748954",
              "2.2874164867187456",
              "0.11188405332655993",
              "2.049205792368733"
            ],
            [
              "2.0084475676031994",
              "0.583099760832571",
              "1.6022708300061517",
              "3.090320051991908",
              "3.388739488745932",
              "1.9535531015525605",
              "2.704180746373896",
              "1.46830927577553",
              "2.8604433304212895",
              "2.1670541668491046",
              "1.5512835372673237",
              "0.7340071995325612",
              "-0.2521180290344547",
              "2.3452581671903996",
              "1.6625662904826637",
              "1.7573369178335527",
              "2.078025590999082",
              "2.413221661406909",
              "2.558387921457597",
              "1.2808458952683601",
              "1.80724570640686",
              "1.87143747879563",
              "2.1952209891262306",
              "2.224521968781258",
              "2.1857676606473513",
              "1.9787341530146296",
              "2.6421137131934866",
              "2.257033116628258",
              "0.0780971688708414",
              "2.61683225374098",
              "3.5798421063327837",
              "2.5684576629732305"
            ],
            [
              "2.0735052800053895",
              "2.619806577909623",
              "4.905252528416336",
              "4.868956693157381",
              "3.1779581930887426",
              "3.6449200750961834",
              "2.9955849553156817",
              "2.5906538622544932",
              "2.9953530484022117",
              "2.673711331744702",
              "2.114492983152541",
              "3.322870566201641",
              "2.7064527855775813",
              "4.918821193719856",
              "3.9486358805393085",
              "4.107334542144538",
              "2.807662799211169",
              "4.3621025365229915",
              "2.1425184309124994",
              "1.4428725077089402",
              "3.0951588254798423",
              "4.660703273489642",
              "3.3251004238752317",
              "2.2088356904395363",
              "4.376040707301284",
              "3.3671653882493846",
              "2.194193362587079",
              "1.2875347057825053",
              "4.660715279276893",
              "2.3732522538026757",
              "1.6383448314485305",
              "1.9459985220346496"
            ]
          ]
        },
        {
          "chains": [
            [
              "-1.6158643236592471",
              "0.01987151096679085",
              "-0.19987796045171713",
              "0.25432409718722404",
              "0.9759878098526125",
              "0.28451988512488935",
              "0.597475151521154",
              "0.03388756886937827"
            ],
            [
              "0.14351715213300764",
              "-0.6569663652060287",
              "0.2935156903863234",
              "1.4927048796660296",
              "1.041806513639946",
              "-3.2417958617755285",
              "2.042745469445574",
              "0.19638935561105075"
            ],
            [
              "-1.6755531277621971",
              "1.8071208131623866",
              "0.5142721705667084",
              "0.37227683850878446",
              "-0.46666258384803516",
              "-2.6568840276520707",
              "-0.22499265968390247",
              "-1.4755213402804035"
            ],
            [
              "1.4139763364447369",
              "-1.1895177118270253",
              "1.6687129871306015",
              "-1.8022398045725296",
              "-0.38585279076813706",
              "-2.239746160758006",
              "0.9493013956711636",
              "-2.1865312687159686"
            ]
          ]
        },
        {
          "chains": [
            [
              "-0.9282570139720301",
              "-1.1191651767855264",
              "0.6408898477329101",
              "2.2041815268610385",
              "-1.0136215741361472",
              "0.2724641818127802",
              "1.511120944070444",
              "-1.0470516303594222"
            ],
            [
              "1.5118999034102885",
              "0.6943951166757891",
              "3.839073340329284",
              "-0.4385010191769556",
              "0.8283397978284945",
              "1.7798583357635938",
              "0.9875720247147113",
              "0.7278617389386168"
            ],
            [
              "3.7844928854849655",
              "1.9344500984901671",
              "3.519624606178784",
              "0.7033224001043532",
              "1.3943752775369287",
              "3.635372596862209",
              "1.4639395505707276",
              "0.4701700165416689"
            ],
            [
              "3.218255569097476",
              "4.040666679737837",
              "2.1655873889585164",
              "3.304946215814822",
              "3.281892205566745",
              "1.9816288943239515",
              "3.9552794808084126",
              "4.183224549729269"
            ]
          ]
        },
        {
          "chains": [
            [
              "1.6486313002508899",
              "0.726756401590249",
              "-0.3754151316810903",
              "0.014420604269871795",
              "0.16669778416273928",
              "0.46862984436866295",
              "-1.1805669979065057",
              "-0.5403522789053676",
              "-0.7396086955249501",
              "0.06073627500463097",
              "-1.8470479787615215",
              "0.3954617464978156",
              "-0.005786655025128873",
              "-0.09969583586590502",
              "-0.9217361853990074",
              "0.5458110551843278",
              "-0.5192909331937203",
              "-1.2177924856222768",
              "-0.21305745803484033",
              "-1.5899764803070493",
              "0.6185986834307773",
              "0.9845869336401449",
              "-1.2179573062401596",
              "-0.886878957688654",
              "-0.6976131933624146",
              "1.1544748309084163",
              "-0.8795651291283262",
              "1.5137050100055953",
              "-0.34046399178527764",
              "0.26094412116449384",
              "-0.7492010521441372",
              "-0.6748441548727548"
            ],
            [
              "-0.44447573231528903",
              "2.1377150076251628",
              "-1.4378760138996087",
              "0.4060023873219283",
              "-1.3312966304719014",
              "-1.214534736113169",
              "-0.13350940558046265",
              "-0.378764273981397",
              "-2.2575966467408497",
              "0.29540954810394293",
              "-0.768312327698168",
              "-1.5974191575151968",
              "-0.646264500603186",
              "-0.18013676029916326",
              "0.30390435051119447",
              "-1.039652129206103",
              "-2.6375965036490183",
              "1.4931733064993056",
              "0.3818793755691301",
              "-0.10538334742877709",
              "-0.4766679576175248",
              "-1.892616771389318",
              "0.4760552696734237",
              "0.6038196992570901",
              "2.4201603140856864",
              "0.12706889460125836",
              "0.6878519958633333",
              "-0.9005582423064897",
              "0.7535746881266725",
              "-1.3744527832778939",
              "0.4946227857417016",
              "-0.8792256629185697"
            ],
            [
              "0.3733386754012571",
              "-1.507677193452385",
              "-1.2182241332319448",
              "0.7506626497046245",
              "-0.8786991991703079",
              "-0.26387661080499214",
              "-1.3392785279379105",
              "0.26111870358273226",
              "0.4066363622292899",
              "-0.5234074117763718",
              "-0.4180096347016784",
              "0.6566034893382149",
              "-0.7692514641904706",
              "1.257412413544552",
              "-0.3066338161617308",
              "1.0410494115391407",
              "-1.931744414523327",
              "-0.2294328764614848",
              "0.8827852913062184",
              "0.9656415725353638",
              "0.011340586959894594",
              "-1.5865135828828034",
              "1.7113595486573718",
              "-0.3555862376913641",
              "0.8837779839456497",
              "0.8753737588878483",
              "0.18511406491793547",
              "2.018394582417139",
              "-0.5054392205944715",
              "0.5157653692298796",
              "-0.5392678156891169",
              "0.6438428634439868"
            ],
            [
              "-1.404866851459916",
              "-1.5264233326783474",
              "-0.5143009291918794",
              "-0.1943960925783026",
              "0.22142636507776814",
              "1.002754278423171",
              "-0.1868622497248591",
              "0.7186160161847921",
              "0.44932332863147373",
              "1.524499612745398",
              "1.01954376402598",
              "1.0426455144461615",
              "0.18871194827298776",
              "0.08318744819365609",
              "-0.9217525206867307",
              "-1.6693671246387876",
              "0.5417180281883383",
              "0.4888854516192618",
              "1.4942713664214091",
              "0.6851266934135145",
              "-0.4737853584952241",
              "0.059324429896665976",
              "-0.1694216364484289",
              "-0.18772985771942796",
              "-1.26404854499493",
              "-1.8067040959403204",
              "-1.0566456514876528",
              "-0.1504961228652162",
              "2.2560836482941564",
              "0.17295003491969485",
              "-0.6785402210326925",
              "1.9933358501698706"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.5730988212642449",
              "0.9950530300957388",
              "0.8199324446341523",
              "1.9523556862335782",
              "-1.1604861453365256",
              "-1.068167441863217",
              "0.01814987256568923",
              "-0.7012550391791192"
            ],
            [
              "0.7543903381915902",
              "0.3060764611844897",
              "0.7219018522838025",
              "3.259517549480547",
              "0.7370772925754192",
              "0.7418515180098844",
              "-0.014718196387692117",
              "0.2733760432111261"
            ],
            [
              "1.9917814827219873",
              "3.3417106187097225",
              "0.8777043352479836",
              "3.59627433029332",
              "1.1747826520078926",
              "-0.3423164136961834",
              "0.2962289906319109",
              "0.5660728773328909"
            ],
            [
              "2.8648921452071052",
              "1.9437675942198487",
              "1.257871131696179",
              "3.2377046561206066",
              "2.982090537077762",
              "3.6832994635054614",
              "3.437903037936594",
              "2.2200705307475745"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.6606699947754722",
              "-2.2344467818575247",
              "-1.1084521474429652",
              "-2.072443449944681",
              "0.5540812546888008",
              "-0.17970158565369765",
              "0.9505581765504587",
              "1.0647445701800367",
              "0.9815479289118221",
              "1.0675346642818884",
              "1.3449018966016917",
              "-0.6404513893523331",
              "1.8409890913338565",
              "0.436749670030955",
              "-0.49500876661345483",
              "0.3676357881212935",
              "-0.2302405007965298",
              "0.3556079344619141",
              "-0.13258300457318306",
              "0.5427556023916811",
              "-0.4649540379579955",
              "-0.16331823590491368",
              "-0.24544082912395382",
              "-1.2888467759235773",
              "0.9815430862416479",
              "-0.4829392038199858",
              "0.3733826487254426",
              "-0.8436796984669543",
              "1.8516174028354087",
              "1.1355554685395814",
              "-0.860452969448736",
              "2.0988993085764225",
              "0.9201119948539329",
              "-2.0840970953231865",
              "-0.16011363666877187",
              "-1.2016613470750306",
              "0.7368021263321634",
              "-0.1923045176514142",
              "-0.11505572863876878",
              "-0.958506141806291",
              "-0.3335589680837687",
              "-0.641974944182909",
              "0.4839066202472102",
              "0.11117988010105151",
              "-1.342977179231684",
              "-0.4012952405371193",
              "-1.268705278510308",
              "-0.5398249675052078",
              "0.5946684212768503",
              "0.046145580398980535",
              "0.2616284790198984",
              "1.5429248152710135",
              "-1.5628380855648523",
              "1.6565406110723613",
              "-0.8881223585782871",
              "0.036782045176926736",
              "-0.059864584513981356",
              "-0.08612899388474293",
              "-0.8317904838311811",
              "0.8180031697098729",
              "1.2552667192281115",
              "0.6024178399675959",
              "1.3271913104540136",
              "0.7054058201191609"
            ],
            [
              "-0.12801503546446735",
              "-0.6493668132667167",
              "-0.07848977609384544",
              "-0.8234385353961278",
              "-0.0568918304905317",
              "-1.8254096457324396",
              "1.6656328043120139",
              "-0.7541750930928082",
              "-0.3062677344229625",
              "0.32540043544707675",
              "-1.1893115825139473",
              "0.48871483029948415",
              "1.753044221253739",
              "-0.6572666858894953",
              "-1.0862813730869831",
              "-0.32038984702008744",
              "-1.124392863910181",
              "0.5151344705607821",
              "-0.9988354392712768",
              "-0.6084558331286392",
              "0.5764617179992806",
              "-0.07038303216995168",
              "-0.08560474379884209",
              "-0.4403294136921758",
              "1.561157367732557",
              "-1.6087773707452326",
              "-0.7719698908186201",
              "-1.303667432996936",
              "0.35306038299105946",
              "1.4371370619804145",
              "-0.8428236582390811",
              "-0.443525118904069",
              "0.2098935212640729",
              "-0.3668747093667877",
              "0.05035373579444791",
              "-1.7918869086057319",
              "0.09077286202716461",
              "-1.070351725272796",
              "0.6304964173337746",
              "0.6672714521814047",
              "0.923477543216821",
              "-0.3434536148850098",
              "-0.7362437217134437",
              "-1.4544307038301882",
              "-0.5311499913901567",
              "0.37379235259817545",
              "0.8841543011077215",
              "0.28753276683992013",
              "0.5648844363282182",
              "1.11889904569112",
              "0.22783918510663526",
              "0.40987310907222785",
              "1.20038211089242",
              "0.6690912164629932",
              "0.5633174222238662",
              "0.4091481219369859",
              "1.2472715464668473",
              "0.982360531660297",
              "2.188316544741536",
              "-0.02528086404755303",
              "0.38746315608547377",
              "0.504292361841209",
              "0.22216289769746744",
              "1.428763240689264"
            ],
            [
              "1.3089921723070654",
              "-0.8383864912518044",
              "-0.6635526573040815",
              "0.9919510900850002",
              "-0.485572000404936",
              "-1.8780786592997973",
              "-0.9623427364989201",
              "-0.6500493952535029",
              "0.5835869831702585",
              "-0.341532115352563",
              "-0.8108663954341608",
              "0.6955676295600215",
              "-0.013632060421779002",
              "-1.1305518295670058",
              "0.14526005985013057",
              "-0.02158564568346133",
              "-0.228987812895304",
              "0.5672255518482867",
              "1.10864980506825",
              "-0.3509641504041072",
              "0.8507440374927944",
              "-1.4087820758568865",
              "0.33467827937248007",
              "0.07258750487157783",
              "-1.4220365782044775",
              "-0.24249049145794643",
              "-0.22104587353383565",
              "2.238307756113633",
              "-0.20173644328828644",
              "-0.953707690015543",
              "-0.5310593649953468",
              "-2.0483970819543447",
              "-0.456675200347604",
              "-0.47475253415463037",
              "-0.85250271932785",
              "0.13051134941665143",
              "-0.28044709061963236",
              "-0.3987193468786918",
              "0.7698140602562642",
              "2.073507350152454",
              "-0.08152645757521526",
              "0.7200361414338952",
              "0.41643775606480027",
              "0.650081991000139",
              "-0.3275517762235012",
              "-0.05763764171935826",
              "-0.07995514433725859",
              "-1.2028568952498944",
              "0.731434483256935",
              "0.3519400170324216",
              "-1.0023340779776788",
              "-0.8567819802521885",
              "1.4975482458398597",
              "0.1818017517946684",
              "1.0877981504113787",
              "-0.1726107024789414",
              "0.734333484945183",
              "-0.017936154339161625",
              "0.5020306843306201",
              "-0.8094403423161483",
              "-0.37222631910948234",
              "0.09694848165166903",
              "-0.4074456885849278",
              "-0.09247115576892906"
            ],
            [
              "-1.2859627275681884",
              "0.5337140419815105",
              "0.502396080801522",
              "1.7641970488987315",
              "0.07642165895255282",
              "-0.44643821121293215",
              "0.017939256646729795",
              "1.251337974344625",
              "-0.10563726200766688",
              "0.17296582082095746",
              "-0.8318786562750997",
              "-2.11983573126435",
              "0.04434389507230829",
              "0.6038400894235956",
              "0.941747953520438",
              "-0.9192480342553946",
              "-2.042477509627001",
              "-0.49683189573173614",
              "-0.3199145275323003",
              "-1.1047823210462084",
              "-0.3155885670974339",
              "-1.2998951724131445",
              "2.7030654914229153",
              "1.5892427550815125",
              "-0.2382401787165227",
              "-0.370636798150084",
              "-1.701319083867629",
              "0.3130874367495444",
              "-2.345770966552261",
              "1.2692151321380898",
              "-0.0459854973241649",
              "-0.4991411553365719",
              "-1.0463180252785813",
              "-1.3444027792435875",
              "-1.2216451992912942",
              "-1.250282915342746",
              "1.3820067311315922",
              "-0.3169121344492316",
              "0.7688406756439825",
              "-0.633506154598904",
              "-0.3744271091603606",
              "0.38828838672137067",
              "1.2824575632923159",
              "-0.8954759419215286",
              "-1.5167216221506958",
              "0.32862973826243014",
              "0.5343822932397568",
              "0.496998869340775",
              "-0.5243767473468717",
              "-3.608534208074586",
              "-0.7081334101862451",
              "2.5748621614159664",
              "-1.4514369160719465",
              "-1.5687566529518069",
              "-0.06741042081860549",
              "0.3795941474731723",
              "0.4045870030867533",
              "-1.1482089916814315",
              "0.8682479252460444",
              "2.638805804416819",
              "1.1778337212489394",
              "-0.8945719999961588",
              "0.8591341827091181",
              "0.11716507469876536"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.42776205566315273",
              "1.107973293544335",
              "0.35414294352965126",
              "1.495551182124962",
              "-1.0921294959877361",
              "-1.5458008394814815",
              "1.7560932751044769",
              "-0.1829076672035468",
              "-0.8397802834230284",
              "-1.5299610034475695",
              "-1.0989718523024754",
              "0.5913591314694608",
              "0.5517781341975354",
              "0.6544045585006959",
              "1.6044311887390954",
              "0.08199705489889464",
              "-1.512415353597179",
              "-0.06836100538442658",
              "0.12004769796519899",
              "-0.6304038060809498",
              "0.6007791925538655",
              "0.33833309788486865",
              "0.6086708663974596",
              "0.40063692550136754",
              "0.5248436321972658",
              "-0.1050151191241877",
              "-0.1653756454305535",
              "0.41518139213483796",
              "-2.659173382195327",
              "-0.12193764629536119",
              "0.2983021457650299",
              "0.06160845353672517"
            ],
            [
              "0.26482940726070403",
              "1.8397648236540327",
              "0.9643042560827269",
              "-0.7967259971194363",
              "0.9349020226538807",
              "3.0322596565552313",
              "0.014131030335750694",
              "2.507721941356822",
              "0.532021343085197",
              "-0.2841768872529382",
              "2.086946239430228",
              "1.2430540815167435",
              "0.9622395856793169",
              "0.8509429998173292",
              "1.7619523692204728",
              "2.5025449384534566",
              "4.084694071879365",
              "-1.587422743193497",
              "0.6405697654472018",
              "-0.33628358859221574",
              "1.2750628304744387",
              "0.3697681369651713",
              "0.9137559283598922",
              "1.1270210902877054",
              "-0.918256461989233",
              "1.9784588025988832",
              "1.0764627843062682",
              "1.1390289212758073",
              "0.6122032602108369",
              "2.148012130809266",
              "0.48312259185582196",
              "0.7789453108469502"
            ],
            [
              "2.707585238834051",
              "1.9979901921208807",
              "1.6143130042274363",
              "2.0484013426430554",
              "2.830988122702937",
              "1.4906583060587675",
              "1.5013151469001853",
              "0.11577189645828323",
              "0.9986102433489545",
              "1.4428144722828824",
              "2.5224403717062245",
              "1.3818984802339136",
              "0.6892969038046912",
              "2.160644352966484",
              "2.9703643940126607",
              "1.7441510897685815",
              "1.7344488783728016",
              "1.550166480007574",
              "2.073678230095971",
              "1.2834192011137429",
              "4.167114848413242",
              "1.9566972237029105",
              "0.8398092646778279",
              "2.8159008609913876",
              "2.174189423911236",
              "1.9527134754343267",
              "2.6187017048196575",
              "1.7664278995928342",
              "0.4084821798717728",
              "2.164007635682606",
              "3.612580292922642",
              "0.4632127257116201"
            ],
            [
              "2.5639015076421767",
              "2.892453167344681",
              "2.362297898939403",
              "1.4281304444037186",
              "1.4978771888974318",
              "4.131635540392373",
              "3.269154205834714",
              "3.2328556336701384",
              "2.1876639800864073",
              "3.4902798352108393",
              "2.871227530630563",
              "3.510881682141008",
              "4.493848266944314",
              "1.400410398207364",
              "3.421391457353846",
              "2.990054567751912",
              "4.443319341109328",
              "3.010127736530804",
              "2.193867215317952",
              "4.097047301511177",
              "3.2378834791122193",
              "3.4542624366212733",
              "1.974175158190194",
              "3.7745626279941087",
              "2.805848802681262",
              "3.7720903627590205",
              "2.0761529478726573",
              "4.232116944781229",
              "2.738269448368758",
              "4.665540127309757",
              "4.138706451051704",
              "4.114196755866967"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.6270507019292895",
              "-2.6523850013934824",
              "-0.18779469920547776",
              "0.31441549477185404",
              "1.10288730684519",
              "-1.0017982724910777",
              "0.33110969214155883",
              "0.9547893173573856",
              "1.5679762048610293",
              "0.26891846578619116",
              "-0.06424679480756534",
              "-1.0043329683862083",
              "-0.44033403928155135",
              "0.43854907422527045",
              "-0.16034844248008984",
              "-0.2545209341686627",
              "-0.7163842197713981",
              "0.40445617437172743",
              "-0.4964151405621333",
              "-0.7060343428247862",
              "-1.2686840680392377",
              "0.4701662814014691",
              "0.18625843283820753",
              "1.5790481271711343",
              "0.9353041082156413",
              "-0.29728695229708535",
              "-0.6329032565498665",
              "-0.04908138465757439",
              "-1.1314746286481183",
              "-0.6625858576981072",
              "-0.13251094013148368",
              "0.7962262966690163",
              "0.2009266552106297",
              "-1.1270891484222512",
              "-0.35180108517750597",
              "-0.6200322901295596",
              "0.18165241915430563",
              "0.7549487383963447",
              "-0.1900180433649954",
              "-0.3504270851971869",
              "0.31530461145042477",
              "0.2909820039399209",
              "0.7821339912574343",
              "-0.35559739148926806",
              "-0.28779430822199004",
              "0.08953606142435344",
              "-1.6841460579809144",
              "-0.9940163076901998",
              "-1.0329295968828687",
              "0.5611502658157255",
              "0.7929855250542595",
              "1.3071791294188602",
              "-0.04239433241974577",
              "0.5013703704074661",
              "0.6096574149004619",
              "-0.5384679902678968",
              "-0.035088883406248605",
              "1.6208892971332345",
              "-1.0970308332653378",
              "0.40729089052175294",
              "1.1797596268966668",
              "0.5984529129352252",
              "1.1082131943129525",
              "-0.1470007568687759"
            ],
            [
              "1.6190919599710032",
              "0.7567316653350051",
              "-0.9066284842451129",
              "-0.23559065545231306",
              "0.6903081542656828",
              "0.14505707237827892",
              "-0.72547729898786",
              "1.8080235843652188",
              "0.6589962617813825",
              "-1.1039527218383274",
              "-0.3035325304499219",
              "0.9200508047731981",
              "-1.1659292829152443",
              "-1.0264869747804255",
              "1.262299651475547",
              "0.931490081247909",
              "-0.25507403724715605",
              "0.7694496180786619",
              "0.052104518254184384",
              "-1.7222164979152854",
              "-0.04489654425413825",
              "0.2740646854838378",
              "0.8538158316527884",
              "1.2738942363871253",
              "1.2827806406618834",
              "0.5637652918624285",
              "-0.173855198328976",
              "0.24294930363416078",
              "-1.278710015099528",
              "0.8433329132798173",
              "-0.22252948169971987",
              "-0.9622958032577529",
              "1.2287643199202627",
              "-0.2807206754635603",
              "0.16468996618484155",
              "0.9548921537735211",
              "1.4786378585048219",
              "-0.667332248621233",
              "-0.2521458539611734",
              "0.26660546257958995",
              "-1.3343849449658638",
              "-1.976489249716873",
              "-1.0221151777457775",
              "2.433762156042514",
              "-1.2844399667213802",
              "1.4851384200171456",
              "2.4426363082639604",
              "-0.05208852651544493",
              "-0.4790428013359964",
              "1.3768268720052923",
              "-0.588015256634816",
              "0.9760069288490332",
              "-0.8388179741517527",
              "-0.8720474239726919",
              "0.4795109321687008",
              "0.1217123869128427",
              "-1.204136421026826",
              "-1.2011247047372695",
              "1.2474012375979004",
              "0.28192476531453003",
              "-0.11639842321430116",
              "-1.5412640960324415",
              "-0.9807874075796619",
              "1.4851798670572656"
            ],
            [
              "-0.6870534317372101",
              "-1.146638291890941",
              "0.6346991519586709",
              "1.230522936612756",
              "-0.4259386931633129",
              "-0.487112745185323",
              "-0.4090866805386266",
              "-0.981204215697459",
              "-0.15871973611043888",
              "-0.6230084541291072",
              "0.7125539034680921",
              "-0.2998401099535375",
              "-0.1793029891668878",
              "-0.15183220500938166",
              "-0.4720262420287513",
              "-0.578477715108848",
              "0.5903788178018248",
              "1.8250704681806704",
              "-0.30434469508361683",
              "1.4159486293944727",
              "0.02180143246922306",
              "-1.2911686120122212",
              "0.22893531738340478",
              "0.6199436023364528",
              "2.213455070783816",
              "-0.17809639300933355",
              "1.0396104594697322",
              "-0.08012938061791175",
              "2.0885083476790385",
              "0.4983523673246113",
              "-0.11259213250036115",
              "0.979520878317353",
              "0.24658440072428078",
              "0.0885252756276973",
              "0.3170043957140187",
              "1.4567299113776766",
              "1.958236047209419",
              "0.6312561550247331",
              "-0.24039833218052387",
              "0.23278136583590836",
              "-1.3877656613253038",
              "1.506587142739889",
              "-3.6735207653915127",
              "-1.6572022048111164",
              "0.39117275916708927",
              "0.6928430681521434",
              "1.6308918055003465",
              "-0.005985000280795738",
              "-0.061680870170437",
              "1.4317617325580025",
              "-0.3247439591354233",
              "-0.8431194105164925",
              "-0.33545501656225163",
              "-0.2878692193499983",
              "0.4433633242565982",
              "0.17410227482801854",
              "0.15080099672125868",
              "0.5205694436131907",
              "-1.139367470982437",
              "-0.059153394607549536",
              "-0.4602752794669609",
              "-0.9136170107035353",
              "-1.4522329159427994",
              "-1.0523400748906298"
            ],
            [
              "-1.4339788605760049",
              "1.205354347148596",
              "-0.5754195370856197",
              "-2.186090543594424",
              "-0.46008552689922855",
              "-0.3476078399374183",
              "-0.05836789112249274",
              "0.3669177970392612",
              "-1.1020222858755906",
              "-1.5354364260717555",
              "0.6997155129261605",
              "0.3506159292286464",
              "1.4261928166031819",
              "0.632975837928174",
              "0.5294558859462288",
              "1.0358700067741688",
              "0.6903253181606885",
              "0.8295072172383469",
              "-1.4399934262917045",
              "1.6570853710139897",
              "-0.45481400140374184",
              "-1.036965686579455",
              "-2.119157348954694",
              "0.7687527160289953",
              "0.30908296798855783",
              "1.4322473810709448",
              "0.23943518371790695",
              "0.7181339232983079",
              "0.006501767501287503",
              "0.4559669327680247",
              "0.7802801499268517",
              "0.9794925459513113",
              "-0.7269068829439256",
              "2.2987992805247224",
              "0.6079160321743124",
              "1.3821956616493178",
              "-0.12979998143419813",
              "-0.9084549619932085",
              "0.20025111844334464",
              "-2.199066763210221",
              "-0.2313673202208122",
              "0.5768315450490675",
              "1.8215162385356436",
              "-0.5112417097007036",
              "-0.7654880493784217",
              "-0.6464364211836164",
              "-1.5780210535592598",
              "0.35937116728637",
              "1.0245950665963282",
              "1.472018909200866",
              "-1.4583725644766714",
              "-0.6119772964614789",
              "1.5357394608330983",
              "0.0885669906051545",
              "-0.862154915987456",
              "-0.6117310121622186",
              "0.9676944825001872",
              "-0.17612061766546105",
              "1.8572798775578931",
              "-0.607851523639864",
              "1.298195778339144",
              "0.39840379998824105",
              "0.9187709805129352",
              "-1.0981871743738516"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.7226052890336776",
              "0.2040905839987044",
              "0.04067551778115952",
              "-0.06402008933956083",
              "-0.9323843822758189",
              "-1.6813718968041034",
              "-0.4292224413085153",
              "-0.9446901797230023",
              "-0.11466482755271379"
            ],
            [
              "0.5757563980075036",
              "0.896127761808728",
              "0.3390491191037759",
              "0.5274805682663777",
              "0.6461446399989965",
              "0.7953661781028565",
              "0.22907310225987665",
              "0.7490635665105101",
              "1.5383415811018155"
            ],
            [
              "0.1199168689954",
              "0.6074191467428793",
              "2.6457690505701894",
              "1.6728927990961813",
              "0.43920211462773917",
              "2.7195179791702166",
              "2.5325866973114213",
              "-0.2799363175904035",
              "1.0182219847905483"
            ],
            [
              "3.6448124006344482",
              "2.3465141437896193",
              "2.9485676328724084",
              "3.840049334315908",
              "3.709796082748043",
              "3.1116207219525576",
              "2.5234545730376343",
              "2.3705625061852125",
              "3.2727491348231323"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.49718570519180183",
              "0.05656151645279195",
              "-1.74935356434428",
              "-0.09252771407181815",
              "1.53126854781223",
              "-2.255475135433345",
              "0.37089808090112797",
              "0.31986446424426784",
              "-1.622374281513438"
            ],
            [
              "2.1762830820952566",
              "0.829792636440783",
              "0.6066145976629436",
              "-0.1427132541573357",
              "-1.3658569502054894",
              "-0.13656281010082427",
              "-1.2158403784596628",
              "-1.28358400145384",
              "-2.8933017170570445"
            ],
            [
              "0.43217614028215046",
              "0.6103198231506779",
              "0.5223847194227611",
              "-0.37507264013720043",
              "0.541421028674959",
              "-0.4333516316610595",
              "2.061806618359208",
              "-0.004388381090786098",
              "0.6372133598363856"
            ],
            [
              "1.700602133735984",
              "1.582500639268443",
              "1.9598551936963373",
              "-0.7413141608991891",
              "-1.5568483669493762",
              "-0.4572306582869814",
              "0.021523437724582095",
              "-0.36039575607111995",
              "1.6524250843827533"
            ]
          ]
        },
        {
          "chains": [
            [
              "1.456744557521195",
              "0.08795418021687951",
              "-1.4585015710918219",
              "-0.657107586051727",
              "0.5873364521032967",
              "1.0346149903764212",
              "0.5255316166482054",
              "0.5744387084539921",
              "-0.06044084419143214"
            ],
            [
              "-0.020960673878620995",
              "1.9420749804807098",
              "1.2522284103970343",
              "1.5358178109979166",
              "1.7240233091444344",
              "0.4673687713289256",
              "1.1724665020025453",
              "1.3939173675691023",
              "0.729190885765834"
            ],
            [
              "2.3232263180885013",
              "1.5078609311864106",
              "2.2395921809246646",
              "3.5264261926794385",
              "3.6662947711594756",
              "1.9321729229746483",
              "2.577904405853011",
              "2.8215857531305595",
              "1.2629475779699115"
            ],
            [
              "2.229175016270415",
              "2.0031174084240613",
              "3.673318053860556",
              "3.2398862800656865",
              "2.5245871991442677",
              "3.247851289461317",
              "3.3215693805694535",
              "2.577932576171653",
              "3.746697180589063"
            ]
          ]
        },
        {
          "chains": [
            [
              "-0.9391231860809546",
              "-0.3846606509980779",
              "-1.8332719641912076",
              "-0.5027895405553391",
              "0.4965857503584976",
              "-0.2109968724803366",
              "-0.5324085746667127",
              "2.1168239648234586"
            ],
            [
              "-0.5651084088972702",
              "2.1680454148082493",
              "-0.8598935415862377",
              "-0.0434668461964538",
              "-0.3805293007897781",
              "0.686554361352707",
              "-0.11130373623814016",
              "1.107996013011821"
            ],
            [
              "0.14238075627358704",
              "0.5456284168114012",
              "0.5150504273062033",
              "1.2278730754200646",
              "0.34848139702269343",
              "-0.837584027336109",
              "1.0682376597886112",
              "0.8197495767177312"
            ],
            [
              "-1.1070164145136614",
              "-0.5473783027794283",
              "1.2406583080605573",
              "0.036327323347645546",
              "0.42486018529655745",
              "-0.401310288326842",
              "-1.2279517750307463",
              "1.6923145561606256"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.12354032896811074",
              "1.3686410378952134",
              "0.25119196771980334",
              "0.33721200240803473",
              "0.5921896975612677",
              "0.8434671167461714",
              "-0.5079282519500365",
              "-1.4267675561957436",
              "-0.027793000493189446"
            ],
            [
              "2.7161502462155793",
              "0.8494145776165949",
              "0.923334121610683",
              "0.6991219157833974",
              "-0.04080178787839106",
              "2.1559513981840572",
              "1.3596471342592533",
              "0.7500399358788208",
              "0.6393304199072603"
            ],
            [
              "3.0803750728851043",
              "1.8085723379359369",
              "2.359731462132652",
              "1.4686961182877445",
              "1.1546979689371515",
              "3.882934778454958",
              "2.789303592577423",
              "0.6329886028932821",
              "1.4299324297312257"
            ],
            [
              "2.596434728768312",
              "3.618878256803839",
              "4.702716656516569",
              "4.307568560344151",
              "2.9334053265345315",
              "3.257128115745659",
              "4.847642768718596",
              "3.208732670264334",
              "3.050546296214563"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.1979060406193387",
              "0.6598245507765164",
              "-1.5625466762055522",
              "0.3615575803716595",
              "0.5806146200003832",
              "-1.1040633543724319",
              "0.11993787264592815",
              "0.006479563244410791",
              "-0.55634796376191"
            ],
            [
              "-1.7463009377811538",
              "-1.0224169657099988",
              "-0.4532044670886659",
              "-1.439458480632327",
              "0.3884865778516069",
              "-0.19215812770125051",
              "-0.33818165075444107",
              "1.2485201140002156",
              "1.198900440686014"
            ],
            [
              "0.2685382620365582",
              "-0.05698287271814628",
              "-0.6708795164094452",
              "0.4590492095626679",
              "1.0977489453304923",
              "-0.6766656501181663",
              "0.16947122509200074",
              "-0.17024043825855895",
              "-0.9443743950560526"
            ],
            [
              "0.3222506157413285",
              "-0.2557561211043975",
              "0.9203040848467055",
              "0.43854080489269354",
              "-0.67684988019563",
              "-0.6059329824846902",
              "-1.0905992324425862",
              "-0.6750369996995573",
              "-2.0659101311690278"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.05029317878874462",
              "-0.3962386193103784",
              "1.0874462567629717",
              "0.43806325322581596",
              "1.894981680769086",
              "0.393121851803393",
              "1.228140574298453",
              "1.0112466007318703",
              "-0.8971613541753714"
            ],
            [
              "2.1254013795223514",
              "0.7993569533207072",
              "1.9931624024585162",
              "2.0985472685206084",
              "1.332660797121913",
              "-1.801077648204",
              "1.292704129238647",
              "0.008307485713302754",
              "0.9465201666274661"
            ],
            [
              "2.996064876678127",
              "2.3666946413372543",
              "1.8399076594600894",
              "2.470824451557374",
              "2.5398419416752738",
              "1.164209480994943",
              "2.0564788398722493",
              "1.9856462040605605",
              "2.1387474374590107"
            ],
            [
              "3.9192040825157957",
              "2.2115912693524766",
              "2.6766972786797654",
              "2.9982457749104388",
              "3.058130178973678",
              "5.4889951836773605",
              "2.4360122391065975",
              "3.4743973457954853",
              "4.045315091393683"
            ]
          ]
        },
        {
          "chains": [
            [
              "-0.18291262770988936",
              "-0.46006916479528037",
              "1.517638927060891",
              "-0.29008695058793155",
              "-0.09592467927973658",
              "0.37378417520306506",
              "-0.6962109869174853",
              "0.2934548366468439",
              "-0.020944419667174863",
              "0.5730715347762896",
              "-1.0514109931807623",
              "-1.2846062167099381",
              "-2.1494081751899854",
              "0.6950247697509129",
              "-0.7498179637207176",
              "-0.6978928772143798",
              "1.7565255398104318",
              "0.6563654942011565",
              "1.942707608171145",
              "0.4987188553889528",
              "-0.2535295898583154",
              "-0.023821741838435884",
              "0.3987156009310482",
              "1.5896873410388892",
              "0.8752775134231285",
              "-0.7840662987182805",
              "0.23340168705588393",
              "2.2746213539279427",
              "-1.175341772622418",
              "-0.46203427865433344",
              "-0.16139246309002253",
              "2.092203648441936",
              "-0.15758452445029913",
              "0.43985562111824894",
              "-0.10948300256508325",
              "-0.3062988528516897",
              "0.5356055408863547",
              "0.3699831158672877",
              "0.6697345782374535",
              "0.6717009772390963",
              "-1.1268647768102262",
              "-0.5339118704219512",
              "-2.1197738614068986",
              "-0.828591762778367",
              "0.36307691341958925",
              "0.2233952143584368",
              "0.37151135871131746",
              "1.195163801620212",
              "-1.4251649693445492",
              "-0.6254660146667295",
              "0.36043255282459263",
              "1.399503900989079",
              "-0.564967954354632",
              "1.373786391714276",
              "1.5093021675890936",
              "1.369887430674865",
              "0.8755132069709379",
              "0.7598188495929534",
              "1.4274700764926287",
              "-1.2933530376630058",
              "-0.28314656602067334",
              "-0.4735600135497222",
              "0.6052598429470653",
              "1.3287982409723016"
            ],
            [
              "2.261480319146898",
              "-0.3683483393637461",
              "0.26188444581276205",
              "0.11562992075161915",
              "-0.5092469141983678",
              "0.12930585874423706",
              "-0.7550770896208032",
              "-1.2721725333888463",
              "-1.456029985390404",
              "-0.04735316213577967",
              "-0.46448002278784806",
              "0.33317996288617024",
              "0.42770290366116726",
              "0.8561222696481137",
              "-0.9913068902291533",
              "-0.04502556416566783",
              "-0.6478502145182885",
              "-0.601697670207737",
              "-0.05188948749341726",
              "0.6287108833409469",
              "2.7242412397493645",
              "1.1764093725391094",
              "0.9134928101649216",
              "-0.18970724385167959",
              "0.4144593220318509",
              "-0.24928144335249058",
              "1.7596409855103614",
              "1.1008032379863186",
              "1.0031018815471668",
              "-0.2900822510986911",
              "-0.5399450239423427",
              "0.3948842618153492",
              "0.37757105447827843",
              "-0.30422193820728527",
              "-0.8827599035270213",
              "0.4930646644608512",
              "0.6464245190965379",
              "1.7596756685197876",
              "-1.5337914032992952",
              "0.47874529791657494",
              "-0.8051439372581637",
              "1.0163497560496841",
              "-0.07328087369585923",
              "-0.6517609363452133",
              "0.18682590483184391",
              "0.4334664146115932",
              "-0.6566558532282372",
              "0.6477241287669075",
              "-0.9461999085439379",
              "-0.687862003218811",
              "1.2628346859230115",
              "-0.4291781527066112",
              "-2.6756573249178874",
              "1.4201823100142805",
              "0.8667759958343311",
              "-0.6078712095435561",
              "-0.9910091931426344",
              "0.14936076445058788",
              "0.774762915733822",
              "0.11840552807325544",
              "0.7139065765730388",
              "-0.5278541065635691",
              "1.1630621956828389",
              "-1.1695616072123478"
            ],
            [
              "-1.4054934345538879",
              "-0.28635137051792015",
              "-0.6639057394786629",
              "-1.0242134945948136",
              "2.0055660653495018",
              "-0.6025617283022342",
              "1.0778467249717183",
              "1.2899094815731864",
              "0.30168436569612034",
              "-0.45199353371912476",
              "1.838549773466739",
              "-0.7168619731089487",
              "0.9656113961410053",
              "-1.1281470622500676",
              "0.017554046152032043",
              "-0.6811372013154005",
              "1.3873797879673981",
              "1.2385572926644723",
              "-0.45961233394433165",
              "1.0021037248906435",
              "-1.9524871129785426",
              "-0.35753290225474466",
              "-1.1963399533663202",
              "1.158378297423857",
              "1.0940570331902446",
              "0.20176329334187315",
              "0.11277688670965524",
              "0.27085808820430834",
              "-1.4158467967549697",
              "-1.1356877880515857",
              "-1.6961245889579182",
              "-1.2059492758577592",
              "-0.5638294611123955",
              "0.7116609171152772",
              "0.015095947704610424",
              "-0.5954045677225519",
              "-0.3687201655759784",
              "0.288325527634961",
              "0.4207160211859984",
              "-0.5074518475305005",
              "-0.44355157442006465",
              "-0.5471913211092012",
              "-1.1386282105333523",
              "-0.5090475059162127",
              "-0.7222995111103794",
              "-0.3377241875663213",
              "0.09040923312469928",
              "-0.5444912026373547",
              "0.175795138633843",
              "1.4225389439803635",
              "-1.3075125641246421",
              "-0.1489923578790222",
              "-2.2658739086308675",
              "-0.03499118814492963",
              "-0.37212648630192824",
              "0.8209635464253271",
              "1.5608349332779659",
              "0.2771319856245551",
              "-0.7119842651389305",
              "-0.31418418178781593",
              "-1.0616222093253906",
              "-0.20437231339313477",
              "-0.7717743383344935",
              "-1.4914813898707413"
            ],
            [
              "0.6764750201387022",
              "-0.23452210063206103",
              "1.0433661608741005",
              "-0.24191882861368708",
              "-0.7237539063938723",
              "-0.7212905273288444",
              "0.6845304042013796",
              "-1.2829689301525287",
              "0.8578557283633339",
              "1.0789271169681767",
              "2.1188993766392183",
              "0.8023096876970142",
              "-0.729475599846876",
              "-0.2858965855862099",
              "1.950014702974217",
              "-0.47193318292448083",
              "0.7445478162437711",
              "0.6158901653113871",
              "0.33028158093761917",
              "-0.6801516082217596",
              "0.5566901657382646",
              "-0.602352996552411",
              "-0.10335691864665453",
              "-0.03761501721011484",
              "-0.1942884864877099",
              "-0.10746585202728642",
              "0.1721955088148448",
              "-0.7514845427169874",
              "0.7563583745048632",
              "1.301296715189184",
              "1.1821431885809082",
              "0.31965718381682784",
              "-0.45542249511988064",
              "-1.3152555894598326",
              "-1.580050295623849",
              "-0.8835602368241009",
              "0.02825306644913539",
              "1.6890127773376848",
              "0.03632245863472061",
              "-1.0346952537359222",
              "-1.8824444771654338",
              "-0.3219169995062092",
              "0.5906975956966853",
              "0.19589241751183994",
              "0.4882315853886663",
              "-0.07435257195652234",
              "1.5089714563328913",
              "0.28991030282880104",
              "0.39869969683506223",
              "0.9769093847719201",
              "-1.1319831624465886",
              "-0.18189342618829052",
              "0.1530703341604367",
              "1.8487383363596068",
              "-1.2206959306223704",
              "1.0151674696458448",
              "0.16580051945492613",
              "0.42063295323850625",
              "-0.9394423023297342",
              "-0.32993915723619516",
              "-0.3770333123442118",
              "-0.07631165734356937",
              "0.06374837870519467",
              "0.6057024176961692"
            ]
          ]
        },
        {
          "chains": [
            [
              "2.295254837443059",
              "-0.38434082799300384",
              "1.3380188860223399",
              "1.1305681864613533",
              "-1.029509482389991",
              "-1.2834286608371244",
              "1.549622307656171",
              "0.6954083018526456",
              "-0.6477656024089438"
            ],
            [
              "-1.1609485026408186",
              "0.1822195603951542",
              "0.5937485947589147",
              "-0.18664389248870084",
              "1.4353812290536316",
              "0.7799882072886186",
              "1.0047137140246374",
              "1.4260320107462672",
              "0.44419204780984956"
            ],
            [
              "3.5908151135693114",
              "0.8724892734218335",
              "2.729768283218978",
              "1.9467369776486372",
              "1.3425388971394332",
              "1.4737704301554517",
              "3.2907674147029837",
              "3.481868946732275",
              "2.149261798712171"
            ],
            [
              "4.185821145253066",
              "0.6276066134479086",
              "4.028359187938183",
              "3.1037999826404405",
              "2.4058472974328735",
              "3.2051934339236956",
              "3.374748308553393",
              "3.1645612084899586",
              "3.2276978239658503"
            ]
          ]
        },
        {
          "chains": [
            [
              "-1.0155758890311306",
              "-1.6444937821232521",
              "-0.6686776964439796",
              "-0.3522333577567336",
              "0.705526070895826",
              "0.6582932058565518",
              "0.554219911171745",
              "0.2601259957564528",
              "0.7746076759514393",
              "0.16678169444613733",
              "-2.2927993681651895",
              "0.14840243167884104",
              "1.0850256481480418",
              "-0.8816717869351125",
              "1.6670206817878892",
              "-0.07034280894778089",
              "-0.18743569784145642",
              "-0.1628492152162444",
              "-0.7874390309584367",
              "0.39432730513075853",
              "1.5428791327878537",
              "-2.03804775168818",
              "1.2349832674328143",
              "0.08174132637840881",
              "0.3609456591446101",
              "1.2429492751271258",
              "-0.9640072614370103",
              "-0.4906251317657375",
              "0.5674222306043202",
              "-1.4746041836345922",
              "1.2610947810688993",
              "-0.51967875559472"
            ],
            [
              "0.3313642154550447",
              "-0.9970511958395214",
              "0.10385534266300844",
              "-0.017128858838233896",
              "0.8973414023179176",
              "-0.06308971806179908",
              "0.5657341179739266",
              "2.3087010486671034",
              "1.6254774725319168",
              "1.4522810458379318",
              "-0.2299698814517317",
              "0.3411626525396816",
              "-1.1208195405563677",
              "1.4938090865948093",
              "-0.1325829443555575",
              "1.5051211954734658",
              "-0.3823346422136016",
              "-1.6604654046482636",
              "-0.4916854205524146",
              "-1.0634784523655911",
              "-0.6168637728633337",
              "0.8477341233760622",
              "1.4653367483333453",
              "-1.363292485986607",
              "0.8917400761488592",
              "-1.1968183256758689",
              "-1.213403494146224",
              "0.5137600178652377",
              "0.08029628856510129",
              "-0.23956934872052926",
              "-0.541794889962369",
              "-0.9576800062932831"
            ],
            [
              "-0.2669040465742558",
              "0.2858443169418061",
              "0.1315242235453038",
              "-1.4363351705033933",
              "0.4165835986548725",
              "1.2065863496336018",
              "0.26083693744039316",
              "-0.049234206180786444",
              "0.5539975388653158",
              "-0.9119556266008839",
              "1.7532685259002907",
              "-0.9223217319987844",
              "-0.31156397217954357",
              "0.5825387533884836",
              "1.8394677442518663",
              "1.2105509837068436",
              "0.010751951751053035",
              "-0.6378980577295872",
              "-0.6834808575753062",
              "-0.6679792552867623",
              "0.4112721651622042",
              "1.0978508938894818",
              "0.06627013229263845",
              "-1.9148060606220492",
              "0.9200088601865977",
              "-0.8165760526796344",
              "0.061832574684938635",
              "-0.023519997544629412",
              "-0.8897635172192278",
              "-0.3164300609239037",
              "0.9903563132709428",
              "-0.7599364643678861"
            ],
            [
              "0.5973402339840765",
              "-1.900049655710382",
              "0.6197532633022185",
              "-1.4913184886506867",
              "0.9795697035852777",
              "-0.2890891367646633",
              "-0.4060484488579199",
              "-1.9229354762374085",
              "0.7133572272730966",
              "-0.5059916384003778",
              "-1.2292901919331927",
              "0.22306177598871102",
              "0.43134439996856333",
              "-0.09073383778440736",
              "-1.368000802959517",
              "0.7565423629789967",
              "1.7525117841870053",
              "0.9326132825190765",
              "-2.155225635828843",
              "0.3953309278399395",
              "0.00035221166879750854",
              "-0.08412306572721562",
              "1.668299713553007",
              "0.9971847966166196",
              "-1.2030930138814986",
              "-0.03683965460937433",
              "0.8388114768331061",
              "0.8611270338626253",
              "0.41940344631645754",
              "0.1416524524701428",
              "0.028480010376301657",
              "-0.08598986629068683"
            ]
          ]
        },
        {
          "chains": [
            [
              "-0.05382625516492734",
              "0.920258041717311",
              "0.240720706212727",
              "-1.7668595398406879",
              "-0.05471378359879786",
              "0.046794157660595026",
              "-0.41690363608870307",
              "0.8042809570457177",
              "-0.9054905598851679",
              "-0.7857067417525219",
              "0.18276465192378932",
              "0.5805456089983885",
              "0.13951300573612713",
              "-0.03239296206265507",
              "-0.7922999906119044",
              "-0.24723745982820766",
              "1.28048482730712",
              "-0.59293151364919",
              "-0.4595163106240783",
              "-1.3860497891276005",
              "0.5375528291622338",
              "-0.9288692915279864",
              "-0.5323523276657385",
              "-0.9209400574351614",
              "-1.3317474296648273",
              "-0.5269155375717833",
              "1.080255832061809",
              "1.094723283915183",
              "-0.6534876489346795",
              "-0.7771326117713047",
              "1.190123010041205",
              "-1.586724706362971",
              "0.04761747839710573",
              "0.3264146401374841",
              "0.9968864158625896",
              "-0.9830500718953781",
              "1.2453608922636885",
              "-1.2648948307012775",
              "0.22769260986805406",
              "1.6397351160317895",
              "0.5457482991669078",
              "-2.196815859558212",
              "0.09790446644132444",
              "0.7756815854423458",
              "0.2649259695799282",
              "-0.039352961341708514",
              "1.50465204769585",
              "-0.47400742153954845",
              "0.9453485478060548",
              "1.521703343986796",
              "-0.882340971000307",
              "1.951595718716801",
              "0.8483559596280985",
              "1.7562149941029714",
              "1.0311393177802373",
              "-1.476184633251295",
              "0.4723280151259699",
              "-1.2711758403700184",
              "1.3353860751802733",
              "-0.5398956182866446",
              "0.2967488295795455",
              "-1.2461856096722075",
              "-0.3166216425967274",
              "-0.6474299056535422"
            ],
            [
              "0.9708730210849597",
              "3.6701149981322967",
              "2.5739914409021303",
              "1.185300430590285",
              "1.5151719938620465",
              "1.1850922967120212",
              "1.4429441774003546",
              "1.209541963689312",
              "1.5155869956896453",
              "0.9005361652980177",
              "0.21279698793862778",
              "3.825896362382135",
              "2.7281914646621592",
              "0.6154690808031562",
              "0.4142490976356097",
              "0.15307674097737323",
              "1.4614348578596337",
              "0.37946843440269973",
              "0.5463335910981524",
              "0.5456789608584591",
              "-0.3919947808956472",
              "2.0539063404646694",
              "1.6546346380160761",
              "0.1260325096880539",
              "1.355729241281229",
              "-0.8003836022149402",
              "1.390151337396981",
              "2.2600395941572806",
              "1.3518488732842773",
              "0.8710607724427177",
              "3.3200600382846304",
              "1.4064471346194063",
              "-0.7240666353204182",
              "-0.4497983864943187",
              "1.0026318451953644",
              "-1.637153846946513",
              "0.7913024005066163",
              "1.6456917411480845",
              "-0.6523527053336311",
              "2.39404177979819",
              "1.203302608049798",
              "1.5696069152170402",
              "1.2717296479563318",
              "1.5643270934893847",
              "0.09028718190420104",
              "1.3832415609757165",
              "-0.33288605695784224",
              "0.08032881760935151",
              "1.8172990087163372",
              "1.4121289931694703",
              "1.6426775414490447",
              "1.7071919108205167",
              "-0.40887747891993964",
              "0.4243199789873451",
              "2.2913128592552576",
              "0.6494411958723925",
              "-0.09803218543575554",
              "0.7745092954808195",
              "-0.27831935120878626",
              "1.8430290963490048",
              "0.4907616175942131",
              "-0.34404030937036545",
              "1.8057884983229116",
              "0.8675353370967773"
            ],
            [
              "0.6815495909080944",
              "1.5278610767942862",
              "3.7743177548769182",
              "2.1843087998090587",
              "0.8246457542132859",
              "2.7053907797215633",
              "2.9691244784480695",
              "3.5638938668210187",
              "2.6280335943167845",
              "2.5104883134043456",
              "3.084244497555426",
              "2.834214889094313",
              "0.9966663797702111",
              "1.6633799942193237",
              "1.1336945994026557",
              "1.2975148056313275",
              "3.5173849662200043",
              "1.9200003234165672",
              "1.016351926495564",
              "1.4297323814119887",
              "1.7580152723446245",
              "1.7039872536691494",
              "0.618534596769063",
              "3.148085415663262",
              "3.2312962420665423",
              "1.7314108859381339",
              "3.5308418000821256",
              "2.1752662575710744",
              "1.2319576353145223",
              "2.250665456515896",
              "2.6759148541556383",
              "2.206595343642845",
              "4.936414979115909",
              "1.5233283149116525",
              "0.7540732745574923",
              "3.4001563235699894",
              "1.0109891330666585",
              "0.7568257144663981",
              "1.7373089697342268",
              "2.8156899486575417",
              "2.4943880869028625",
              "1.5883316438159314",
              "2.9964294367851148",
              "1.5413960101654673",
              "1.2863664046625942",
              "1.2747329897812572",
              "2.6422276165264664",
              "3.0862058685676264",
              "0.12309394986339228",
              "4.137231366856186",
              "2.552448128475847",
              "0.8470273731938329",
              "2.055857329388056",
              "3.076826750401902",
              "1.8728358721597829",
              "2.149906257928838",
              "2.284954288281483",
              "2.57869845209403",
              "2.9713214063867674",
              "0.6652803186650988",
              "2.351411321947853",
              "1.6481922417118025",
              "2.2270261020532924",
              "2.424930495895568"
            ],
            [
              "4.00470280276082",
              "4.275019358945756",
              "2.8302405536644324",
              "4.271288020344755",
              "3.66196324233241",
              "2.6483727642423567",
              "3.090384634980902",
              "3.772488730457561",
              "2.99850606679096",
              "2.87457358708515",
              "2.067689725712377",
              "1.369174717377784",
              "3.3695362082727653",
              "3.6930081866130173",
              "3.397445846263678",
              "2.3612137960085953",
              "3.2452736569482816",
              "2.574725472224225",
              "2.4278470327199297",
              "3.3942828845108046",
              "3.7554302015389265",
              "4.001772884110689",
              "-0.30502372357921015",
              "2.5258580762812493",
              "3.2624986272719925",
              "4.023275879351365",
              "1.3066656663665812",
              "2.86965810655264",
              "4.805611077732723",
              "2.3778944396471715",
              "4.498956736249653",
              "2.48864858871739",
              "3.0322557595143795",
              "3.8772115302100216",
              "5.4896726859540355",
              "3.158418691229861",
              "5.012332073609041",
              "4.238068630959743",
              "3.3365968684286242",
              "3.468365544330892",
              "3.438585586805468",
              "2.5028204130980694",
              "1.9826119632886696",
              "3.691619444168145",
              "3.2896514616488055",
              "4.126056045668255",
              "1.9612957609717396",
              "3.5600583756717246",
              "2.321182753153904",
              "4.5088689958436765",
              "2.2752249811461507",
              "3.0912953394145273",
              "2.596012051921562",
              "4.259022214572343",
              "1.9836191192632162",
              "2.211168789261097",
              "4.063845456447671",
              "3.3278330698679186",
              "3.493318766352698",
              "1.557408137264452",
              "1.8656215006564292",
              "1.1802043565350164",
              "3.10034258287697",
              "1.0490693268439726"
            ]
          ]
        },
        {
          "chains": [
            [
              "-0.2594583998067437",
              "1.7012534861089863",
              "0.736460546247522",
              "-2.2073712660194804",
              "0.787752544892995",
              "-0.829138190233313",
              "-0.4669683420340558",
              "0.44804141765626504",
              "0.312068161752979"
            ],
            [
              "0.5309909415427629",
              "0.33542490997111774",
              "-1.1038978597473639",
              "0.6458544496821021",
              "-0.133521308956829",
              "-0.13389701315401314",
              "2.541552046403325",
              "0.30525915841102425",
              "-1.8047765517511172"
            ],
            [
              "-1.0929220709439873",
              "1.5885029040310812",
              "-0.2696475725767975",
              "1.6853060080862585",
              "0.026429931860841194",
              "0.9893468462395338",
              "-0.4148358840538471",
              "0.5965914446104481",
              "-0.2701566574602765"
            ],
            [
              "1.089205952611108",
              "-1.580414963308037",
              "-1.4271092377324281",
              "-0.5833301299844109",
              "0.023759455841629418",
              "0.7215744452222079",
              "-0.006231005074674556",
              "1.1570320408513135",
              "0.7395813325376208"
            ]
          ]
        },
        {
          "chains": [
            [
              "-0.3803340302723095",
              "-0.35269371013145",
              "-1.6441573440759294",
              "0.44129761303875004",
              "-0.6189226723737047",
              "-0.16782612244620232",
              "-1.3154568022202433",
              "0.06116120495219235",
              "-0.19276383528193541"
            ],
            [
              "0.3232318604230171",
              "0.4232991494849614",
              "1.712582490632232",
              "1.1032293932531019",
              "1.2066762088944962",
              "1.5269870124993679",
              "2.1387167785632837",
              "0.21766017537308535",
              "1.5005416276488939"
            ],
            [
              "2.5795306048939146",
              "1.0947625422665626",
              "1.8048689704149519",
              "2.0507460847102426",
              "2.7135008170114006",
              "1.9159070531866194",
              "0.8310701134191794",
              "0.4480057734104861",
              "1.3811196022693384"
            ],
            [
              "1.33967616653797",
              "1.7243764570429088",
              "3.2718666817852675",
              "2.5257456785997485",
              "4.900617210744041",
              "3.400400869847579",
              "2.6373517403183655",
              "3.294730845409056",
              "1.8785902760381488"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.4793042261292122",
              "-0.47600176088556534",
              "0.4838204118009104",
              "0.2636157619744255",
              "-0.009791202335164506",
              "-1.8816471183229808",
              "0.7977335461416342",
              "-0.3648451972348168",
              "1.822599693555257",
              "0.04043965483945833",
              "-1.4823147263557699",
              "-1.1665835667064517",
              "1.9397405950422444",
              "-0.36100039604454537",
              "-0.15798152255625642",
              "-0.16765051330080816",
              "1.4153457210348162",
              "0.8746842829561361",
              "1.2114148156745896",
              "-0.37726944470029977",
              "-1.166110268565209",
              "-1.604869513863311",
              "0.9642169700493257",
              "-1.9350120033827114",
              "0.23318867226836737",
              "0.2550727217170774",
              "1.048428936788886",
              "0.36650910886105414",
              "-1.1657381039362242",
              "-0.15907644907288176",
              "1.1327455325488645",
              "-0.08585072197383603"
            ],
            [
              "1.8705498698072338",
              "-2.281139333038718",
              "-2.04057212655501",
              "0.959900612955769",
              "-0.36145012251559194",
              "-0.8360638745114581",
              "-0.04676913772337077",
              "-0.4789171298934187",
              "0.12119474727412438",
              "0.05791203997517602",
              "1.1958956900465",
              "1.17744160189328",
              "-1.467789357202312",
              "2.163309151987093",
              "-0.7618708503262237",
              "-0.5893127123727497",
              "1.394885226856661",
              "0.9363277125245366",
              "1.2228243113521557",
              "-1.659630517842448",
              "1.8719299644605627",
              "0.4262648160208373",
              "-1.5332251445905856",
              "0.8080131867929419",
              "1.3699063754217526",
              "0.3503490418270001",
              "1.4034331780945557",
              "0.778728574891761",
              "0.5220056819160357",
              "1.1873048247411866",
              "1.1044976337264263",
              "0.2408355662193502"
            ],
            [
              "1.4225924837647757",
              "-0.8149109590571335",
              "-0.5108152871877758",
              "0.0005489586944751323",
              "0.8704735336884832",
              "1.55285714261196",
              "-1.1682469219033926",
              "-0.8908605103863128",
              "0.04458628900334638",
              "-0.0521570838516201",
              "2.0478123518419817",
              "0.0047932899759084435",
              "0.14419836849643808",
              "1.4783874075073626",
              "1.18078305240783",
              "2.029293548731136",
              "-0.4003986857022479",
              "-0.250070683823556",
              "2.0586115078645584",
              "0.36323782044491804",
              "0.9017736685666247",
              "-0.8365737001212201",
              "1.257163802874362",
              "-0.1627204814879395",
              "-0.38976911419149296",
              "0.6696347898196144",
              "0.06094153645040201",
              "0.9167843541889997",
              "-0.5264373330719554",
              "0.513740154796773",
              "0.0903045329372576",
              "0.08635106069530707"
            ],
            [
              "0.15533749295789878",
              "1.225520348463382",
              "-0.47000417514808035",
              "0.4287752152850306",
              "-1.1191823684179756",
              "-0.6643437675225208",
              "-0.3133379434543295",
              "-0.814324821304389",
              "-1.1132952464632009",
              "-1.0123519300665187",
              "-0.35724716052880723",
              "0.15442341872119325",
              "0.05305423405302534",
              "-1.459570385567691",
              "-2.1549039507394023",
              "-0.3118087052562615",
              "-0.8682915847211019",
              "-0.11569983203072809",
              "1.4634684547760397",
              "-0.9714350239559142",
              "-0.65277355358843",
              "0.30899483992715115",
              "-1.211095165994851",
              "-1.6317477710351955",
              "-0.9431811437413957",
              "0.36556523440315924",
              "1.451834352145979",
              "-0.7517823832540644",
              "-0.5001764327932658",
              "-1.031723501504242",
              "-0.2380688616493538",
              "2.0890109364899363"
            ]
          ]
        },
        {
          "chains": [
            [
              "0.9515594271068748",
              "-1.8286507594088022",
              "-0.8890469470284206",
              "-0.5081631822888051",
              "-1.4596555692075066",
              "-0.8950052556023831",
              "0.48022941383970696",
              "0.20426508708474422",
              "0.3359692315322853",
              "0.7369289320462631",
              "0.12350070758528364",
              "0.10644884200901483",
              "-0.5096476116179058",
              "0.38494838577399815",
              "-0.48354310159241365",
              "-0.27724630738434186",
              "0.4656578594712437",
              "-0.4803141805705913",
              "0.8784738746970957",
              "-0.10045910065118946",
              "-1.2472971639541264",
              "0.15729648333644164",
              "-2.3815805436092727",
              "-0.19651360160655607",
              "1.3989514027518402",
              "0.5322442003568977",
              "-0.4138615171855191",
              "0.6085823597629805",
              "0.4145943850997922",
              "-1.7002444774046168",
              "0.6663026301593682",
              "0.19784132970705226"
            ],
            [
              "3.142899434896151",
              "-1.4621172882886615",
              "1.297643408957076",
              "1.455221320710118",
              "2.8112676088089597",
              "2.064673775357763",
              "2.1882231955023856",
              "0.8921228214534649",
              "-0.10124795921945129",
              "1.2697119912709418",
              "1.4219277985028276",
              "0.1258098317303924",
              "2.2742440637286494",
              "-0.21055072779374928",
              "0.3349725637082548",
              "1.1300011115282729",
              "-0.5220886325620784",
              "-1.03321843680473",
              "0.47071835927652916",
              "0.9128340222165994",
              "0.7854346122066875",
              "0.6032899083026715",
              "2.513079768557522",
              "0.7817546470979675",
              "0.21583821111846646",
              "1.24344367759321",
              "1.8327169816650652",
              "0.5044840341506482",
              "0.19877451761868326",
              "2.3311147012715283",
              "2.3778472129900834",
              "0.47690211258348114"
            ],
            [
              "2.0552326397318863",
              "2.8794180786473618",
              "2.4104217373172654",
              "2.355625519615846",
              "2.947325710813681",
              "3.616653774338407",
              "0.43059281738750066",
              "1.9775810270643888",
              "2.449271385452711",
              "3.0553759339461903",
              "2.8170457207026205",
              "1.9660345020627181",
              "1.0449460900444247",
              "3.8081249141604676",
              "1.7139791577094714",
              "1.2912797539395546",
              "3.2381795649914267",
              "1.9094979514463652",
              "2.4861714102616608",
              "1.9547724192275293",
              "1.6662165710523906",
              "3.0517743487532014",
              "2.404315674168876",
              "2.706891943677327",
              "4.264075452812145",
              "2.6914070385200857",
              "2.1298934449044484",
              "1.3658032526303927",
              "3.1779136023684567",
              "0.215862962958699",
              "2.427668511216053",
              "1.8754012164679859"
            ],
            [
              "5.0026944011534145",
              "2.4138680751212007",
              "1.4913077348323087",
              "3.176290151644203",
              "1.7856381691396326",
              "3.220686145818818",
              "2.769148073110279",
              "3.569303497019874",
              "3.2553277388630635",
              "3.0086033850396765",
              "1.2108101611410644",
              "3.8956207958976563",
              "2.256760869032224",
              "3.200203064178422",
              "4.980877290012673",
              "4.286875531991949",
              "2.968932545180097",
              "2.5988569046044567",
              "2.8964947677081163",
              "2.7090005486210886",
              "2.058428674372194",
              "4.194005941763075",
              "3.528868371397528",
              "2.587121753669413",
              "4.4206095221204045",
              "1.9272880187734653",
              "2.61492937405544",
              "2.034815503924312",
              "2.5941293668180005",
              "3.3077761526903506",
              "3.075947988112145",
              "2.6880771469872062"
            ]
          ]
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "credible_interval": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "-131427",
              "variance": "1"
            }
          },
          "q": "0.975"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "221.3608561458417",
              "beta": "1.5"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "8",
              "shape": "182.2822394467012"
            }
          },
          "q": "0.975"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "774878",
              "variance": "10000"
            }
          },
          "q": "0.93629"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "1.5",
              "beta": "2"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "8",
              "shape": "0.5"
            }
          },
          "q": "0.411481"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "258171",
              "variance": "0.01"
            }
          },
          "q": "0.678959"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "929327",
              "variance": "1"
            }
          },
          "q": "0.975"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "-891643",
              "variance": "10000"
            }
          },
          "q": "0.357549"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "1000",
              "shape": "0.5"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "30.8",
              "beta": "1.5"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "266462",
              "variance": "10000"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "500",
              "beta": "1.5"
            }
          },
          "q": "0.025"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "-513876",
              "variance": "10000"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "-930552",
              "variance": "10000"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "535899",
              "variance": "1"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "-804732",
              "variance": "0.01"
            }
          },
          "q": "0.029959"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "1000",
              "shape": "27"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "500",
              "beta": "68.8212632651029"
            }
          },
          "q": "0.025"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "2",
              "beta": "500"
            }
          },
          "q": "0.039762"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "696331",
              "variance": "0.01"
            }
          },
          "q": "0.213586"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "-229356",
              "variance": "0.01"
            }
          },
          "q": "0.5"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "8",
              "shape": "27"
            }
          },
          "q": "0.337656"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "1",
              "shape": "27"
            }
          },
          "q": "0.025"
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "evidence": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "model": {
            "alpha": "10000",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            4,
            2,
            8,
            10,
            4,
            1
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            4,
            8,
            5,
            10,
            10,
            6,
            2
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            0,
            1,
            0
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1,
            0,
            1,
            0,
            1
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1,
            0,
            1,
            0,
            1,
            1,
            0
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            0,
            1,
            0,
            1,
            0,
            1,
            0,
            0
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            5,
            2,
            5,
            1,
            9,
            9
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            7762,
            884,
            3248,
            5075,
            4228
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            338,
            9243,
            8605,
            2267,
            6602,
            7944,
            9668,
            6415
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            10,
            1,
            3
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            5,
            0,
            2,
            6,
            1,
            4
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            2237
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            8619,
            6759,
            3357,
            9717,
            1525,
            1935,
            333,
            6601
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "0.01",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1,
            1,
            0,
            0,
            0,
            1
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            844
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            1,
            0,
            0
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            3,
            3,
            6,
            5,
            3,
            5,
            10,
            3,
            7,
            0,
            4
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "1",
            "kind": "beta_binomial",
            "trials": 10
          },
          "y": [
            6,
            7,
            10,
            10,
            5,
            3,
            1,
            4,
            2,
            8
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 10000
          },
          "y": [
            1532,
            2843,
            3158,
            471,
            9853
          ]
        },
        {
          "model": {
            "alpha": "1",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            1,
            1,
            1,
            0,
            0,
            1,
            0,
            1,
            1,
            1,
            0
          ]
        },
        {
          "model": {
            "alpha": "10000",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            0,
            0,
            0,
            1
          ]
        },
        {
          "model": {
            "alpha": "0.01",
            "beta": "10000",
            "kind": "beta_binomial",
            "trials": 1
          },
          "y": [
            0,
            1,
            1,
            1,
            1,
            0,
            0,
            1
          ]
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "gamma": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "1",
            "shape": "10000"
          },
          "y": [
            46,
            37,
            22,
            98,
            90
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "10000"
          },
          "y": [
            35,
            14,
            3,
            31,
            49,
            95,
            53,
            32,
            64,
            40,
            81
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "10000"
          },
          "y": [
            17,
            70,
            7,
            17,
            25,
            19,
            90
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "10000"
          },
          "y": [
            26,
            42,
            69,
            15,
            91,
            81,
            8,
            39,
            52,
            10,
            64
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "1"
          },
          "y": [
            18,
            87,
            52,
            64,
            43,
            2,
            55,
            47,
            73,
            6
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "1",
            "shape": "10000"
          },
          "y": [
            61
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "1"
          },
          "y": [
            51
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "0.01",
            "shape": "0.01"
          },
          "y": [
            27,
            31,
            67,
            46,
            7,
            34,
            8,
            35,
            24
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "10000"
          },
          "y": [
            68,
            70,
            16,
            32,
            84,
            39,
            44,
            40,
            21
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "0.01",
            "shape": "1"
          },
          "y": [
            74,
            34,
            42,
            1,
            6,
            96,
            44,
            2,
            59,
            95
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "1",
            "shape": "1"
          },
          "y": [
            6,
            93,
            25,
            39,
            33,
            9,
            95,
            91,
            62,
            2,
            79
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "10000"
          },
          "y": [
            17,
            51,
            62,
            93,
            75,
            50,
            23,
            25,
            32,
            19,
            86
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "1",
            "shape": "0.01"
          },
          "y": [
            97,
            50
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "0.01"
          },
          "y": [
            17
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "0.01"
          },
          "y": [
            91,
            96,
            17,
            18
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "0.01",
            "shape": "10000"
          },
          "y": [
            7,
            17,
            29,
            68,
            93,
            57,
            67,
            52,
            26,
            75,
            11
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "0.01",
            "shape": "0.01"
          },
          "y": [
            43,
            25,
            26,
            42,
            50,
            46,
            76
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "0.01",
            "shape": "0.01"
          },
          "y": [
            53,
            74,
            84,
            70
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "0.01",
            "shape": "0.01"
          },
          "y": [
            45,
            17,
            26
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "1",
            "shape": "0.01"
          },
          "y": [
            11
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "10000"
          },
          "y": [
            83,
            27,
            26,
            55,
            93,
            47,
            24,
            42
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "0.01",
            "shape": "10000"
          },
          "y": [
            5,
            33,
            43,
            37,
            42,
            73,
            50,
            61
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "10000"
          },
          "y": [
            27,
            95,
            12,
            98,
            39,
            22
          ]
        },
        {
          "model": {
            "kind": "gamma_poisson",
            "rate": "10000",
            "shape": "10000"
          },
          "y": [
            86,
            37,
            11,
            22,
            24,
            3,
            76,
            47,
            89
          ]
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "gamma_cdf": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 26,
      "inputs": [
        {
          "a": 6,
          "x": 7
        },
        {
          "a": 10000,
          "x": 10001
        },
        {
          "a": "10000",
          "x": "10001"
        },
        {
          "a": "10000",
          "x": "0"
        },
        {
          "a": "0.3114717308212884",
          "x": "0.31444163559416366"
        },
        {
          "a": "651.9942683330537",
          "x": "358.7048525086855"
        },
        {
          "a": "1",
          "x": "0.6036619211079204"
        },
        {
          "a": "1",
          "x": "0"
        },
        {
          "a": "0.01",
          "x": "0"
        },
        {
          "a": "11.05939586415941",
          "x": "28.31981179013891"
        },
        {
          "a": "0.07073638213322793",
          "x": "1.0707363821332279"
        },
        {
          "a": "10000",
          "x": "22868.11532129913"
        },
        {
          "a": "1.3423025510637834",
          "x": "0"
        },
        {
          "a": "1",
          "x": "0"
        },
        {
          "a": "0.01",
          "x": "0"
        },
        {
          "a": "1",
          "x": "3.8010699484480486"
        },
        {
          "a": "1",
          "x": "0.5896048838411136"
        },
        {
          "a": "0.01",
          "x": "0.005463140973797205"
        },
        {
          "a": "247.88067170453337",
          "x": "203.1917468880629"
        },
        {
          "a": "0.01",
          "x": "1.01"
        },
        {
          "a": "1",
          "x": "2"
        },
        {
          "a": "1",
          "x": "0"
        },
        {
          "a": "0.01",
          "x": "0"
        },
        {
          "a": "1",
          "x": "2"
        },
        {
          "a": "0.015213119870376697",
          "x": "0"
        },
        {
          "a": "0.17637771403591124",
          "x": "0"
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "mh": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 1,
              "variance": 7
            }
          },
          "scale": "0.5",
          "seed": 1570340887,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 3,
              "variance": 6
            }
          },
          "scale": "1e-12",
          "seed": 1195188523,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 4,
              "beta": 7
            }
          },
          "scale": "2.4",
          "seed": 3205742961,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 0,
              "variance": 6
            }
          },
          "scale": "1e-12",
          "seed": 1724819962,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 7,
              "beta": 7
            }
          },
          "scale": "0.5",
          "seed": 3759455744,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 3,
              "variance": 5
            }
          },
          "scale": "2.4",
          "seed": 2945620625,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -4,
              "variance": 6
            }
          },
          "scale": "2.4",
          "seed": 2743509920,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": 5,
              "shape": 1
            }
          },
          "scale": "2.4",
          "seed": 3488390700,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 4,
              "beta": 3
            }
          },
          "scale": "2.4",
          "seed": 2455445193,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 4,
              "beta": 3
            }
          },
          "scale": "1e-12",
          "seed": 1741428562,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -2,
              "variance": 2
            }
          },
          "scale": "2.4",
          "seed": 1544933329,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 7,
              "beta": 3
            }
          },
          "scale": "2.4",
          "seed": 556137866,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 4,
              "beta": 1
            }
          },
          "scale": "0.5",
          "seed": 3281255694,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -5,
              "variance": 2
            }
          },
          "scale": "0.5",
          "seed": 4081367803,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -3,
              "variance": 2
            }
          },
          "scale": "0.5",
          "seed": 260349335,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 2,
              "variance": 5
            }
          },
          "scale": "1e-12",
          "seed": 1771975039,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 1,
              "beta": 7
            }
          },
          "scale": "0.5",
          "seed": 1730639091,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 3,
              "beta": 4
            }
          },
          "scale": "0.5",
          "seed": 4102178440,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -2,
              "variance": 4
            }
          },
          "scale": "1e-12",
          "seed": 2350985494,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 3,
              "beta": 2
            }
          },
          "scale": "100",
          "seed": 875562629,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": 1,
              "beta": 6
            }
          },
          "scale": "0.5",
          "seed": 3474087401,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": 3,
              "shape": 6
            }
          },
          "scale": "0.5",
          "seed": 832415691,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": 3,
              "shape": 1
            }
          },
          "scale": "2.4",
          "seed": 1443152156,
          "warmup": 4
        },
        {
          "chains": 2,
          "draws": 8,
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 1,
              "variance": 4
            }
          },
          "scale": "0.5",
          "seed": 3591336627,
          "warmup": 4
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "moments": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "-131427",
              "variance": "1"
            }
          },
          "view": "sd"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "0.1",
              "shape": "27"
            }
          },
          "view": "mean"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "500",
              "beta": "8.0663033224593"
            }
          },
          "view": "sd"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "774878",
              "variance": "10000"
            }
          },
          "view": "mode"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "1.5",
              "beta": "2"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "117482",
              "variance": "10000"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "8",
              "shape": "0.5"
            }
          },
          "view": "mode"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "500",
              "beta": "98.28586482300953"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "703315",
              "variance": "1"
            }
          },
          "view": "sd"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "25.81010549600338",
              "beta": "93.2"
            }
          },
          "view": "mean"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "1000",
              "shape": "0.5"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "2",
              "beta": "93.2"
            }
          },
          "view": "mean"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "500",
              "beta": "1.5"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "2",
              "beta": "1.5"
            }
          },
          "view": "mean"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "500",
              "beta": "2"
            }
          },
          "view": "mean"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "500",
              "beta": "2"
            }
          },
          "view": "sd"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "1",
              "shape": "1"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "0.1",
              "shape": "0.5"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "1000",
              "shape": "1"
            }
          },
          "view": "mean"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "500",
              "beta": "2"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "8",
              "shape": "1"
            }
          },
          "view": "variance"
        },
        {
          "posterior": {
            "distribution": "gamma",
            "parameters": {
              "rate": "8",
              "shape": "27"
            }
          },
          "view": "sd"
        },
        {
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": "-169180",
              "variance": "1"
            }
          },
          "view": "sd"
        },
        {
          "posterior": {
            "distribution": "beta",
            "parameters": {
              "alpha": "1.5",
              "beta": "93.2"
            }
          },
          "view": "variance"
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "normal": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "model": {
            "kind": "normal_known",
            "mean": 94679,
            "sigma": "1",
            "variance": "1"
          },
          "y": [
            -392612,
            -633653,
            606643,
            478791,
            476856,
            132850
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 387020,
            "sigma": "0.01",
            "variance": "1"
          },
          "y": [
            -478013
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -194335,
            "sigma": "1",
            "variance": "10000"
          },
          "y": [
            802931,
            51937,
            682700,
            -334291,
            343277
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 774878,
            "sigma": "10000",
            "variance": "10000"
          },
          "y": [
            -711555,
            155917,
            -869573,
            -706647,
            704164,
            660157,
            835671
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -587774,
            "sigma": "10000",
            "variance": "0.01"
          },
          "y": [
            172081,
            681483,
            438291,
            -559578,
            -305768,
            132385,
            -741001,
            850644,
            500699
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 339604,
            "sigma": "1",
            "variance": "0.01"
          },
          "y": [
            -828320,
            63861,
            970853,
            800894,
            -5744,
            342545,
            258171
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -703029,
            "sigma": "1",
            "variance": "10000"
          },
          "y": [
            929327,
            -294556,
            -962599,
            -92391,
            -219456,
            198947,
            -891643,
            880892,
            577131
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 549558,
            "sigma": "0.01",
            "variance": "1"
          },
          "y": [
            -213927,
            216509,
            623981,
            -989184,
            819884,
            -149694,
            -498893,
            -754446
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 167729,
            "sigma": "0.01",
            "variance": "0.01"
          },
          "y": [
            -245639,
            -878131,
            -439641,
            -865284,
            649346,
            -422267,
            -595780,
            567668,
            266462
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 737792,
            "sigma": "10000",
            "variance": "10000"
          },
          "y": [
            891048,
            -728449,
            -475351,
            381111,
            -354899,
            922101,
            -270566,
            -331263,
            -641959
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -303593,
            "sigma": "10000",
            "variance": "0.01"
          },
          "y": [
            640814,
            -428364,
            -297221,
            -979525,
            -893831,
            579720,
            -270183,
            -959703,
            -20297,
            561637
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -428520,
            "sigma": "10000",
            "variance": "1"
          },
          "y": [
            528791
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -974251,
            "sigma": "0.01",
            "variance": "1"
          },
          "y": [
            -704606,
            434167,
            -909260,
            -709145,
            992855,
            -764189,
            122421
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -513876,
            "sigma": "0.01",
            "variance": "10000"
          },
          "y": [
            553266,
            -930552,
            388664
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -872877,
            "sigma": "0.01",
            "variance": "0.01"
          },
          "y": [
            535899,
            -60999,
            103247,
            -134778,
            -570233,
            243781,
            -804732,
            -752226,
            -957289
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 615326,
            "sigma": "1",
            "variance": "1"
          },
          "y": [
            -568139,
            -307291,
            -178043,
            -234761
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 251699,
            "sigma": "0.01",
            "variance": "0.01"
          },
          "y": [
            -126877,
            226626,
            389832,
            147942
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -874060,
            "sigma": "0.01",
            "variance": "0.01"
          },
          "y": [
            -717429,
            -572480,
            -690408,
            754086,
            669462,
            -210607
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -936311,
            "sigma": "10000",
            "variance": "0.01"
          },
          "y": [
            821073,
            -80021,
            365561,
            696331,
            -542068,
            -564337,
            670579,
            -93212,
            530539
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -229356,
            "sigma": "1",
            "variance": "0.01"
          },
          "y": [
            717194,
            -540340,
            11024,
            -913150,
            -447618,
            -295336,
            -384752,
            -298833,
            199357,
            -169180,
            10458
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 356361,
            "sigma": "1",
            "variance": "10000"
          },
          "y": [
            571318,
            -800128,
            656430,
            620010
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -357615,
            "sigma": "10000",
            "variance": "0.01"
          },
          "y": [
            962855,
            144664,
            758055,
            414560,
            -381172,
            -803867,
            -635979,
            -595688,
            -939691,
            931512
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 664909,
            "sigma": "1",
            "variance": "10000"
          },
          "y": [
            404197,
            -162876
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": -402700,
            "sigma": "10000",
            "variance": "1"
          },
          "y": [
            -760936,
            -46216,
            -575115,
            678864
          ]
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
      "seeds": [
        17,
        31
      ]
    },
    "prediction": {
      "bounds": "Conjugate parameters .01..10000; normal means and observations +/-1e6; binomial trials 1..10000 and total <=1e6. CDF support endpoints and algorithm switch; short tied, constant and shifted chains. MH scales 1e-12..100. Predictive route covers the normal likelihood only.",
      "count": 24,
      "inputs": [
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 3,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 1069030695,
          "y": [
            -1,
            1,
            -1,
            -5,
            7,
            -2,
            -7,
            -10
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 3,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 844240211,
          "y": [
            -2,
            6,
            0,
            10,
            2,
            -6,
            7,
            -9
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 7,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 1759537932,
          "y": [
            7,
            -4,
            0,
            7,
            -7,
            10,
            -8,
            -1
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 5,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 1523174670,
          "y": [
            10,
            9,
            -6,
            3,
            6,
            0,
            -10,
            3
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "1",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 1,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 1544933329,
          "y": [
            8,
            -10,
            2,
            -3,
            -7,
            7,
            -4,
            -3
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "1",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -8,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 2828515727,
          "y": [
            -2,
            -4,
            9,
            7,
            7,
            7,
            -6,
            -2
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "1",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 0,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 4254308800,
          "y": [
            -5,
            0,
            -7,
            8,
            8,
            -2,
            0,
            -10
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 4,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 2082654792,
          "y": [
            -2,
            5,
            10,
            -9,
            -4,
            -1,
            -2,
            -8
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 8,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 4275198403,
          "y": [
            6,
            -6,
            2,
            5,
            8,
            2,
            -5,
            -4
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -7,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 3976963925,
          "y": [
            -4,
            -9,
            7,
            -1,
            0,
            0,
            -9,
            -5
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -1,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 4206055951,
          "y": [
            -2,
            2,
            5,
            -8,
            7,
            -8,
            7,
            10
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 7,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 3540976272,
          "y": [
            -2,
            8,
            -5,
            -1,
            -9,
            5,
            8,
            2
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 5,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 599541520,
          "y": [
            -7,
            2,
            -6,
            -9,
            -6,
            -7,
            7,
            -3
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -9,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 399910392,
          "y": [
            -9,
            -6,
            -3,
            7,
            4,
            6,
            3,
            -4
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 2,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 931690214,
          "y": [
            0,
            -4,
            -4,
            0,
            2,
            1,
            9,
            -3
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 7,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 130436956,
          "y": [
            -9,
            -9,
            -5,
            1,
            -6,
            -4,
            -6,
            2
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 6,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 941384807,
          "y": [
            4,
            10,
            -4,
            -4,
            3,
            1,
            -4,
            0
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -2,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 3591336627,
          "y": [
            0,
            -1,
            0,
            8,
            2,
            5,
            10,
            10
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -7,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 828031239,
          "y": [
            -1,
            -5,
            7,
            9,
            7,
            -1,
            -8,
            -5
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 1,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 1434225705,
          "y": [
            -7,
            2,
            -1,
            -1,
            10,
            -4,
            -7,
            4
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "1",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -9,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 1439729887,
          "y": [
            7,
            -7,
            -2,
            -7,
            10,
            -7,
            -4,
            -4
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "10",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": -6,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 2536972737,
          "y": [
            5,
            -9,
            5,
            9,
            6,
            -2,
            1,
            9
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 5,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 1019794897,
          "y": [
            -6,
            9,
            5,
            -10,
            -2,
            5,
            5,
            1
          ]
        },
        {
          "model": {
            "kind": "normal_known",
            "mean": 0,
            "sigma": "0.01",
            "variance": 1
          },
          "posterior": {
            "distribution": "normal",
            "parameters": {
              "mean": 2,
              "variance": 1
            }
          },
          "replicates": 50,
          "seed": 1723994298,
          "y": [
            8,
            -1,
            4,
            -5,
            -9,
            -6,
            -7,
            8
          ]
        }
      ],
      "precision": 7,
      "requested_per_seed": 12,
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
    "g6/action_gating/__init__.py",
    "g6/action_gating/action_gating_block.py",
    "g6/action_gating/audit.py",
    "g6/action_gating/audit_store.py",
    "g6/action_gating/capabilities.py",
    "g6/action_gating/classifiers.py",
    "g6/action_gating/decision_engine.py",
    "g6/action_gating/explain.py",
    "g6/action_gating/mitigation.py",
    "g6/action_gating/normalizer.py",
    "g6/action_gating/operation_budget.py",
    "g6/action_gating/provenance.py",
    "g6/action_gating/qa.py",
    "g6/action_gating/safeguards.py",
    "g6/action_gating/scenario_modeler.py",
    "g6/action_gating/schema.py",
    "g6/action_gating/scope.py",
    "g6/action_gating/uncertainty.py",
    "g6/action_gating/user_model.py",
    "g6/action_logic/__init__.py",
    "g6/action_logic/block.py",
    "g6/action_logic/controls.py",
    "g6/action_logic/hypotheses.py",
    "g6/action_logic/schema.py",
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
    "g6/core/binomial.py",
    "g6/core/block_contract.py",
    "g6/core/choices.py",
    "g6/core/cloud_consent.py",
    "g6/core/component_process.py",
    "g6/core/confine.py",
    "g6/core/consent_callers.py",
    "g6/core/consent_declarations.py",
    "g6/core/consent_registry.py",
    "g6/core/contract_decorator.py",
    "g6/core/decision_record.py",
    "g6/core/decoder_limits.py",
    "g6/core/door.py",
    "g6/core/env.py",
    "g6/core/errors.py",
    "g6/core/evidence.py",
    "g6/core/evidence_grade.py",
    "g6/core/extension_points.py",
    "g6/core/external_data.py",
    "g6/core/failure_modes.py",
    "g6/core/git_env.py",
    "g6/core/host_models.py",
    "g6/core/http.py",
    "g6/core/keys.py",
    "g6/core/ledger.py",
    "g6/core/llm.py",
    "g6/core/maturity.py",
    "g6/core/model_calls.py",
    "g6/core/objective_contract.py",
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
    "g6/core/risk_policy.py",
    "g6/core/sandbox.py",
    "g6/core/semantic.py",
    "g6/core/serialized_guidance.py",
    "g6/core/special.py",
    "g6/core/state_surface.py",
    "g6/core/stop.py",
    "g6/core/storage.py",
    "g6/core/validation_gates.py",
    "g6/core/verification/__init__.py",
    "g6/csf/__init__.py",
    "g6/csf/composition.py",
    "g6/csf/ltl.py",
    "g6/csf/policy.py",
    "g6/csf/rollback.py",
    "g6/csf/schema.py",
    "g6/csf/trace.py",
    "g6/csf/verifier.py",
    "g6/epistemic_integrity/__init__.py",
    "g6/epistemic_integrity/adjudicator.py",
    "g6/epistemic_integrity/epistemic_integrity_block.py",
    "g6/epistemic_integrity/markers.py",
    "g6/evidence/__init__.py",
    "g6/evidence/certificate.py",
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
      "barber_example",
      "beta",
      "beta_cdf",
      "bounds",
      "convergence",
      "credible_interval",
      "evidence",
      "gamma",
      "gamma_cdf",
      "mh",
      "misfit",
      "moments",
      "normal",
      "numerics",
      "prediction",
      "prior_shift",
      "sampler_metadata"
    ],
    "reviewed": {
      "adapter_sha256": "d0b0e09d425aa25c84a42b26a2db8b7ee6ea97fc04e1b978146f91298c997dcf",
      "artifact_sha256": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
      "cases_sha256": "017fefff404e3d04e203c7078f650d26051929b4090e82b505ada2280ab1ebd4",
      "refusals": [
        "MLError",
        "NotConverged"
      ],
      "rules_sha256": "560a85640dbc7c9bd01fc1141bdfe1cc6426881b0c14079e8b8fd7571dc4f9d8",
      "sources_sha256": {
        "barber-beta": "4c2c27d37c4e6494f38a4eda1b82a59a6c56f6221e8f6613caccba9fcb049210",
        "barber-evidence": "87d59985c7964614baf4a9c5cd86dfb942d934b194b554fc5bf9ccd70d92e071",
        "barber-mh": "a13856ce66ec75339aecf11e27065312efc2fb7ff6f29b2067cdcc940e854825",
        "barber-prediction": "5a2c665eb7259ccf0d674637024846c9747234a0e390c9c5d0460307d13969c8",
        "bolstad-14": "e5b03f551edb1a0785722b1186f51b70b1cd852ee71e7b8812d05aa923647646",
        "bolstad-17": "38655827a5cfd7a61bec17b8684064e024c766c248e1bf5723691a4ef73f8b60",
        "bolstad-20": "4dfb40d631413d14ca3483039353dc6cb0bb9f40f17c0b3c917dc93ab7de11ef",
        "dlmf-beta": "febf39d3f772301df2ccc71ad851085056f371167623587e150b09a7c05252e4",
        "dlmf-gamma": "24d45cd17c2381d23d77167daf7f25c63043861121e0e5df3ec9a83bdda071f7",
        "vehtari-2021": "02e8a6d978c15c0aebe2be951eafee5acd157fd072a96502544d14963cdc4597"
      }
    },
    "reviewer": "Claude Sonnet 5.5 (fresh independent reader after the cited-only change, 2026-10-25); the records of the other rules are kept from the earlier readers",
    "sha256": "354f4ae46bc735c2bdb0c63583575e8e91dab7d3c6738946197dfb4da2895b11"
  },
  "inherits": null,
  "inputs_sha256": "28a2e7a9ce4c4dc08c7a9e074254a99115e4846c9310e55ce043a6ed5d0eae83",
  "isolation": {
    "backend": "bubblewrap",
    "network": false,
    "why": ""
  },
  "issuer": {
    "artifact_seq": 1,
    "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
    "catalogue_sha": "",
    "checks": [
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "barber_example:known",
        "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
        "controls": [
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:0:2ea1f986d16395ea4136e38bb1ba72a11a0296494c3f924bf590ab3263128b2c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:1:945e7e34e4849422dafca2517ca21405aa157c990bb61db3cedf5461b579a368",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:2:fe4b7f04b8830d494b35d7cc7c0d7b550c3e90f305834e83ebfab51e52c8f40b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:3:dbc48e7a99348c3b2588c9bc5ac9875cd9d7a6a8e5ef6397c9cf782867dcec3a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:4:ce7f0923a2fe63654f9ebdf17544062ebb3d9cda07a5474577a56085fc2f1ed9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:5:e43f0c9a7073b08cb39c24383065b982c967a86d834e5201f67de714ded3d368",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:6:8b321e2f54c37b90607e66fdbd26417c824ce1fdfab357d17f704a337a28a234",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:7:7258a8823b84c695e85e82a411ae2ee69a750c857710600ac9a12d2c381222dd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:8:5bfa61850209d933f64355590994e9b5d2d938c6b11ae6921c752d4f714f3e9d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:9:58cd6d94a1667db3b9155a02b347125d58e7c80c516b54dbdd5a4cdcb2df0a16",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:10:29292939d17f8b575d2caa01b8a869cd5437d27fd4cc8a89295aae16965e2a92",
            "generated_by": "g6",
            "killed": true,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
            "control_id": "barber_example:known:mutant:11:352f39db403b3f60dad0ea82dae2298a6e02ca94d63b23f823836ea74a2921ad",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 26,
        "predicates": [
          "barber_example"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "barber_example:second_route",
        "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
        "controls": [
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:0:2ea1f986d16395ea4136e38bb1ba72a11a0296494c3f924bf590ab3263128b2c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:1:945e7e34e4849422dafca2517ca21405aa157c990bb61db3cedf5461b579a368",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:2:fe4b7f04b8830d494b35d7cc7c0d7b550c3e90f305834e83ebfab51e52c8f40b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:3:dbc48e7a99348c3b2588c9bc5ac9875cd9d7a6a8e5ef6397c9cf782867dcec3a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:4:ce7f0923a2fe63654f9ebdf17544062ebb3d9cda07a5474577a56085fc2f1ed9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:5:e43f0c9a7073b08cb39c24383065b982c967a86d834e5201f67de714ded3d368",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:6:8b321e2f54c37b90607e66fdbd26417c824ce1fdfab357d17f704a337a28a234",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:7:7258a8823b84c695e85e82a411ae2ee69a750c857710600ac9a12d2c381222dd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:8:5bfa61850209d933f64355590994e9b5d2d938c6b11ae6921c752d4f714f3e9d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:9:58cd6d94a1667db3b9155a02b347125d58e7c80c516b54dbdd5a4cdcb2df0a16",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:10:29292939d17f8b575d2caa01b8a869cd5437d27fd4cc8a89295aae16965e2a92",
            "generated_by": "g6",
            "killed": true,
            "predicate": "barber_example",
            "seq": 25
          },
          {
            "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
            "control_id": "barber_example:second_route:mutant:11:352f39db403b3f60dad0ea82dae2298a6e02ca94d63b23f823836ea74a2921ad",
            "generated_by": "g6",
            "killed": false,
            "predicate": "barber_example",
            "seq": 25
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 26,
        "predicates": [
          "barber_example"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "beta:known",
        "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
        "controls": [
          {
            "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
            "control_id": "beta:known:mutant:0:78055148048af96c029f75d3b382d029d6727c3668f06329a5d9779b073ec97a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
            "control_id": "beta:known:mutant:1:a6cec6c0f6da3cd36bef869fd32fc42620439c64ff5fc73edfac77ab96c7e410",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
            "control_id": "beta:known:mutant:2:67464d866c18e32b337a11102db4959b425de93b0f905a317d553645373b9a79",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
            "control_id": "beta:known:mutant:3:48df3d881ac93c4dafce91e4d5b3ac4e72f1786c42188a0afe264746e4c36ba5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
            "control_id": "beta:known:mutant:4:c6d656ce55cf3801e30c7ed20b48c845596798bdb49361c6a8b490ac011d6d18",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
            "control_id": "beta:known:mutant:5:cb49f93db13d1fc5255b8d1bd67e7398c04b7b3f6eba417333a3503ddf3e4a93",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
            "control_id": "beta:known:mutant:6:64479a8b35ec8b7581ef638798e9818cea1a7b63b5567b02c5eabb11d968559c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta",
            "seq": 28
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 29,
        "predicates": [
          "beta"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "beta:second_route",
        "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
        "controls": [
          {
            "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
            "control_id": "beta:second_route:mutant:0:78055148048af96c029f75d3b382d029d6727c3668f06329a5d9779b073ec97a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
            "control_id": "beta:second_route:mutant:1:a6cec6c0f6da3cd36bef869fd32fc42620439c64ff5fc73edfac77ab96c7e410",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
            "control_id": "beta:second_route:mutant:2:67464d866c18e32b337a11102db4959b425de93b0f905a317d553645373b9a79",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
            "control_id": "beta:second_route:mutant:3:48df3d881ac93c4dafce91e4d5b3ac4e72f1786c42188a0afe264746e4c36ba5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
            "control_id": "beta:second_route:mutant:4:c6d656ce55cf3801e30c7ed20b48c845596798bdb49361c6a8b490ac011d6d18",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
            "control_id": "beta:second_route:mutant:5:cb49f93db13d1fc5255b8d1bd67e7398c04b7b3f6eba417333a3503ddf3e4a93",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta",
            "seq": 28
          },
          {
            "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
            "control_id": "beta:second_route:mutant:6:64479a8b35ec8b7581ef638798e9818cea1a7b63b5567b02c5eabb11d968559c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta",
            "seq": 28
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 29,
        "predicates": [
          "beta"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "beta_cdf:known",
        "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
        "controls": [
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:0:2ea1f986d16395ea4136e38bb1ba72a11a0296494c3f924bf590ab3263128b2c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:1:945e7e34e4849422dafca2517ca21405aa157c990bb61db3cedf5461b579a368",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:2:fe4b7f04b8830d494b35d7cc7c0d7b550c3e90f305834e83ebfab51e52c8f40b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:3:dbc48e7a99348c3b2588c9bc5ac9875cd9d7a6a8e5ef6397c9cf782867dcec3a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:4:ce7f0923a2fe63654f9ebdf17544062ebb3d9cda07a5474577a56085fc2f1ed9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:5:e43f0c9a7073b08cb39c24383065b982c967a86d834e5201f67de714ded3d368",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:6:8b321e2f54c37b90607e66fdbd26417c824ce1fdfab357d17f704a337a28a234",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:7:7258a8823b84c695e85e82a411ae2ee69a750c857710600ac9a12d2c381222dd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:8:5bfa61850209d933f64355590994e9b5d2d938c6b11ae6921c752d4f714f3e9d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:9:58cd6d94a1667db3b9155a02b347125d58e7c80c516b54dbdd5a4cdcb2df0a16",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:10:29292939d17f8b575d2caa01b8a869cd5437d27fd4cc8a89295aae16965e2a92",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
            "control_id": "beta_cdf:known:mutant:11:352f39db403b3f60dad0ea82dae2298a6e02ca94d63b23f823836ea74a2921ad",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 32,
        "predicates": [
          "beta_cdf"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "beta_cdf:second_route",
        "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
        "controls": [
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:0:2ea1f986d16395ea4136e38bb1ba72a11a0296494c3f924bf590ab3263128b2c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:1:945e7e34e4849422dafca2517ca21405aa157c990bb61db3cedf5461b579a368",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:2:fe4b7f04b8830d494b35d7cc7c0d7b550c3e90f305834e83ebfab51e52c8f40b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:3:dbc48e7a99348c3b2588c9bc5ac9875cd9d7a6a8e5ef6397c9cf782867dcec3a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:4:ce7f0923a2fe63654f9ebdf17544062ebb3d9cda07a5474577a56085fc2f1ed9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:5:e43f0c9a7073b08cb39c24383065b982c967a86d834e5201f67de714ded3d368",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:6:8b321e2f54c37b90607e66fdbd26417c824ce1fdfab357d17f704a337a28a234",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:7:7258a8823b84c695e85e82a411ae2ee69a750c857710600ac9a12d2c381222dd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:8:5bfa61850209d933f64355590994e9b5d2d938c6b11ae6921c752d4f714f3e9d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:9:58cd6d94a1667db3b9155a02b347125d58e7c80c516b54dbdd5a4cdcb2df0a16",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:10:29292939d17f8b575d2caa01b8a869cd5437d27fd4cc8a89295aae16965e2a92",
            "generated_by": "g6",
            "killed": true,
            "predicate": "beta_cdf",
            "seq": 31
          },
          {
            "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
            "control_id": "beta_cdf:second_route:mutant:11:352f39db403b3f60dad0ea82dae2298a6e02ca94d63b23f823836ea74a2921ad",
            "generated_by": "g6",
            "killed": false,
            "predicate": "beta_cdf",
            "seq": 31
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 32,
        "predicates": [
          "beta_cdf"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "bounds:known",
        "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
        "controls": [
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:removal:0:2b564c3ef3cff04ac1ca08d61637dbad38637f1add3d9bca076cc583b474f88a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:1:d471ce8b472e8741d7d1fc80c785fbe5c33964c315193976ea5f0cec55c4ccd0",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:2:85aed88616bc524a5f4ba391034cec17e0257a9c56748a6e226a31f3f8792f91",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:3:0d8ee2cf7c73eeaa0b901fc397b26f93bec96e67323f539dc00b5e980d560023",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:4:d8f0203674980cb3aa36abe128a585940f11df1f95a7eee76d323eb7595aef5c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:5:827445c8ea91913f7264ffee58fef249e7edb5c7937b54cf85c9546d8e82c1d7",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:6:464a927510391c24851f03344cc8786c9373557df74c90c9f9b7390783ede0c9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:7:0054e3c48cb9913022ab8c817aae5440cb64a3058a655afed0b2fca6d7030caf",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:8:75237d97f59cfec68144eec47a40e50d5ae03638e937a8fb4c93a008fa279bf0",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:9:74c6e040fb51db8e2c1c350dfa609b329ec322a52fc1bf73df38a76b3448e1ec",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:10:c286557374134c053fa82e81ef7c6a0a94a1c700cf7e6c5ff04d20838dbb6d1d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:11:87309531d0525459b221dd020248386c2ace1d895ae6f9c829a7f3de93d83d83",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:boundary:12:ee02f4576af1bbb2aca3b3d93ac4aa43c28c9b020f05c98ee6c8689880c8e4ac",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:mutant:13:4e5ee727047a8dddc60b24290cb5a2bf7b796b264e71911dd87309d8d6ded75a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:mutant:14:d9fd0a265611d553b9d704ec3a3b782124ca85b04c6612318ddeadbab878e924",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:mutant:15:d37db2c31272af822f91b558e6be99fe6e59e459224f2324c8abdaa65f9a182d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:mutant:16:819aea3e5ce657715a4046a5f914ee9a5e080535601b42a298788563adb63e4a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:mutant:17:a189783232fd983da390f06dff7efdcb12af2a0a6cb7858786162569355f10ac",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:mutant:18:8333b00ea119b6c1165a56f4108c33e58e5f5389521db5e58adaebada1e71c20",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:mutant:19:416215bede38c2744793700953d3d699baa447111a8809bed07cadb2e0cd1f87",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
          },
          {
            "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
            "control_id": "bounds:known:mutant:20:61d1f1f6abcaf0e3c71bdfb24d6f60ceb47978b71e888417b1216ffa785a4309",
            "generated_by": "g6",
            "killed": false,
            "predicate": "bounds",
            "seq": 34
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
        "check_id": "convergence:known",
        "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
        "controls": [
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:0:28ea5608cd2227b99eb4e9b31fd484132b65c7ea3ddc2f05d3d86ed6f812e882",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:1:0716c4b8ed5c7d06b7deb864d90e1d52cd3afad25f9888f569c16199ceda8647",
            "generated_by": "g6",
            "killed": true,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:2:a35549eaf03908722cade5682dc12d12fd3cbf9f5d88261e130c2c694426a592",
            "generated_by": "g6",
            "killed": true,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:3:b55411178b786c56a509d4799872fa0a7d53ca6b2689e9f00d6d2382b8a1d538",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:4:711fe3cbf1c0851c7f45be8f8a405ce56154d660b707ec9b40e5ce00b9bc33a1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:5:ddcf77b1f04a9a21f4c42fe4043f78f0e87fd71136f787cd8f84e91479c14b4c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:6:b8968f5aaac5cdd0ba0245dfef1aa6ff40b3cf8fc137884bccf9d1022e9bb6c3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:7:f8ecfbfd93ddf4001173bc1ad94293b2f0bca19fd10ae93e392f85243e94fad1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:8:0a74ca93c74e85c6cde4aca4a1a1f6fc8e4def853be08f18619d83297e13e15b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:9:8b61849aff0a678fbadb8f44aa22249ee8be1274d240d5ae2017a0b84311e171",
            "generated_by": "g6",
            "killed": true,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:10:3911f0c79bd66f3ce055af7529f7d5b84c22087f99228016ac237f3d2fa138fa",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
            "control_id": "convergence:known:mutant:11:294711ebf4100d821f30a7873fd3a1c7beac30d640d5bb9f032a591337010c2b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 38,
        "predicates": [
          "convergence"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "convergence:second_route",
        "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
        "controls": [
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:0:28ea5608cd2227b99eb4e9b31fd484132b65c7ea3ddc2f05d3d86ed6f812e882",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:1:0716c4b8ed5c7d06b7deb864d90e1d52cd3afad25f9888f569c16199ceda8647",
            "generated_by": "g6",
            "killed": true,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:2:a35549eaf03908722cade5682dc12d12fd3cbf9f5d88261e130c2c694426a592",
            "generated_by": "g6",
            "killed": true,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:3:b55411178b786c56a509d4799872fa0a7d53ca6b2689e9f00d6d2382b8a1d538",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:4:711fe3cbf1c0851c7f45be8f8a405ce56154d660b707ec9b40e5ce00b9bc33a1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:5:ddcf77b1f04a9a21f4c42fe4043f78f0e87fd71136f787cd8f84e91479c14b4c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:6:b8968f5aaac5cdd0ba0245dfef1aa6ff40b3cf8fc137884bccf9d1022e9bb6c3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:7:f8ecfbfd93ddf4001173bc1ad94293b2f0bca19fd10ae93e392f85243e94fad1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:8:0a74ca93c74e85c6cde4aca4a1a1f6fc8e4def853be08f18619d83297e13e15b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:9:8b61849aff0a678fbadb8f44aa22249ee8be1274d240d5ae2017a0b84311e171",
            "generated_by": "g6",
            "killed": true,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:10:3911f0c79bd66f3ce055af7529f7d5b84c22087f99228016ac237f3d2fa138fa",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          },
          {
            "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
            "control_id": "convergence:second_route:mutant:11:294711ebf4100d821f30a7873fd3a1c7beac30d640d5bb9f032a591337010c2b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "convergence",
            "seq": 37
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 38,
        "predicates": [
          "convergence"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "credible_interval:known",
        "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
        "controls": [
          {
            "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
            "control_id": "credible_interval:known:mutant:0:23cf613037f5a982fbbb359a296b4834988dbac459509a40027545ccba024bed",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
            "control_id": "credible_interval:known:mutant:1:e8d97b5d74854bee87d1e4973ed70f906d8d70c9b8b4a09b67b3349cc4653699",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
            "control_id": "credible_interval:known:mutant:2:3e1fd7cf2999fd430cb2d2a71a9a8a5050ecb101176e39dc7e1ca240a75e65f9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
            "control_id": "credible_interval:known:mutant:3:2a330084ba7026f4b202521ea54ce0465752303cea6a2d7706f272ae2d3d0b49",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
            "control_id": "credible_interval:known:mutant:4:e661c09fb664359074558cbf212a15ea3ab4762c3de1b89caa78075b1eb050ad",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
            "control_id": "credible_interval:known:mutant:5:d85b0b9d2b568895e182b82fc9b5f7b13b142b3ff1e24a37436753cfbf8cdbdd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
            "control_id": "credible_interval:known:mutant:6:f55a3e2bb866231df135149690b6465a69fbaf36980f7e0b501af8d344fdc965",
            "generated_by": "g6",
            "killed": true,
            "predicate": "credible_interval",
            "seq": 40
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 41,
        "predicates": [
          "credible_interval"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "credible_interval:second_route",
        "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
        "controls": [
          {
            "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
            "control_id": "credible_interval:second_route:mutant:0:23cf613037f5a982fbbb359a296b4834988dbac459509a40027545ccba024bed",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
            "control_id": "credible_interval:second_route:mutant:1:e8d97b5d74854bee87d1e4973ed70f906d8d70c9b8b4a09b67b3349cc4653699",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
            "control_id": "credible_interval:second_route:mutant:2:3e1fd7cf2999fd430cb2d2a71a9a8a5050ecb101176e39dc7e1ca240a75e65f9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
            "control_id": "credible_interval:second_route:mutant:3:2a330084ba7026f4b202521ea54ce0465752303cea6a2d7706f272ae2d3d0b49",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
            "control_id": "credible_interval:second_route:mutant:4:e661c09fb664359074558cbf212a15ea3ab4762c3de1b89caa78075b1eb050ad",
            "generated_by": "g6",
            "killed": false,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
            "control_id": "credible_interval:second_route:mutant:5:d85b0b9d2b568895e182b82fc9b5f7b13b142b3ff1e24a37436753cfbf8cdbdd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "credible_interval",
            "seq": 40
          },
          {
            "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
            "control_id": "credible_interval:second_route:mutant:6:f55a3e2bb866231df135149690b6465a69fbaf36980f7e0b501af8d344fdc965",
            "generated_by": "g6",
            "killed": true,
            "predicate": "credible_interval",
            "seq": 40
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 41,
        "predicates": [
          "credible_interval"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "evidence:known",
        "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
        "controls": [
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:0:cf225eb8b898bcf0d8dbfab27ea437b335a2abc1a785901e82681bccb9b13ef6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:1:dfb9d65581a3fe1ded3701abcb36f9f30938b1ba9e868b98442a61ad146d8670",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:2:4b3914d9fbd54daf58774dd6dfc7bba09f0a60e6c0a91153caeffb8bfe62bb22",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:3:69ac882564ba44c781b0a04d0f25a4bc5f0dc0b84c181e2da70b6581f80637b9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:4:87463592cff06257d11b22c76cf20f8c5f45c34118a32d5e854776227ddaaf64",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:5:97bc2db323d5bf4ca45dff71874c50be4b8ad2435a24088d596d8a29a1498545",
            "generated_by": "g6",
            "killed": false,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:6:22713cb567667748a182873a7a1b03903427480c743d59cd9fbe0bb84ccd5cc4",
            "generated_by": "g6",
            "killed": false,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:7:a2ae87e1fd406ada8e6cf795952f25ae6266959eee02afca0aaf6c7c99df6165",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:8:bab5f61b01b9384ed49537257652e9805b1e6d1fb6f591152e5a9ac91fd39f9f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:9:e69d66ef0b50ff959fa50c3a1e6705c0f56bc04bc963cbce70be872bc483cb48",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:10:9335f6242e2b6d736e24cb4596090d20a42867f8835c9e11f03469de7b404d0f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
            "control_id": "evidence:known:mutant:11:bbe82f8a80d5c3bc7e718a1031810a861e49f0d3ddfbc4a73cb4771199cd4f23",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 44,
        "predicates": [
          "evidence"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "evidence:second_route",
        "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
        "controls": [
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:0:cf225eb8b898bcf0d8dbfab27ea437b335a2abc1a785901e82681bccb9b13ef6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:1:dfb9d65581a3fe1ded3701abcb36f9f30938b1ba9e868b98442a61ad146d8670",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:2:4b3914d9fbd54daf58774dd6dfc7bba09f0a60e6c0a91153caeffb8bfe62bb22",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:3:69ac882564ba44c781b0a04d0f25a4bc5f0dc0b84c181e2da70b6581f80637b9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:4:87463592cff06257d11b22c76cf20f8c5f45c34118a32d5e854776227ddaaf64",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:5:97bc2db323d5bf4ca45dff71874c50be4b8ad2435a24088d596d8a29a1498545",
            "generated_by": "g6",
            "killed": false,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:6:22713cb567667748a182873a7a1b03903427480c743d59cd9fbe0bb84ccd5cc4",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:7:a2ae87e1fd406ada8e6cf795952f25ae6266959eee02afca0aaf6c7c99df6165",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:8:bab5f61b01b9384ed49537257652e9805b1e6d1fb6f591152e5a9ac91fd39f9f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:9:e69d66ef0b50ff959fa50c3a1e6705c0f56bc04bc963cbce70be872bc483cb48",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:10:9335f6242e2b6d736e24cb4596090d20a42867f8835c9e11f03469de7b404d0f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "evidence",
            "seq": 43
          },
          {
            "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
            "control_id": "evidence:second_route:mutant:11:bbe82f8a80d5c3bc7e718a1031810a861e49f0d3ddfbc4a73cb4771199cd4f23",
            "generated_by": "g6",
            "killed": true,
            "predicate": "evidence",
            "seq": 43
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 44,
        "predicates": [
          "evidence"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "gamma:known",
        "check_sha": "4cc5a2d92ed2389d75fb169e4a4d2528c97732787c05e2b7702456201830ffde",
        "controls": [
          {
            "check_sha": "4cc5a2d92ed2389d75fb169e4a4d2528c97732787c05e2b7702456201830ffde",
            "control_id": "gamma:known:mutant:0:0e742ea65025f4713f0fd3d4326b7adf25e034635a25b26f380c23ffe29e1120",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "4cc5a2d92ed2389d75fb169e4a4d2528c97732787c05e2b7702456201830ffde",
            "control_id": "gamma:known:mutant:1:62d133c194f609a190563f3b3cf945e8bf2e7b3c8981c29710cd3a72741b7cb3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "4cc5a2d92ed2389d75fb169e4a4d2528c97732787c05e2b7702456201830ffde",
            "control_id": "gamma:known:mutant:2:14b890ceb790405bf0fb59fe8758d4f092cfb1b734c79c5d2f78f75aaa39b957",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "4cc5a2d92ed2389d75fb169e4a4d2528c97732787c05e2b7702456201830ffde",
            "control_id": "gamma:known:mutant:3:943dcc97e72522731ae93773adedd7653b56d0b5e1ff110ec9d361302b29eff7",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "4cc5a2d92ed2389d75fb169e4a4d2528c97732787c05e2b7702456201830ffde",
            "control_id": "gamma:known:mutant:4:8a1e713f3b1f71440deb8e19c28a2292e2baee50ee202c265bfa5c3fbb045d4d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "4cc5a2d92ed2389d75fb169e4a4d2528c97732787c05e2b7702456201830ffde",
            "control_id": "gamma:known:mutant:5:08ca65554eeec729ca9dbd32048d6ecb7250beb10c39e303f3df01fab281b6d8",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma",
            "seq": 46
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 47,
        "predicates": [
          "gamma"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "gamma:second_route",
        "check_sha": "95d7bb4c919440938dfeb422477597579f291e9037e15774c5164e17fd98b6f0",
        "controls": [
          {
            "check_sha": "95d7bb4c919440938dfeb422477597579f291e9037e15774c5164e17fd98b6f0",
            "control_id": "gamma:second_route:mutant:0:0e742ea65025f4713f0fd3d4326b7adf25e034635a25b26f380c23ffe29e1120",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "95d7bb4c919440938dfeb422477597579f291e9037e15774c5164e17fd98b6f0",
            "control_id": "gamma:second_route:mutant:1:62d133c194f609a190563f3b3cf945e8bf2e7b3c8981c29710cd3a72741b7cb3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "95d7bb4c919440938dfeb422477597579f291e9037e15774c5164e17fd98b6f0",
            "control_id": "gamma:second_route:mutant:2:14b890ceb790405bf0fb59fe8758d4f092cfb1b734c79c5d2f78f75aaa39b957",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "95d7bb4c919440938dfeb422477597579f291e9037e15774c5164e17fd98b6f0",
            "control_id": "gamma:second_route:mutant:3:943dcc97e72522731ae93773adedd7653b56d0b5e1ff110ec9d361302b29eff7",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "95d7bb4c919440938dfeb422477597579f291e9037e15774c5164e17fd98b6f0",
            "control_id": "gamma:second_route:mutant:4:8a1e713f3b1f71440deb8e19c28a2292e2baee50ee202c265bfa5c3fbb045d4d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma",
            "seq": 46
          },
          {
            "check_sha": "95d7bb4c919440938dfeb422477597579f291e9037e15774c5164e17fd98b6f0",
            "control_id": "gamma:second_route:mutant:5:08ca65554eeec729ca9dbd32048d6ecb7250beb10c39e303f3df01fab281b6d8",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma",
            "seq": 46
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 47,
        "predicates": [
          "gamma"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "gamma_cdf:known",
        "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
        "controls": [
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:0:6b636538746da6d89d012c9f52f6790ff9bdedd447b9e093d228aff7476d2d5c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:1:e1332c6611b72ce4cb2539dbd47c3642ebd7c3d2b7c9c83fdb1affe59525a1e3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:2:0502ec4e4afaf69b604cc1a6b6755138ffc5a30a9b3ccf011a7d6ce4f7db5607",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:3:ce5d2d4fa74790d35b806229c94ccfd24437d18f4ab52f3da699f3d45787870e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:4:602f83c6a1ff6483017fd7bce35e7bbe6851a4624c88f2d09efb4e506076ca9d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:5:1dd293b0821e2ab6a14a6456ccc82affe1822ac423a6960ba04518ca9133b5c8",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:6:c9b660a746b23bc112f2a612fab8f1c25beb167a9e4cbd029c762d8136c444f3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:7:8c6a7d5a247d4844c6ca0cb42506ec15bce4033ad2925afe8d023d207a988a60",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:8:459442248f2d6bea44a492d0f2a960c8be92c8459a6fbbe9cd2e98a009b55249",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:9:5d1e3f49531883fe770f5853804f238e709d686c3313b1d57c259ac3215c4b84",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:10:80e56f495dea072faf5dd20795c13ef7ae7c952f3a36cb5b748b1e084a32ddbf",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
            "control_id": "gamma_cdf:known:mutant:11:092dd1527d217d4ff15adb18f62be5cee34045bdf1e68fd8a3dc7c7393bd0438",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 50,
        "predicates": [
          "gamma_cdf"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "gamma_cdf:second_route",
        "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
        "controls": [
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:0:6b636538746da6d89d012c9f52f6790ff9bdedd447b9e093d228aff7476d2d5c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:1:e1332c6611b72ce4cb2539dbd47c3642ebd7c3d2b7c9c83fdb1affe59525a1e3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:2:0502ec4e4afaf69b604cc1a6b6755138ffc5a30a9b3ccf011a7d6ce4f7db5607",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:3:ce5d2d4fa74790d35b806229c94ccfd24437d18f4ab52f3da699f3d45787870e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:4:602f83c6a1ff6483017fd7bce35e7bbe6851a4624c88f2d09efb4e506076ca9d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:5:1dd293b0821e2ab6a14a6456ccc82affe1822ac423a6960ba04518ca9133b5c8",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:6:c9b660a746b23bc112f2a612fab8f1c25beb167a9e4cbd029c762d8136c444f3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:7:8c6a7d5a247d4844c6ca0cb42506ec15bce4033ad2925afe8d023d207a988a60",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:8:459442248f2d6bea44a492d0f2a960c8be92c8459a6fbbe9cd2e98a009b55249",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:9:5d1e3f49531883fe770f5853804f238e709d686c3313b1d57c259ac3215c4b84",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:10:80e56f495dea072faf5dd20795c13ef7ae7c952f3a36cb5b748b1e084a32ddbf",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gamma_cdf",
            "seq": 49
          },
          {
            "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
            "control_id": "gamma_cdf:second_route:mutant:11:092dd1527d217d4ff15adb18f62be5cee34045bdf1e68fd8a3dc7c7393bd0438",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gamma_cdf",
            "seq": 49
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 50,
        "predicates": [
          "gamma_cdf"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "mh:known",
        "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
        "controls": [
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:0:a1de6726343d5d09e3ec95537061931248f6f8e48244f0ab11703cf5c947dd10",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:1:5024b4ee7d9afc7e014c586e5dc244ebfb434fb1cc5b0efda9f66e768c37f8ae",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:2:46924671f9f778043c4e56d0bcfca2d90c02ae7592b356e72f61f8ee4f919f02",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:3:6a45758b48994159a687a30b506205981cd96a528c5c10ea75c10890628d48da",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:4:ddc3836ada6bd611489bb75ff3db6ae041020689a29fae26b6e9a41904d9fbdd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:5:7e054cb0b6bcce988ebe54acfd572defb6dff75a608b5d4e85a5120e7a1bf330",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:6:2e3babfaea1b074d63a3c37b56af559cfe43c7a1f120141b46f982266f4f1085",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:7:0b112f8784344ac512e81b4f8f12254e00de520d54deb87be148c9854f99768d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:8:77cc790d38db5204f6efcb0e6123fa54dc73e8543efa1f72731277a651875395",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:9:2908bf63276498e657e034cc9bab44bf7ab3ec4ac686aee2fc8ea64105cef0f7",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:10:510dad7e49e04e495eb0662226cf1ab9c3d3707ed883992dd9e7857ec5d5651f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
            "control_id": "mh:known:mutant:11:e17f5b983c30be4b98ed84bb73b147fb5f35e931543b2d79cc683435a2d34fbd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "mh",
            "seq": 52
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 53,
        "predicates": [
          "mh"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "mh:second_route",
        "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
        "controls": [
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:0:a1de6726343d5d09e3ec95537061931248f6f8e48244f0ab11703cf5c947dd10",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:1:5024b4ee7d9afc7e014c586e5dc244ebfb434fb1cc5b0efda9f66e768c37f8ae",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:2:46924671f9f778043c4e56d0bcfca2d90c02ae7592b356e72f61f8ee4f919f02",
            "generated_by": "g6",
            "killed": true,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:3:6a45758b48994159a687a30b506205981cd96a528c5c10ea75c10890628d48da",
            "generated_by": "g6",
            "killed": true,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:4:ddc3836ada6bd611489bb75ff3db6ae041020689a29fae26b6e9a41904d9fbdd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:5:7e054cb0b6bcce988ebe54acfd572defb6dff75a608b5d4e85a5120e7a1bf330",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:6:2e3babfaea1b074d63a3c37b56af559cfe43c7a1f120141b46f982266f4f1085",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:7:0b112f8784344ac512e81b4f8f12254e00de520d54deb87be148c9854f99768d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:8:77cc790d38db5204f6efcb0e6123fa54dc73e8543efa1f72731277a651875395",
            "generated_by": "g6",
            "killed": false,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:9:2908bf63276498e657e034cc9bab44bf7ab3ec4ac686aee2fc8ea64105cef0f7",
            "generated_by": "g6",
            "killed": true,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:10:510dad7e49e04e495eb0662226cf1ab9c3d3707ed883992dd9e7857ec5d5651f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "mh",
            "seq": 52
          },
          {
            "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
            "control_id": "mh:second_route:mutant:11:e17f5b983c30be4b98ed84bb73b147fb5f35e931543b2d79cc683435a2d34fbd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "mh",
            "seq": 52
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 53,
        "predicates": [
          "mh"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "misfit:known",
        "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
        "controls": [
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:removal:0:4593d9f25f71eef2fc6b25c0ade8156b256ef0b17c0abd15d191c89f468ada6a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:1:48445973fdcd4da643d7492497c3fc4ec15e50b66b67d7092384224c1912b93e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:2:5be273a1611711ade71753d099fa16e7e6763d2b006f1b25e5b00af976fc40c9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:3:d692c468b6b3b712fd5ca367af6607fce8e198fbbbcef8ce218811d9dd817bb9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:4:e579a97621a1076ac3145dfabf0391c7121f8665b022f456d5736ec66d549ce1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:5:9398610f03bcb87cf4b94a690684359f9d768832ca0e80104290e39f05015433",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:6:343e9aa47ed0cc9e9bc1d13626f1e884a28e69e4863008deaca3e7f87069d5c3",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:7:ebb7e0dbd11715f796e697bcb4215dbf8e8a56568bf575569ddd73b1ffafae61",
            "generated_by": "g6",
            "killed": true,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:8:f3e18e383b307aafa9e82c3e9213c00daf4e3a94ef73676f1bc264883af16ab9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:boundary:9:d72e5fdad94d6a7e39b51d82b2681454a12f58a9b40787232fa8dc23c166697e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:mutant:10:056abed1b8f14d163f86fad6f8ead020b5f38c4e6721dd92407122cc380b7da6",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:mutant:11:abe690002cae48eed1443552729c7788a160eb78588f7c2e23ce6c680ed4c2d1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:mutant:12:ead3654c7b73efbb31bb1b48100cb53fb2fc9ed1e35f222e341c977b1e9fd14b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:mutant:13:aa1124b4a4363a003c3d3b302888a7e9edf41fd589bf1ef302f3014826bb54ce",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:mutant:14:5bdd45f812569a86fb36daa55593d3d8d776f444241c0d9d167feaf8ad62ec67",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:mutant:15:92a67e9aa6a63a2f994678918c75cff74b7ac0138a8531ed4048559099096e67",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:mutant:16:7cda09ea24a0eb1d3ad493af33643bc8ce283e07f9bb2f37b68ce95ae526019e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "misfit",
            "seq": 55
          },
          {
            "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
            "control_id": "misfit:known:mutant:17:20a29a42393a04df9828670de4c53f1878c72d061589b84de521b14e40380695",
            "generated_by": "g6",
            "killed": true,
            "predicate": "misfit",
            "seq": 55
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "misfit"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "moments:known",
        "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
        "controls": [
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:0:66eef2cc4eca931656eeda3a4f7f2c73008973d3f41ae1bcb57511d05bf35582",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:1:2804540dabb8265bd2668b74d2557d57e1f6f07e22aa16d6c65f53aa4491a556",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:2:2641dbfc8e7d836e575aeca62ebeaab28be7c17e0e9ec05be1c5e4879409b044",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:3:7ed1b96632f104e8dbbbceb0b4847b0600cc9508ff28b3139cb27b1794ac6963",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:4:8369746340cf1317f6c1d88a199ed9438aba517ae07c658d5e3ce2067ea31f93",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:5:161f4da7a4fc1e1cee2b601560a0657ec60e354c7c57d042c139f568ecf0ca8e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:6:1d332fb30315ddbdf5549335af74c34f67e4e957954beeb6fecaa0d3a94d8afd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:7:7bfd3372eb5393b96fe5ec8349329cedee99ab82afbdbd63229ae60e08cd5d31",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:8:002eeb37c5992600707ae25b6b3701560a08a70bd9ec8728ebadca6611b792d9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:9:37cc72c57741dce183652c793f8bd6fe28c5d71aa08e788ac8a2ab0bd8984c79",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:10:6ee5bef56c2c37d93cc15009fa751f3484742da00e343241534c5f11399be593",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
            "control_id": "moments:known:mutant:11:053d20dc83f03b7e3cdbab6dfa807c2ab70854ce2d042985fd5aacf2368608dd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 59,
        "predicates": [
          "moments"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "moments:second_route",
        "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
        "controls": [
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:0:66eef2cc4eca931656eeda3a4f7f2c73008973d3f41ae1bcb57511d05bf35582",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:1:2804540dabb8265bd2668b74d2557d57e1f6f07e22aa16d6c65f53aa4491a556",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:2:2641dbfc8e7d836e575aeca62ebeaab28be7c17e0e9ec05be1c5e4879409b044",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:3:7ed1b96632f104e8dbbbceb0b4847b0600cc9508ff28b3139cb27b1794ac6963",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:4:8369746340cf1317f6c1d88a199ed9438aba517ae07c658d5e3ce2067ea31f93",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:5:161f4da7a4fc1e1cee2b601560a0657ec60e354c7c57d042c139f568ecf0ca8e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:6:1d332fb30315ddbdf5549335af74c34f67e4e957954beeb6fecaa0d3a94d8afd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:7:7bfd3372eb5393b96fe5ec8349329cedee99ab82afbdbd63229ae60e08cd5d31",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:8:002eeb37c5992600707ae25b6b3701560a08a70bd9ec8728ebadca6611b792d9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:9:37cc72c57741dce183652c793f8bd6fe28c5d71aa08e788ac8a2ab0bd8984c79",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:10:6ee5bef56c2c37d93cc15009fa751f3484742da00e343241534c5f11399be593",
            "generated_by": "g6",
            "killed": false,
            "predicate": "moments",
            "seq": 58
          },
          {
            "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
            "control_id": "moments:second_route:mutant:11:053d20dc83f03b7e3cdbab6dfa807c2ab70854ce2d042985fd5aacf2368608dd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "moments",
            "seq": 58
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 59,
        "predicates": [
          "moments"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "normal:known",
        "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
        "controls": [
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:0:79df6088372b3174d68f843f43247b9987eb4a1a9d78c97a233517cbe6df7412",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:1:cc77d5ce3b44bb3a507713ab5eada1df2edbce691b83df7b8cf01305c626fd1b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:2:92ef17f2497fa5f05ae4f65cee978a9cb2f754d57b38712e948bd862b2ee5f53",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:3:0081ceee9d0f32ffa3c0a9bd423751858b9ac8b07ea3770b719a9325f1e3ae26",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:4:65991ea15e3540720a9f02b534db29e4679e9070841f7c3aa6c9b1bfc6f14244",
            "generated_by": "g6",
            "killed": false,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:5:73fa40c7088d59b0c614b6a3a283cde1a8846adc4ef65590eda53cd0b6a6ee38",
            "generated_by": "g6",
            "killed": false,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:6:137e9b73ed5f2127876303fd73be34701bc3bf0919979bf62ac1f593a4f383bb",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:7:1871932520c9562cf61c28f10d822fb521c472aad23c80de3195f37e44180a5c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
            "control_id": "normal:known:mutant:8:5a8ea7fd104ce2ad7c553d521db4813c51d6dda36808ec65a5944e66f8278c84",
            "generated_by": "g6",
            "killed": false,
            "predicate": "normal",
            "seq": 61
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 62,
        "predicates": [
          "normal"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "normal:second_route",
        "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
        "controls": [
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:0:79df6088372b3174d68f843f43247b9987eb4a1a9d78c97a233517cbe6df7412",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:1:cc77d5ce3b44bb3a507713ab5eada1df2edbce691b83df7b8cf01305c626fd1b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:2:92ef17f2497fa5f05ae4f65cee978a9cb2f754d57b38712e948bd862b2ee5f53",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:3:0081ceee9d0f32ffa3c0a9bd423751858b9ac8b07ea3770b719a9325f1e3ae26",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:4:65991ea15e3540720a9f02b534db29e4679e9070841f7c3aa6c9b1bfc6f14244",
            "generated_by": "g6",
            "killed": false,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:5:73fa40c7088d59b0c614b6a3a283cde1a8846adc4ef65590eda53cd0b6a6ee38",
            "generated_by": "g6",
            "killed": false,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:6:137e9b73ed5f2127876303fd73be34701bc3bf0919979bf62ac1f593a4f383bb",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:7:1871932520c9562cf61c28f10d822fb521c472aad23c80de3195f37e44180a5c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "normal",
            "seq": 61
          },
          {
            "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
            "control_id": "normal:second_route:mutant:8:5a8ea7fd104ce2ad7c553d521db4813c51d6dda36808ec65a5944e66f8278c84",
            "generated_by": "g6",
            "killed": false,
            "predicate": "normal",
            "seq": 61
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 62,
        "predicates": [
          "normal"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "numerics:known",
        "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
        "controls": [
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:removal:0:6f49d4a8f3449ccb8fc49df027ea683cdcfa851162faa0fcf1e026044b221dc5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:1:3419fc854ba0fe21c97e8be95104d7076161941b8bad0f78f1e75b43946480ae",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:2:64c7fa59d47736bf989eff31d3d310aed4d5dd1cacf9c1cc1208393b634a9f89",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:3:f7dc0fa6a20bc4d6f19c0ff3533363e444827e22eee0cd1f0e11c54481618655",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:4:63800595cef8b3eef5f401e0cad8edbc472f448f5a871da28c2e5cabbe510c27",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:5:3f2295fdcbaf90b043ceaa57598a6d16ae642bca78046831e18aab77d3cfaa8c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:6:4c11a3ecfd65d45dd00301715cc1814ae86c1a9a3145e16c7b9a52b601348d3f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:7:d8482c58952d36d0ac4bfd91e41be4a2b4af36d9e14c78cd4b22f7a39a70df18",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:8:c7bd658516f2ab0485266e4d793c65ecd03dd282ebe330c1b76a7da603965e8d",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:9:3f6e046e7721efc977e2c73a57bb6d54b420a824a0bff0587d8536162b71b208",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:10:d6b0db07830f1bd14b46ef21907d0d52a806049e94327876b96201b7244fa50c",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:11:5c11e85a5bad880f7ff8a4ddcdd7047692ea4e5675365e3151129746c089dfd4",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:boundary:12:7c5e8fd85d02bf534a3e4eea4877da465b27e6276f8d24ec18cbe2e480a98e52",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:13:1da28151456ead07e95375ae4aa605dbb5c341150fe876af14495ce7e8d52939",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:14:c2e2401ea7a32d4b285533fe7e1dd2c6bf4d0ca4e69d7ec296bffea2207f45a0",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:15:eaf355a4de5ec5683a03feda7cd1c817e085a1e6722e3fffd4134a2e8e55db2b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:16:ee888790d9c1f1f50ea386b9f099b8867c69ba7d5ce398c651b640c9cc479782",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:17:f5b832a4f68ef7a2b6dd1b8ad09aafd5cd23a6ef4109a372f64083e348320ace",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:18:b700ffc06f4188f71d072fba4e7e34d7c6ffc7d92aaa411ca62490ba8baaaca2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:19:8c47795d7ae71404cea6516f637fd1618f5a51956f57257d79900be3608e59ae",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:20:e3903fba95954b22b6598ec00c7e3d9fa779ec2d59b6e235935f448ccfe9b64f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numerics",
            "seq": 64
          },
          {
            "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
            "control_id": "numerics:known:mutant:21:91151dfd182201066b2f6897d390b824d80b71a67e3136f2f4f60e684f4fae7e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numerics",
            "seq": 64
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "numerics"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "prediction:known",
        "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
        "controls": [
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:0:8a5f4ff50a5ead465e88e75e146690b7d8b734495f4a65cd5e522758ea0916ec",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:1:962dae8ac5c4417a775e8ab397add9205dc3394185c1e5f751cd872400136a11",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:2:b8d1412d98931c8d0707f2835879de148a311e78f7ef39b47f8b8f3fbd3851af",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:3:9b63125dcfa37b4b777da4e43ce7bb867697eb3927a3aba303b3775b817691ff",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:4:759f4f732d64744d838959158adad199732176cb38edebc30e002a76c889fb5f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:5:3fc1908af17d7706deae40e958df9544252819a4ea7511a2a09db3600c571198",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:6:a8fd403d9e3429e56526f9c879995a951583324c53e218d37a791a3703314fdf",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:7:dd6d95807892e0310e433fb4ba52f7a793dda23c5ee3788ea963a07ecdac05bb",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:8:50d21ff809b31e54f17f3d34a8c6bbc5c44faaab7c913e8b0d8ab919c2836f21",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:9:dcb9464655d775c9fe5139a290eb8328e0fa9b7e317531b6fba5500daf329ea9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:10:91f2b0fe0a68460312a01194e24bf35bd3038319ba74bc13c73bdb4eb391a9d0",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
            "control_id": "prediction:known:mutant:11:158c1bd0a2f94adf672dabd338b053c191127f8985afa9e69287b9bc3a17aa0d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prediction",
            "seq": 67
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 68,
        "predicates": [
          "prediction"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "prediction:second_route",
        "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
        "controls": [
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:0:8a5f4ff50a5ead465e88e75e146690b7d8b734495f4a65cd5e522758ea0916ec",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:1:962dae8ac5c4417a775e8ab397add9205dc3394185c1e5f751cd872400136a11",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:2:b8d1412d98931c8d0707f2835879de148a311e78f7ef39b47f8b8f3fbd3851af",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:3:9b63125dcfa37b4b777da4e43ce7bb867697eb3927a3aba303b3775b817691ff",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:4:759f4f732d64744d838959158adad199732176cb38edebc30e002a76c889fb5f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:5:3fc1908af17d7706deae40e958df9544252819a4ea7511a2a09db3600c571198",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:6:a8fd403d9e3429e56526f9c879995a951583324c53e218d37a791a3703314fdf",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:7:dd6d95807892e0310e433fb4ba52f7a793dda23c5ee3788ea963a07ecdac05bb",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:8:50d21ff809b31e54f17f3d34a8c6bbc5c44faaab7c913e8b0d8ab919c2836f21",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:9:dcb9464655d775c9fe5139a290eb8328e0fa9b7e317531b6fba5500daf329ea9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:10:91f2b0fe0a68460312a01194e24bf35bd3038319ba74bc13c73bdb4eb391a9d0",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prediction",
            "seq": 67
          },
          {
            "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
            "control_id": "prediction:second_route:mutant:11:158c1bd0a2f94adf672dabd338b053c191127f8985afa9e69287b9bc3a17aa0d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prediction",
            "seq": 67
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 68,
        "predicates": [
          "prediction"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "prior_shift:known",
        "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
        "controls": [
          {
            "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
            "control_id": "prior_shift:known:removal:0:91345ec7a630095c01020b37807725cd399ec0bf0c061b9e272d70659482a751",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prior_shift",
            "seq": 70
          },
          {
            "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
            "control_id": "prior_shift:known:boundary:1:e9d051284e86840b0ae1fca7f5773943cd9678aba20b7c9b18f93729c8617d20",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prior_shift",
            "seq": 70
          },
          {
            "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
            "control_id": "prior_shift:known:mutant:2:293c34c97384f63c970c8f943e5d57ade48cbc7ad5554a4e6ccc67c2b2cc887c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prior_shift",
            "seq": 70
          },
          {
            "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
            "control_id": "prior_shift:known:mutant:3:a6ccb42c954b328854587e308a87554822cd490832efdcb8123a30343517ae96",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prior_shift",
            "seq": 70
          },
          {
            "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
            "control_id": "prior_shift:known:mutant:4:487f0061cbd9cad9f5b24d1837e3f3153c9b19b798d838d7af0e158354f555de",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prior_shift",
            "seq": 70
          },
          {
            "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
            "control_id": "prior_shift:known:mutant:5:c34f4d2f0c465b9b4c9b78683e5fe962808b63db0e8d1792800982fac0b1961b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "prior_shift",
            "seq": 70
          },
          {
            "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
            "control_id": "prior_shift:known:mutant:6:b962c94bc63daafce9d6c4a5897e91549f09a7bd5a51bc46b31a3ce2104a3a65",
            "generated_by": "g6",
            "killed": true,
            "predicate": "prior_shift",
            "seq": 70
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "prior_shift"
        ]
      },
      {
        "author": "Codex (certificate step 2) and Claude Opus 5.5 (certificate v2a builder)",
        "certificate": "",
        "check_id": "sampler_metadata:known",
        "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
        "controls": [
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:removal:0:58687dec0bb38cd8d94b5903af23e647820dfffd33e9320a9f814019320519a5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:1:bed91da9afd86c04edd86a65bcf9524be0d0e02c7b0a0ccaaa98732849ee4b0c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:2:26385e7ec2bf05da6018fd7f3806d8b86b571e0eb0c08703573b7d123a117a9d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:3:4c9e5ad432055f06617705176ab7149fdc74456d1eeab2bc987f6fcbffd62c9e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:4:09e4b5c42ff0ce89ab780cceb4e469c52f449c2af6fb091253bab1c71220cedf",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:5:4cbd64acd8844518aa6db6ad62db637dcec08616dbed500550b072bd4148b6c1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:6:02c9653907b2eed393c284b138243b3604935531f3b997c2a21c15cbab7d87c9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:7:96cb9bac2a230e6fad2f01a0a2ac455fc0669bb1e38d0395b6f503db3518445f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:8:c6aed4dd092538bc92fc0e1206aacb5a2c78eed3632d2ad50b6de4527e9d8e8a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:9:b0a7f9c9c9c864d29aef2a5d631fe84afe3664401c5504c4e9fd9d75c1d02774",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:10:77c9d87b4c9e468a8b456a3e278604d2ddad1dc830cf28fd7a72db8dd2c613f2",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:11:cfb9bebce4ba2a5b505fcdccfa0d8885bb912cd07d55fbd9a2e37e8c2b69ff75",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:boundary:12:9658f54554ff28b5ffcc831ff47e2b1a304d5a7bb1c285e58fa1218eaa043859",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:13:6b145ed349bbb91081dd01b60b2f10d2844d768fed06d124f2cbc4a7099d7efa",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:14:25ae371992666d523840397b85ea5dfb1480c176273bd4a1de4aefb2f021b664",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:15:b46ac5c603aa9286f349a8b0d866f96ea27a653b2a631c3d21360f61f431ee6a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:16:c2d5ea3b6015027f9613b48dfb69df9c52968a364a5418dbce1f4788ba1f6a19",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:17:e7ef713613d2b6555f003abeaa1c2f143ab67516622aff137f60e02b944fbc0b",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:18:787dfcda4b2e589a91da7e330de9e7c0721edc11fac69581fb96003e23aae762",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:19:896e09af5a16e631dbc8cffef47744d4b90cb9bdfc3e35d6acc6ea622d1bcc29",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:20:e1422482daab3cc4eae79dba161c781ff316d11fbc0334c61aaff240dbc1a9a7",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:21:b14c043e5697c6aa1a9a7e8987de43be93fc990904598ed21790137ce263cf72",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:22:dea049f3fc54d1e09fe70cd85b0e03b411b2854d169701972e64ca1986d6d597",
            "generated_by": "g6",
            "killed": true,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:23:72c5c60d70ea8e0814c23848d4616eac3abc8e0819ab0cdea6c200ce1e6ae9d9",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          },
          {
            "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
            "control_id": "sampler_metadata:known:mutant:24:29d7461669fa604debd24f2b98791b56cb6a626976923e3d511f9fc6468854cb",
            "generated_by": "g6",
            "killed": false,
            "predicate": "sampler_metadata",
            "seq": 73
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "sampler_metadata"
        ]
      }
    ],
    "cost_cents": null,
    "decisions": [],
    "digest": "09fc8115dd7e6d29eebd48fc53110d89f41f11ee3655d3c5673da40efdaa9d3c",
    "formal": [],
    "gaps": [
      [
        "predicate:barber_example",
        "not_grounded:barber_example:known:evidence_kind,frozen_after_artifact;not_grounded:barber_example:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:beta",
        "not_grounded:beta:known:evidence_kind,frozen_after_artifact;not_grounded:beta:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:beta_cdf",
        "not_grounded:beta_cdf:known:evidence_kind,frozen_after_artifact;not_grounded:beta_cdf:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:bounds",
        "not_grounded:bounds:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:convergence",
        "not_grounded:convergence:known:evidence_kind,frozen_after_artifact;not_grounded:convergence:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:credible_interval",
        "not_grounded:credible_interval:known:evidence_kind,frozen_after_artifact;not_grounded:credible_interval:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:evidence",
        "not_grounded:evidence:known:evidence_kind,frozen_after_artifact;not_grounded:evidence:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:gamma",
        "not_grounded:gamma:known:evidence_kind,frozen_after_artifact;not_grounded:gamma:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:gamma_cdf",
        "not_grounded:gamma_cdf:known:evidence_kind,frozen_after_artifact;not_grounded:gamma_cdf:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:mh",
        "not_grounded:mh:known:evidence_kind,frozen_after_artifact;not_grounded:mh:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:misfit",
        "not_grounded:misfit:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:moments",
        "not_grounded:moments:known:evidence_kind,frozen_after_artifact;not_grounded:moments:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:normal",
        "not_grounded:normal:known:evidence_kind,frozen_after_artifact;not_grounded:normal:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:numerics",
        "not_grounded:numerics:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:prediction",
        "not_grounded:prediction:known:evidence_kind,frozen_after_artifact;not_grounded:prediction:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:prior_shift",
        "not_grounded:prior_shift:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:sampler_metadata",
        "not_grounded:sampler_metadata:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "gate:context_only:convergence",
        "human_decision_missing"
      ],
      [
        "gate:context_only:credible_interval",
        "human_decision_missing"
      ],
      [
        "gate:context_only:gamma",
        "human_decision_missing"
      ],
      [
        "gate:context_only:gamma_cdf",
        "human_decision_missing"
      ],
      [
        "gate:context_only:mh",
        "human_decision_missing"
      ],
      [
        "gate:context_only:moments",
        "human_decision_missing"
      ]
    ],
    "gates": [
      "context_only:convergence",
      "context_only:credible_interval",
      "context_only:gamma",
      "context_only:gamma_cdf",
      "context_only:mh",
      "context_only:moments"
    ],
    "mission_sha": "14d4fe72555f835214ff13e4d7af04dc6b530707ddbb7ddcea9dd665f51d886f",
    "obligations": [],
    "predicates": [
      {
        "caveats": [],
        "predicate": "barber_example",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "beta",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "beta_cdf",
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
        "predicate": "convergence",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "credible_interval",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "evidence",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "gamma",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "gamma_cdf",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "mh",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "misfit",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "moments",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "normal",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "numerics",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "prediction",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "prior_shift",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "sampler_metadata",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      }
    ],
    "producer": "the ml family build (Codex); the ESS estimator's equation 10 weights and page-8 average (Claude Opus 5.5)",
    "receipts": [
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "barber_example:known",
        "check_sha": "00487e23f4757bf1a127396853ee2bd53d3881cf366f35c1d404da98ed46e960",
        "receipt_id": "barber_example:known:receipt",
        "result": "pass",
        "seq": 27
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "barber_example:second_route",
        "check_sha": "ac5894060f1f9fae60479a44704578571ca8d98cbaf00ea564d58dd8b630272a",
        "receipt_id": "barber_example:second_route:receipt",
        "result": "pass",
        "seq": 27
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "beta:known",
        "check_sha": "c7ec3b86b2809081026697ec269b5058c06ac64fd09b106ab97f5e3440561a46",
        "receipt_id": "beta:known:receipt",
        "result": "pass",
        "seq": 30
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "beta:second_route",
        "check_sha": "4695608df2e7821fb168fe8459fe74ee93caced573aba180e420f209f8708292",
        "receipt_id": "beta:second_route:receipt",
        "result": "pass",
        "seq": 30
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "beta_cdf:known",
        "check_sha": "eef7fd1d43571825eda98dde71130f48f1611f0b243c6850ee710f01aa955a24",
        "receipt_id": "beta_cdf:known:receipt",
        "result": "pass",
        "seq": 33
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "beta_cdf:second_route",
        "check_sha": "a29a0f8e330ee0bcd04bd2add919eb59912b89fad95fbfc382d0ded22d5cca38",
        "receipt_id": "beta_cdf:second_route:receipt",
        "result": "pass",
        "seq": 33
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "bounds:known",
        "check_sha": "d297ccb028701628337171870c31e003a5705bfbc6ce7a0e0272e78369ef9e3f",
        "receipt_id": "bounds:known:receipt",
        "result": "pass",
        "seq": 36
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "convergence:known",
        "check_sha": "28758867387c39b1b9bd894c5fcba5a6fa574ec2ad880ad0b1c05a5ede00a569",
        "receipt_id": "convergence:known:receipt",
        "result": "pass",
        "seq": 39
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "convergence:second_route",
        "check_sha": "adb147468d1db3f62345dc925f0ef80ae098ee12eb89a3b88502c2f932327916",
        "receipt_id": "convergence:second_route:receipt",
        "result": "pass",
        "seq": 39
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "credible_interval:known",
        "check_sha": "e671be6528b58845c03880bcd95d6f6a83bc9e1858c26bfc8909a4e0bc901f28",
        "receipt_id": "credible_interval:known:receipt",
        "result": "pass",
        "seq": 42
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "credible_interval:second_route",
        "check_sha": "1a5557aeb26f89ca659501bbf06c6aa28fea8caae794ca6ab7a9b383afe0cd64",
        "receipt_id": "credible_interval:second_route:receipt",
        "result": "pass",
        "seq": 42
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "evidence:known",
        "check_sha": "ca9725b5d9c9a127bb83489931db29187e69cb5924d0f439a23063c9ac92437d",
        "receipt_id": "evidence:known:receipt",
        "result": "pass",
        "seq": 45
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "evidence:second_route",
        "check_sha": "bca3b3476d8b8ae96681ed19c8961c1c5c9b63b5ae5ef4c2dd2dc1bfb0f853cd",
        "receipt_id": "evidence:second_route:receipt",
        "result": "pass",
        "seq": 45
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "gamma:known",
        "check_sha": "4cc5a2d92ed2389d75fb169e4a4d2528c97732787c05e2b7702456201830ffde",
        "receipt_id": "gamma:known:receipt",
        "result": "pass",
        "seq": 48
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "gamma:second_route",
        "check_sha": "95d7bb4c919440938dfeb422477597579f291e9037e15774c5164e17fd98b6f0",
        "receipt_id": "gamma:second_route:receipt",
        "result": "pass",
        "seq": 48
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "gamma_cdf:known",
        "check_sha": "325897f50f7d47e4a585670f5db460118e3aa5c743a341c6f639e713628929e3",
        "receipt_id": "gamma_cdf:known:receipt",
        "result": "pass",
        "seq": 51
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "gamma_cdf:second_route",
        "check_sha": "88075267253cc1d3579665dd07fc0487bcf60655d9a259a1f262d173eee701be",
        "receipt_id": "gamma_cdf:second_route:receipt",
        "result": "pass",
        "seq": 51
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "mh:known",
        "check_sha": "874b2250fb7d5f27338e4393b620f6618787ef1462742048a45682ad5cf422f1",
        "receipt_id": "mh:known:receipt",
        "result": "pass",
        "seq": 54
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "mh:second_route",
        "check_sha": "e8bd6977a92bf969408c69eba8f876ac34173509af5d15dff4764e9aba455a45",
        "receipt_id": "mh:second_route:receipt",
        "result": "pass",
        "seq": 54
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "misfit:known",
        "check_sha": "2aa99b6b44f8873bd7ba87b511d62a96313e82f550cc4d57ad6482aeab0f4af7",
        "receipt_id": "misfit:known:receipt",
        "result": "pass",
        "seq": 57
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "moments:known",
        "check_sha": "dde8e4c428868943854d55dbb6df24d2720547f92375e044bdd4b203893537f5",
        "receipt_id": "moments:known:receipt",
        "result": "pass",
        "seq": 60
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "moments:second_route",
        "check_sha": "23f5218786abcdc8fa5917d2a21b7ce3ddb6c60c68fdd5e7919dd69fd1fdc207",
        "receipt_id": "moments:second_route:receipt",
        "result": "pass",
        "seq": 60
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "normal:known",
        "check_sha": "bb68dc982f7faae0ebf6d841282f71453af356abf4c75b524720f1156bb79873",
        "receipt_id": "normal:known:receipt",
        "result": "pass",
        "seq": 63
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "normal:second_route",
        "check_sha": "da1fc6a6f74ad507224af733e7a441193582779238e6ee553905d79805e9fee0",
        "receipt_id": "normal:second_route:receipt",
        "result": "pass",
        "seq": 63
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "numerics:known",
        "check_sha": "99f6e20db59b15a24ce3b7a181b17a6dc7937e4fdbf4ee00f64dddc85846ba6c",
        "receipt_id": "numerics:known:receipt",
        "result": "pass",
        "seq": 66
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "prediction:known",
        "check_sha": "f26599b845d37193f6bfba6e4252774cdb2484506d4a8511f7b8204474d254d9",
        "receipt_id": "prediction:known:receipt",
        "result": "pass",
        "seq": 69
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "prediction:second_route",
        "check_sha": "a2d2af84a7552e4d4bb90ac9f84cc426ecb93aa0fb6c55c51f2d1b67fdbf84b8",
        "receipt_id": "prediction:second_route:receipt",
        "result": "pass",
        "seq": 69
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "prior_shift:known",
        "check_sha": "9991ec7db41b827ffa4cec250c9e8e13af72a06e05e36866a40ffa88d09cc30e",
        "receipt_id": "prior_shift:known:receipt",
        "result": "pass",
        "seq": 72
      },
      {
        "artifact_sha": "9662e8580d98df84b5576d09c6730cff245c9e7ce2bd81b79765b6e90322445b",
        "check_id": "sampler_metadata:known",
        "check_sha": "b9d56fa6e1c4d8c82869a93ec864d3914223d250ec5c105333792c3e52885b6d",
        "receipt_id": "sampler_metadata:known:receipt",
        "result": "pass",
        "seq": 75
      }
    ],
    "rerun": [],
    "schema": "csir_certificate.v2",
    "solvability": null,
    "standard_sha": "ddbd8bca263d4dcca7790aca5c840c0826dccb1fe2f0fae45d4c3af4c7d7c190",
    "state": "qualified-draft",
    "unresolved": [],
    "violations": []
  },
  "not_checked": [
    "Issuer state qualified-draft: these checks were frozen after the code they check existed (a retrofit), so by the issuer's freeze rule they can reach qualified-draft at most. A named gap holds it at qualified-draft at most: the independent reader attested that a clause supports its rule only by its context (read by context only: convergence, credible_interval, gamma, gamma_cdf, mh, moments). A second route and invariants check these rules, and no value their source prints, by the independent reader's attestation (property-checked, no printed value: beta_cdf, convergence, evidence, gamma_cdf, mh, prediction).",
    "Each printed case quotes its source with its inputs and values in one passage: beta from Bolstad Example 28 (Archie's posterior), gamma from Example 17 (Aretha's), normal from Example 29 (Andrea's posterior mean, through her prior's standard deviation and the sample mean; its printed standard deviation is lost to the conversion) and barber_example from Barber 9.1.31. Bolstad's Example 14 and 20 posteriors and Table 10.2's moments are printed away from their data, so they stay as known cases the case author transcribed (printed: false), not machine-quoted ones.",
    "evidence is property-checked: Barber Example 12.2 prints the fair-coin evidences 0.0079 and 9.4 x 10^-21, but states their Beta(50,50) prior some 3,300 characters before them in the held file, beyond one quote, so no printed value can be quoted with its inputs; both stay as transcribed known cases. Evidence cases and generated inputs cover the beta-binomial model only; gamma-Poisson and normal evidence and Bayes factors remain outside this certificate. The posterior's moments and its median and equal-tailed interval are their own rules, moments (on exact.summary) and credible_interval (on exact.quantile): Bolstad Table 8.2's printed means, standard deviations and medians, and transcribed values of the second route for the gamma and normal posteriors and the interval's ends. evidence is checked on its beta-binomial form only.",
    "Property-checked, because their sources print no value G6's functions can be run on: beta_cdf and gamma_cdf (DLMF 8.17 and 8.9, held as page bytes, state the functions, their fractions and their identities, not values; the series, the continued fractions and the switch between them are compared with SciPy on generated and boundary inputs; Barber's printed 0.9673 checks beta_cdf's function under barber_example), mh (Barber prints the algorithm, not a run: draws are compared with an independently written route using the same seeded standard-library random stream), convergence (the paper, held as PDF bytes, states the thresholds and the S log10(S) bound; no computed R-hat or ESS is compared with a printed value: rank and folded R-hat and bulk and tail ESS are compared with an independent route; lag autocovariances use the 1/N normalisation, which equation 10 does not fix; tail ESS above 400 is G6's stricter extension) and prediction (the normal posterior mixture only, not beta-binomial or gamma-Poisson replication, alternate statistics or calibration). Their known cases are identities and the case author's arithmetic, none printed by the source.",
    "Each guard fires at its threshold, holds just inside it and fires on its recall set; G6's removal of it breaks its firing case, and a seeded change of its threshold or of a comparison at it is caught. What else its code does rests on the independent reader's word (effect_only). Their thresholds are G6's own. numerics checks the bisection bound of g6.core.special only (MAX_BISECTIONS); the 10,000-term bound of the series and fractions and the 128 bracket doublings are not reached by any case. bounds checks the observations' limits, not the typed input's ranges (the caller rule inputs). prior_shift checks the shift rule G6's prior-sensitivity reply applies (exact.prior_shift), not the reply's card.",
    "PyMC's execute/child_main path requires an action-gated compiler and starts a further process; the certificate sandbox forbids further processes. PyMC sampling, divergences as PyMC reports them and optional-library compilation are not checked here.",
    "Public request validation, dataset adaptation, large workloads, deadline enforcement, all quantile tails and accuracy over the entire continuous parameter space are not established by these finite cases."
  ],
  "observations": {
    "barber_example": {
      "invariants": true,
      "known": [
        {
          "actual": "0.9673",
          "expected": "0.9673",
          "passed": true,
          "precision": 4
        },
        {
          "actual": "0.57982500",
          "expected": "0.57982500",
          "passed": true,
          "precision": 8
        },
        {
          "actual": "0.82723094",
          "expected": "0.82723094",
          "passed": true,
          "precision": 8
        },
        {
          "actual": "0.84540922",
          "expected": "0.84540922",
          "passed": true,
          "precision": 8
        },
        {
          "actual": "0.79058362",
          "expected": "0.79058362",
          "passed": true,
          "precision": 8
        }
      ],
      "second_route": [
        {
          "actual": "0.9673",
          "expected": "0.9673",
          "passed": true,
          "precision": 4
        },
        {
          "actual": "0.57982500",
          "expected": "0.57982500",
          "passed": true,
          "precision": 8
        },
        {
          "actual": "0.82723094",
          "expected": "0.82723094",
          "passed": true,
          "precision": 8
        },
        {
          "actual": "0.84540922",
          "expected": "0.84540922",
          "passed": true,
          "precision": 8
        },
        {
          "actual": "0.79058362",
          "expected": "0.79058362",
          "passed": true,
          "precision": 8
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.5708822",
          "expected": "0.5708822",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0295651",
          "expected": "0.0295651",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        }
      ]
    },
    "beta": {
      "invariants": true,
      "known": [
        {
          "actual": {
            "alpha": "39.4",
            "beta": "84.6"
          },
          "expected": {
            "alpha": "39.4",
            "beta": "84.6"
          },
          "passed": true,
          "precision": 1
        },
        {
          "actual": {
            "alpha": "30.8",
            "beta": "93.2"
          },
          "expected": {
            "alpha": "30.8",
            "beta": "93.2"
          },
          "passed": true,
          "precision": 1
        },
        {
          "actual": {
            "alpha": "27",
            "beta": "75"
          },
          "expected": {
            "alpha": "27",
            "beta": "75"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "alpha": "17.500000",
            "beta": "28.000000"
          },
          "expected": {
            "alpha": "17.500000",
            "beta": "28.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "alpha": "4.000000",
            "beta": "3.000000"
          },
          "expected": {
            "alpha": "4.000000",
            "beta": "3.000000"
          },
          "passed": true,
          "precision": 6
        }
      ],
      "second_route": [
        {
          "actual": {
            "alpha": "39.4",
            "beta": "84.6"
          },
          "expected": {
            "alpha": "39.4",
            "beta": "84.6"
          },
          "passed": true,
          "precision": 1
        },
        {
          "actual": {
            "alpha": "30.8",
            "beta": "93.2"
          },
          "expected": {
            "alpha": "30.8",
            "beta": "93.2"
          },
          "passed": true,
          "precision": 1
        },
        {
          "actual": {
            "alpha": "27",
            "beta": "75"
          },
          "expected": {
            "alpha": "27",
            "beta": "75"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "alpha": "17.500000",
            "beta": "28.000000"
          },
          "expected": {
            "alpha": "17.500000",
            "beta": "28.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "alpha": "4.000000",
            "beta": "3.000000"
          },
          "expected": {
            "alpha": "4.000000",
            "beta": "3.000000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "alpha": "10029.0000000",
            "beta": "32.0000000"
          },
          "expected": {
            "alpha": "10029.0000000",
            "beta": "32.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "45.0100000",
            "beta": "25.0100000"
          },
          "expected": {
            "alpha": "45.0100000",
            "beta": "25.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "10001.0000000",
            "beta": "3.0100000"
          },
          "expected": {
            "alpha": "10001.0000000",
            "beta": "3.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "10003.0000000",
            "beta": "10002.0000000"
          },
          "expected": {
            "alpha": "10003.0000000",
            "beta": "10002.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "10004.0000000",
            "beta": "4.0000000"
          },
          "expected": {
            "alpha": "10004.0000000",
            "beta": "4.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "4.0000000",
            "beta": "6.0100000"
          },
          "expected": {
            "alpha": "4.0000000",
            "beta": "6.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "32.0000000",
            "beta": "10029.0000000"
          },
          "expected": {
            "alpha": "32.0000000",
            "beta": "10029.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "2.0000000",
            "beta": "1.0000000"
          },
          "expected": {
            "alpha": "2.0000000",
            "beta": "1.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "21197.0100000",
            "beta": "28804.0000000"
          },
          "expected": {
            "alpha": "21197.0100000",
            "beta": "28804.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "51082.0100000",
            "beta": "38918.0000000"
          },
          "expected": {
            "alpha": "51082.0100000",
            "beta": "38918.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "14.0100000",
            "beta": "16.0100000"
          },
          "expected": {
            "alpha": "14.0100000",
            "beta": "16.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "18.0100000",
            "beta": "10042.0000000"
          },
          "expected": {
            "alpha": "18.0100000",
            "beta": "10042.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "0.0100000",
            "beta": "8.0000000"
          },
          "expected": {
            "alpha": "0.0100000",
            "beta": "8.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "12237.0000000",
            "beta": "7763.0100000"
          },
          "expected": {
            "alpha": "12237.0000000",
            "beta": "7763.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "38846.0100000",
            "beta": "51154.0000000"
          },
          "expected": {
            "alpha": "38846.0100000",
            "beta": "51154.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "4.0000000",
            "beta": "3.0100000"
          },
          "expected": {
            "alpha": "4.0000000",
            "beta": "3.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "10844.0000000",
            "beta": "19156.0000000"
          },
          "expected": {
            "alpha": "10844.0000000",
            "beta": "19156.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "1.0100000",
            "beta": "4.0000000"
          },
          "expected": {
            "alpha": "1.0100000",
            "beta": "4.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "10049.0000000",
            "beta": "10061.0000000"
          },
          "expected": {
            "alpha": "10049.0000000",
            "beta": "10061.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "57.0000000",
            "beta": "45.0000000"
          },
          "expected": {
            "alpha": "57.0000000",
            "beta": "45.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "27857.0000000",
            "beta": "42143.0000000"
          },
          "expected": {
            "alpha": "27857.0000000",
            "beta": "42143.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "8.0000000",
            "beta": "10004.0000000"
          },
          "expected": {
            "alpha": "8.0000000",
            "beta": "10004.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "10001.0000000",
            "beta": "10004.0000000"
          },
          "expected": {
            "alpha": "10001.0000000",
            "beta": "10004.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "alpha": "5.0100000",
            "beta": "10003.0000000"
          },
          "expected": {
            "alpha": "5.0100000",
            "beta": "10003.0000000"
          },
          "passed": true,
          "precision": 7
        }
      ]
    },
    "beta_cdf": {
      "invariants": true,
      "known": [
        {
          "actual": "0.5",
          "expected": "0.5",
          "passed": true,
          "precision": 1
        }
      ],
      "second_route": [
        {
          "actual": "0.5",
          "expected": "0.5",
          "passed": true,
          "precision": 1
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.5000000",
          "expected": "0.5000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.1011929",
          "expected": "0.1011929",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.5708822",
          "expected": "0.5708822",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0295651",
          "expected": "0.0295651",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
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
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "convergence": {
      "invariants": true,
      "known": [
        {
          "actual": {
            "bulk_ess_above": "400.00",
            "rhat_below": "1.01",
            "tail_ess_above": "400.00"
          },
          "expected": {
            "bulk_ess_above": "400.00",
            "rhat_below": "1.01",
            "tail_ess_above": "400.00"
          },
          "passed": true,
          "precision": 2
        },
        {
          "actual": {
            "bulk_ess": "45.1323",
            "rhat": "1.0534",
            "tail_ess": "58.5190"
          },
          "expected": {
            "bulk_ess": "45.1323",
            "rhat": "1.0534",
            "tail_ess": "58.5190"
          },
          "passed": true,
          "precision": 4
        },
        {
          "actual": {
            "bulk_ess": "152.2472",
            "rhat": "1.0230",
            "tail_ess": "136.2712"
          },
          "expected": {
            "bulk_ess": "152.2472",
            "rhat": "1.0230",
            "tail_ess": "136.2712"
          },
          "passed": true,
          "precision": 4
        }
      ],
      "second_route": [
        {
          "actual": {
            "bulk_ess_above": "400.00",
            "rhat_below": "1.01",
            "tail_ess_above": "400.00"
          },
          "expected": {
            "bulk_ess_above": "400.00",
            "rhat_below": "1.01",
            "tail_ess_above": "400.00"
          },
          "passed": true,
          "precision": 2
        },
        {
          "actual": {
            "bulk_ess": "45.1323",
            "rhat": "1.0534",
            "tail_ess": "58.5190"
          },
          "expected": {
            "bulk_ess": "45.1323",
            "rhat": "1.0534",
            "tail_ess": "58.5190"
          },
          "passed": true,
          "precision": 4
        },
        {
          "actual": {
            "bulk_ess": "152.2472",
            "rhat": "1.0230",
            "tail_ess": "136.2712"
          },
          "expected": {
            "bulk_ess": "152.2472",
            "rhat": "1.0230",
            "tail_ess": "136.2712"
          },
          "passed": true,
          "precision": 4
        },
        {
          "actual": {
            "bulk_ess": "0.0000000",
            "rhat": "-1.0000000",
            "tail_ess": "0.0000000"
          },
          "expected": {
            "bulk_ess": "0.0000000",
            "rhat": "-1.0000000",
            "tail_ess": "0.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "3.2708639",
            "rhat": "1.8221333",
            "tail_ess": "19.2659197"
          },
          "expected": {
            "bulk_ess": "3.2708639",
            "rhat": "1.8221333",
            "tail_ess": "19.2659197"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "270.2957567",
            "rhat": "0.9955614",
            "tail_ess": "231.9362805"
          },
          "expected": {
            "bulk_ess": "270.2957567",
            "rhat": "0.9955614",
            "tail_ess": "231.9362805"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "8.0044892",
            "rhat": "1.5010088",
            "tail_ess": "96.6101695"
          },
          "expected": {
            "bulk_ess": "8.0044892",
            "rhat": "1.5010088",
            "tail_ess": "96.6101695"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "48.1647993",
            "rhat": "1.0618169",
            "tail_ess": "48.1647993"
          },
          "expected": {
            "bulk_ess": "48.1647993",
            "rhat": "1.0618169",
            "tail_ess": "48.1647993"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "11.1051238",
            "rhat": "1.3037138",
            "tail_ess": "48.1647993"
          },
          "expected": {
            "bulk_ess": "11.1051238",
            "rhat": "1.3037138",
            "tail_ess": "48.1647993"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "134.8740846",
            "rhat": "0.9922786",
            "tail_ess": "176.3555556"
          },
          "expected": {
            "bulk_ess": "134.8740846",
            "rhat": "0.9922786",
            "tail_ess": "176.3555556"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "6.5448000",
            "rhat": "1.8211418",
            "tail_ess": "13.7142857"
          },
          "expected": {
            "bulk_ess": "6.5448000",
            "rhat": "1.8211418",
            "tail_ess": "13.7142857"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "247.9808133",
            "rhat": "1.0090902",
            "tail_ess": "319.3834726"
          },
          "expected": {
            "bulk_ess": "247.9808133",
            "rhat": "1.0090902",
            "tail_ess": "319.3834726"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "7.1810352",
            "rhat": "1.5661073",
            "tail_ess": "79.5092025"
          },
          "expected": {
            "bulk_ess": "7.1810352",
            "rhat": "1.5661073",
            "tail_ess": "79.5092025"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "262.4936916",
            "rhat": "1.0045098",
            "tail_ess": "282.3083004"
          },
          "expected": {
            "bulk_ess": "262.4936916",
            "rhat": "1.0045098",
            "tail_ess": "282.3083004"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "6.6592179",
            "rhat": "1.7859458",
            "tail_ess": "13.7142857"
          },
          "expected": {
            "bulk_ess": "6.6592179",
            "rhat": "1.7859458",
            "tail_ess": "13.7142857"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "18.9800666",
            "rhat": "1.1477238",
            "tail_ess": "48.1647993"
          },
          "expected": {
            "bulk_ess": "18.9800666",
            "rhat": "1.1477238",
            "tail_ess": "48.1647993"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "6.8208246",
            "rhat": "1.7413476",
            "tail_ess": "13.7142857"
          },
          "expected": {
            "bulk_ess": "6.8208246",
            "rhat": "1.7413476",
            "tail_ess": "13.7142857"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "48.1647993",
            "rhat": "0.9984832",
            "tail_ess": "48.1647993"
          },
          "expected": {
            "bulk_ess": "48.1647993",
            "rhat": "0.9984832",
            "tail_ess": "48.1647993"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "6.7895557",
            "rhat": "1.7495544",
            "tail_ess": "13.7142857"
          },
          "expected": {
            "bulk_ess": "6.7895557",
            "rhat": "1.7495544",
            "tail_ess": "13.7142857"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "12.8310947",
            "rhat": "1.2463804",
            "tail_ess": "13.7142857"
          },
          "expected": {
            "bulk_ess": "12.8310947",
            "rhat": "1.2463804",
            "tail_ess": "13.7142857"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "6.2787457",
            "rhat": "1.9176942",
            "tail_ess": "13.7142857"
          },
          "expected": {
            "bulk_ess": "6.2787457",
            "rhat": "1.9176942",
            "tail_ess": "13.7142857"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "214.1193912",
            "rhat": "1.0032711",
            "tail_ess": "290.8010341"
          },
          "expected": {
            "bulk_ess": "214.1193912",
            "rhat": "1.0032711",
            "tail_ess": "290.8010341"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "9.0513228",
            "rhat": "1.4214191",
            "tail_ess": "13.7142857"
          },
          "expected": {
            "bulk_ess": "9.0513228",
            "rhat": "1.4214191",
            "tail_ess": "13.7142857"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "179.8507370",
            "rhat": "1.0200900",
            "tail_ess": "125.1446497"
          },
          "expected": {
            "bulk_ess": "179.8507370",
            "rhat": "1.0200900",
            "tail_ess": "125.1446497"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "7.2137107",
            "rhat": "1.5449507",
            "tail_ess": "51.4925714"
          },
          "expected": {
            "bulk_ess": "7.2137107",
            "rhat": "1.5449507",
            "tail_ess": "51.4925714"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "48.1647993",
            "rhat": "1.0284234",
            "tail_ess": "48.1647993"
          },
          "expected": {
            "bulk_ess": "48.1647993",
            "rhat": "1.0284234",
            "tail_ess": "48.1647993"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "6.5504436",
            "rhat": "1.8193272",
            "tail_ess": "13.7142857"
          },
          "expected": {
            "bulk_ess": "6.5504436",
            "rhat": "1.8193272",
            "tail_ess": "13.7142857"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "159.0843140",
            "rhat": "1.0222870",
            "tail_ess": "133.8029224"
          },
          "expected": {
            "bulk_ess": "159.0843140",
            "rhat": "1.0222870",
            "tail_ess": "133.8029224"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "bulk_ess": "7.2447205",
            "rhat": "1.5855897",
            "tail_ess": "64.2379182"
          },
          "expected": {
            "bulk_ess": "7.2447205",
            "rhat": "1.5855897",
            "tail_ess": "64.2379182"
          },
          "passed": true,
          "precision": 7
        }
      ]
    },
    "credible_interval": {
      "invariants": true,
      "known": [
        {
          "actual": "0.247",
          "expected": "0.247",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.263",
          "expected": "0.263",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "2.224146",
          "expected": "2.224146",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "5.595429",
          "expected": "5.595429",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.176686",
          "expected": "0.176686",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "4.762003",
          "expected": "4.762003",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "7.072571",
          "expected": "7.072571",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.327772",
          "expected": "0.327772",
          "passed": true,
          "precision": 6
        }
      ],
      "second_route": [
        {
          "actual": "0.247",
          "expected": "0.247",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.263",
          "expected": "0.263",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "2.224146",
          "expected": "2.224146",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "5.595429",
          "expected": "5.595429",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.176686",
          "expected": "0.176686",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "4.762003",
          "expected": "4.762003",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "7.072571",
          "expected": "7.072571",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.327772",
          "expected": "0.327772",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "-131425.0400360",
          "expected": "-131425.0400360",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9946761",
          "expected": "0.9946761",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "26.2097687",
          "expected": "26.2097687",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "775030.4355220",
          "expected": "775030.4355220",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.4136275",
          "expected": "0.4136275",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0182914",
          "expected": "0.0182914",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "258171.0464790",
          "expected": "258171.0464790",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "929328.9599640",
          "expected": "929328.9599640",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "-891679.5017960",
          "expected": "-891679.5017960",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0002275",
          "expected": "0.0002275",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9626143",
          "expected": "0.9626143",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "266462.0000000",
          "expected": "266462.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9906998",
          "expected": "0.9906998",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "-513876.0000000",
          "expected": "-513876.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "-930552.0000000",
          "expected": "-930552.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "535899.0000000",
          "expected": "535899.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "-804732.1881397",
          "expected": "-804732.1881397",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0266674",
          "expected": "0.0266674",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.8510052",
          "expected": "0.8510052",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0006242",
          "expected": "0.0006242",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "696330.9205960",
          "expected": "696330.9205960",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "-229356.0000000",
          "expected": "-229356.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "3.0705794",
          "expected": "3.0705794",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "17.7931701",
          "expected": "17.7931701",
          "passed": true,
          "precision": 7
        }
      ]
    },
    "evidence": {
      "invariants": true,
      "known": [
        {
          "actual": "0.0079",
          "expected": "0.0079",
          "passed": true,
          "precision": 4
        },
        {
          "actual": "0.0000000000000000000094",
          "expected": "0.0000000000000000000094",
          "passed": true,
          "precision": 22
        },
        {
          "actual": "0.0027972028",
          "expected": "0.0027972028",
          "passed": true,
          "precision": 10
        },
        {
          "actual": "0.0625000000",
          "expected": "0.0625000000",
          "passed": true,
          "precision": 10
        }
      ],
      "second_route": [
        {
          "actual": "0.0079",
          "expected": "0.0079",
          "passed": true,
          "precision": 4
        },
        {
          "actual": "0.0000000000000000000094",
          "expected": "0.0000000000000000000094",
          "passed": true,
          "precision": 22
        },
        {
          "actual": "0.0027972028",
          "expected": "0.0027972028",
          "passed": true,
          "precision": 10
        },
        {
          "actual": "0.0625000000",
          "expected": "0.0625000000",
          "passed": true,
          "precision": 10
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0312469",
          "expected": "0.0312469",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000197",
          "expected": "0.0000197",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.5000000",
          "expected": "0.5000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9744780",
          "expected": "0.9744780",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0001651",
          "expected": "0.0001651",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0024486",
          "expected": "0.0024486",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0312531",
          "expected": "0.0312531",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        }
      ]
    },
    "gamma": {
      "invariants": true,
      "known": [
        {
          "actual": {
            "rate": "8",
            "shape": "27"
          },
          "expected": {
            "rate": "8",
            "shape": "27"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "3.375",
          "expected": "3.375",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "3.333",
          "expected": "3.333",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.6495",
          "expected": "0.6495",
          "passed": true,
          "precision": 4
        },
        {
          "actual": {
            "rate": "10.500000",
            "shape": "32.250000"
          },
          "expected": {
            "rate": "10.500000",
            "shape": "32.250000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "rate": "6.000000",
            "shape": "8.500000"
          },
          "expected": {
            "rate": "6.000000",
            "shape": "8.500000"
          },
          "passed": true,
          "precision": 6
        }
      ],
      "second_route": [
        {
          "actual": {
            "rate": "8",
            "shape": "27"
          },
          "expected": {
            "rate": "8",
            "shape": "27"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "3.375",
          "expected": "3.375",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "3.333",
          "expected": "3.333",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.6495",
          "expected": "0.6495",
          "passed": true,
          "precision": 4
        },
        {
          "actual": {
            "rate": "10.500000",
            "shape": "32.250000"
          },
          "expected": {
            "rate": "10.500000",
            "shape": "32.250000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "rate": "6.000000",
            "shape": "8.500000"
          },
          "expected": {
            "rate": "6.000000",
            "shape": "8.500000"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "rate": "6.0000000",
            "shape": "10293.0000000"
          },
          "expected": {
            "rate": "6.0000000",
            "shape": "10293.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10011.0000000",
            "shape": "10497.0000000"
          },
          "expected": {
            "rate": "10011.0000000",
            "shape": "10497.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10007.0000000",
            "shape": "10245.0000000"
          },
          "expected": {
            "rate": "10007.0000000",
            "shape": "10245.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10011.0000000",
            "shape": "10497.0000000"
          },
          "expected": {
            "rate": "10011.0000000",
            "shape": "10497.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10010.0000000",
            "shape": "448.0000000"
          },
          "expected": {
            "rate": "10010.0000000",
            "shape": "448.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "2.0000000",
            "shape": "10061.0000000"
          },
          "expected": {
            "rate": "2.0000000",
            "shape": "10061.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10001.0000000",
            "shape": "52.0000000"
          },
          "expected": {
            "rate": "10001.0000000",
            "shape": "52.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "9.0100000",
            "shape": "279.0100000"
          },
          "expected": {
            "rate": "9.0100000",
            "shape": "279.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10009.0000000",
            "shape": "10414.0000000"
          },
          "expected": {
            "rate": "10009.0000000",
            "shape": "10414.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10.0100000",
            "shape": "454.0000000"
          },
          "expected": {
            "rate": "10.0100000",
            "shape": "454.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "12.0000000",
            "shape": "535.0000000"
          },
          "expected": {
            "rate": "12.0000000",
            "shape": "535.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10011.0000000",
            "shape": "10533.0000000"
          },
          "expected": {
            "rate": "10011.0000000",
            "shape": "10533.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "3.0000000",
            "shape": "147.0100000"
          },
          "expected": {
            "rate": "3.0000000",
            "shape": "147.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10001.0000000",
            "shape": "17.0100000"
          },
          "expected": {
            "rate": "10001.0000000",
            "shape": "17.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10004.0000000",
            "shape": "222.0100000"
          },
          "expected": {
            "rate": "10004.0000000",
            "shape": "222.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "11.0100000",
            "shape": "10502.0000000"
          },
          "expected": {
            "rate": "11.0100000",
            "shape": "10502.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "7.0100000",
            "shape": "308.0100000"
          },
          "expected": {
            "rate": "7.0100000",
            "shape": "308.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "4.0100000",
            "shape": "281.0100000"
          },
          "expected": {
            "rate": "4.0100000",
            "shape": "281.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "3.0100000",
            "shape": "88.0100000"
          },
          "expected": {
            "rate": "3.0100000",
            "shape": "88.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "2.0000000",
            "shape": "11.0100000"
          },
          "expected": {
            "rate": "2.0000000",
            "shape": "11.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10008.0000000",
            "shape": "10397.0000000"
          },
          "expected": {
            "rate": "10008.0000000",
            "shape": "10397.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "8.0100000",
            "shape": "10344.0000000"
          },
          "expected": {
            "rate": "8.0100000",
            "shape": "10344.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10006.0000000",
            "shape": "10293.0000000"
          },
          "expected": {
            "rate": "10006.0000000",
            "shape": "10293.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "rate": "10009.0000000",
            "shape": "10395.0000000"
          },
          "expected": {
            "rate": "10009.0000000",
            "shape": "10395.0000000"
          },
          "passed": true,
          "precision": 7
        }
      ]
    },
    "gamma_cdf": {
      "invariants": true,
      "known": [
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0.8646647",
          "expected": "0.8646647",
          "passed": true,
          "precision": 7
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
          "actual": "0.8646647",
          "expected": "0.8646647",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.6992917",
          "expected": "0.6992917",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.5053189",
          "expected": "0.5053189",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.5053189",
          "expected": "0.5053189",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.7252402",
          "expected": "0.7252402",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.4531944",
          "expected": "0.4531944",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9999264",
          "expected": "0.9999264",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9851643",
          "expected": "0.9851643",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9776532",
          "expected": "0.9776532",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.4454536",
          "expected": "0.4454536",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9546018",
          "expected": "0.9546018",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0013147",
          "expected": "0.0013147",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9978204",
          "expected": "0.9978204",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.8646647",
          "expected": "0.8646647",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.8646647",
          "expected": "0.8646647",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        }
      ]
    },
    "mh": {
      "invariants": true,
      "known": [
        {
          "actual": [
            "1",
            "1"
          ],
          "expected": [
            "1",
            "1"
          ],
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "acceptance": [
              "1.000000",
              "1.000000"
            ],
            "draws": [
              [
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000"
              ],
              [
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.000000",
              "1.000000"
            ],
            "draws": [
              [
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000"
              ],
              [
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000"
              ]
            ]
          },
          "passed": true,
          "precision": 6
        }
      ],
      "second_route": [
        {
          "actual": [
            "1",
            "1"
          ],
          "expected": [
            "1",
            "1"
          ],
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "acceptance": [
              "1.000000",
              "1.000000"
            ],
            "draws": [
              [
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000"
              ],
              [
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.000000",
              "1.000000"
            ],
            "draws": [
              [
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000",
                "0.250000"
              ],
              [
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000",
                "0.750000"
              ]
            ]
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "acceptance": [
              "0.8750000",
              "0.8750000"
            ],
            "draws": [
              [
                "3.1268610",
                "3.0421736",
                "3.5958267",
                "3.8616163",
                "3.8616163",
                "5.6532255",
                "4.6483085",
                "4.4504916"
              ],
              [
                "2.3215217",
                "1.5012974",
                "1.9988332",
                "1.9988332",
                "1.2723250",
                "1.5867215",
                "-0.2856141",
                "-1.3703236"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.8750000",
              "0.8750000"
            ],
            "draws": [
              [
                "3.1268610",
                "3.0421736",
                "3.5958267",
                "3.8616163",
                "3.8616163",
                "5.6532255",
                "4.6483085",
                "4.4504916"
              ],
              [
                "2.3215217",
                "1.5012974",
                "1.9988332",
                "1.9988332",
                "1.2723250",
                "1.5867215",
                "-0.2856141",
                "-1.3703236"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443"
              ],
              [
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443",
                "1.3478443"
              ],
              [
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557",
                "4.6521557"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.6250000",
              "0.2500000"
            ],
            "draws": [
              [
                "0.2255801",
                "0.5744909",
                "0.4444468",
                "0.4444468",
                "0.2516598",
                "0.2516598",
                "0.2516598",
                "0.3709532"
              ],
              [
                "0.5861038",
                "0.5861038",
                "0.5861038",
                "0.5861038",
                "0.5861038",
                "0.5861038",
                "0.5984435",
                "0.5984435"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.6250000",
              "0.2500000"
            ],
            "draws": [
              [
                "0.2255801",
                "0.5744909",
                "0.4444468",
                "0.4444468",
                "0.2516598",
                "0.2516598",
                "0.2516598",
                "0.3709532"
              ],
              [
                "0.5861038",
                "0.5861038",
                "0.5861038",
                "0.5861038",
                "0.5861038",
                "0.5861038",
                "0.5984435",
                "0.5984435"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557"
              ],
              [
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557",
                "-1.6521557"
              ],
              [
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557",
                "1.6521557"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.8750000",
              "0.7500000"
            ],
            "draws": [
              [
                "0.5655191",
                "0.6052205",
                "0.5086587",
                "0.4534841",
                "0.4856141",
                "0.5826598",
                "0.5826598",
                "0.5524130"
              ],
              [
                "0.5081552",
                "0.5261934",
                "0.6440011",
                "0.6440192",
                "0.6496404",
                "0.6496404",
                "0.6496404",
                "0.6144778"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.8750000",
              "0.7500000"
            ],
            "draws": [
              [
                "0.5655191",
                "0.6052205",
                "0.5086587",
                "0.4534841",
                "0.4856141",
                "0.5826598",
                "0.5826598",
                "0.5524130"
              ],
              [
                "0.5081552",
                "0.5261934",
                "0.6440011",
                "0.6440192",
                "0.6496404",
                "0.6496404",
                "0.6496404",
                "0.6144778"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.3750000",
              "0.6250000"
            ],
            "draws": [
              [
                "2.7164951",
                "5.1829716",
                "5.1829716",
                "5.1829716",
                "0.9753141",
                "0.9753141",
                "0.9753141",
                "-1.1238693"
              ],
              [
                "2.9058500",
                "-1.2505671",
                "-1.2505671",
                "1.6292049",
                "1.6292049",
                "2.8041264",
                "1.1213627",
                "5.1100489"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.3750000",
              "0.6250000"
            ],
            "draws": [
              [
                "2.7164951",
                "5.1829716",
                "5.1829716",
                "5.1829716",
                "0.9753141",
                "0.9753141",
                "0.9753141",
                "-1.1238693"
              ],
              [
                "2.9058500",
                "-1.2505671",
                "-1.2505671",
                "1.6292049",
                "1.6292049",
                "2.8041264",
                "1.1213627",
                "5.1100489"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.5000000",
              "0.6250000"
            ],
            "draws": [
              [
                "-6.7226564",
                "-6.7226564",
                "-0.8933693",
                "-0.8933693",
                "-5.7988525",
                "-6.7358167",
                "-6.8728771",
                "-6.8728771"
              ],
              [
                "-3.7396448",
                "-3.9119292",
                "-3.9119292",
                "-0.0942328",
                "1.7682363",
                "1.7682363",
                "1.7682363",
                "2.7430853"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.5000000",
              "0.6250000"
            ],
            "draws": [
              [
                "-6.7226564",
                "-6.7226564",
                "-0.8933693",
                "-0.8933693",
                "-5.7988525",
                "-6.7358167",
                "-6.8728771",
                "-6.8728771"
              ],
              [
                "-3.7396448",
                "-3.9119292",
                "-3.9119292",
                "-0.0942328",
                "1.7682363",
                "1.7682363",
                "1.7682363",
                "2.7430853"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.3750000",
              "0.2500000"
            ],
            "draws": [
              [
                "0.5910469",
                "0.4560617",
                "0.2975389",
                "0.2975389",
                "0.2975389",
                "0.0453284",
                "0.0453284",
                "0.0453284"
              ],
              [
                "0.4379240",
                "0.2748956",
                "0.2748956",
                "0.0987972",
                "0.0987972",
                "0.0987972",
                "0.0987972",
                "0.0987972"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.3750000",
              "0.2500000"
            ],
            "draws": [
              [
                "0.5910469",
                "0.4560617",
                "0.2975389",
                "0.2975389",
                "0.2975389",
                "0.0453284",
                "0.0453284",
                "0.0453284"
              ],
              [
                "0.4379240",
                "0.2748956",
                "0.2748956",
                "0.0987972",
                "0.0987972",
                "0.0987972",
                "0.0987972",
                "0.0987972"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.3750000",
              "0.3750000"
            ],
            "draws": [
              [
                "0.9235949",
                "0.9235949",
                "0.9235949",
                "0.6605155",
                "0.5582783",
                "0.5127875",
                "0.5127875",
                "0.5127875"
              ],
              [
                "0.4041677",
                "0.4041677",
                "0.4792707",
                "0.4792707",
                "0.4792707",
                "0.6062302",
                "0.3706003",
                "0.3706003"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.3750000",
              "0.3750000"
            ],
            "draws": [
              [
                "0.9235949",
                "0.9235949",
                "0.9235949",
                "0.6605155",
                "0.5582783",
                "0.5127875",
                "0.5127875",
                "0.5127875"
              ],
              [
                "0.4041677",
                "0.4041677",
                "0.4792707",
                "0.4792707",
                "0.4792707",
                "0.6062302",
                "0.3706003",
                "0.3706003"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017"
              ],
              [
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017",
                "0.4468017"
              ],
              [
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835",
                "0.7030835"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.2500000",
              "0.3750000"
            ],
            "draws": [
              [
                "-2.3868603",
                "-2.3868603",
                "-1.8931311",
                "-1.8931311",
                "-1.9641465",
                "-1.9641465",
                "-1.9641465",
                "-1.9641465"
              ],
              [
                "-2.8184155",
                "-2.8184155",
                "-0.8897873",
                "-0.8897873",
                "-0.8897873",
                "-0.8897873",
                "-1.5566842",
                "-1.5566842"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.2500000",
              "0.3750000"
            ],
            "draws": [
              [
                "-2.3868603",
                "-2.3868603",
                "-1.8931311",
                "-1.8931311",
                "-1.9641465",
                "-1.9641465",
                "-1.9641465",
                "-1.9641465"
              ],
              [
                "-2.8184155",
                "-2.8184155",
                "-0.8897873",
                "-0.8897873",
                "-0.8897873",
                "-0.8897873",
                "-1.5566842",
                "-1.5566842"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.6250000",
              "0.3750000"
            ],
            "draws": [
              [
                "0.6291742",
                "0.7788356",
                "0.7626523",
                "0.8439437",
                "0.8439437",
                "0.9342525",
                "0.9342525",
                "0.9521603"
              ],
              [
                "0.6763399",
                "0.6763399",
                "0.6763399",
                "0.6763399",
                "0.6763399",
                "0.6869923",
                "0.6869923",
                "0.6225312"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.6250000",
              "0.3750000"
            ],
            "draws": [
              [
                "0.6291742",
                "0.7788356",
                "0.7626523",
                "0.8439437",
                "0.8439437",
                "0.9342525",
                "0.9342525",
                "0.9521603"
              ],
              [
                "0.6763399",
                "0.6763399",
                "0.6763399",
                "0.6763399",
                "0.6763399",
                "0.6869923",
                "0.6869923",
                "0.6225312"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.5234617",
                "0.5231441",
                "0.6125684",
                "0.6705412",
                "0.8144374",
                "0.9080415",
                "0.9382526",
                "0.9166774"
              ],
              [
                "0.8144703",
                "0.8693238",
                "0.8096229",
                "0.8760607",
                "0.8114330",
                "0.8091759",
                "0.7188975",
                "0.6757265"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.5234617",
                "0.5231441",
                "0.6125684",
                "0.6705412",
                "0.8144374",
                "0.9080415",
                "0.9382526",
                "0.9166774"
              ],
              [
                "0.8144703",
                "0.8693238",
                "0.8096229",
                "0.8760607",
                "0.8114330",
                "0.8091759",
                "0.7188975",
                "0.6757265"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.8750000",
              "0.6250000"
            ],
            "draws": [
              [
                "-5.5191690",
                "-5.9367922",
                "-6.6094968",
                "-6.4904821",
                "-6.4572911",
                "-6.5529193",
                "-6.5529193",
                "-6.6750164"
              ],
              [
                "-1.6050755",
                "-1.6678639",
                "-1.6678639",
                "-1.9738983",
                "-1.9738983",
                "-3.4983557",
                "-3.8320983",
                "-3.8320983"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.8750000",
              "0.6250000"
            ],
            "draws": [
              [
                "-5.5191690",
                "-5.9367922",
                "-6.6094968",
                "-6.4904821",
                "-6.4572911",
                "-6.5529193",
                "-6.5529193",
                "-6.6750164"
              ],
              [
                "-1.6050755",
                "-1.6678639",
                "-1.6678639",
                "-1.9738983",
                "-1.9738983",
                "-3.4983557",
                "-3.8320983",
                "-3.8320983"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "-3.6624882",
                "-4.4756006",
                "-4.4589013",
                "-3.3718292",
                "-3.2598367",
                "-3.0716219",
                "-3.1730946",
                "-3.4056562"
              ],
              [
                "-2.1732342",
                "-1.4991296",
                "-1.6699489",
                "-1.2036054",
                "-0.2443441",
                "-0.9044277",
                "-0.9619929",
                "-0.6332850"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "-3.6624882",
                "-4.4756006",
                "-4.4589013",
                "-3.3718292",
                "-3.2598367",
                "-3.0716219",
                "-3.1730946",
                "-3.4056562"
              ],
              [
                "-2.1732342",
                "-1.4991296",
                "-1.6699489",
                "-1.2036054",
                "-0.2443441",
                "-0.9044277",
                "-0.9619929",
                "-0.6332850"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951"
              ],
              [
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951",
                "0.4917951"
              ],
              [
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049",
                "3.5082049"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.7500000",
              "0.6250000"
            ],
            "draws": [
              [
                "0.0718483",
                "0.0640958",
                "0.1806837",
                "0.2043154",
                "0.2043154",
                "0.1351845",
                "0.0167117",
                "0.0167117"
              ],
              [
                "0.1179961",
                "0.0535137",
                "0.0138532",
                "0.0355573",
                "0.0355573",
                "0.0355573",
                "0.0161116",
                "0.0161116"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.7500000",
              "0.6250000"
            ],
            "draws": [
              [
                "0.0718483",
                "0.0640958",
                "0.1806837",
                "0.2043154",
                "0.2043154",
                "0.1351845",
                "0.0167117",
                "0.0167117"
              ],
              [
                "0.1179961",
                "0.0535137",
                "0.0138532",
                "0.0355573",
                "0.0355573",
                "0.0355573",
                "0.0161116",
                "0.0161116"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.2521139",
                "0.3132641",
                "0.4299622",
                "0.2766329",
                "0.3479432",
                "0.3543513",
                "0.3441181",
                "0.3220846"
              ],
              [
                "0.6473451",
                "0.6111861",
                "0.5203741",
                "0.4256918",
                "0.5492548",
                "0.5219831",
                "0.3686718",
                "0.2482874"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.2521139",
                "0.3132641",
                "0.4299622",
                "0.2766329",
                "0.3479432",
                "0.3543513",
                "0.3441181",
                "0.3220846"
              ],
              [
                "0.6473451",
                "0.6111861",
                "0.5203741",
                "0.4256918",
                "0.5492548",
                "0.5219831",
                "0.3686718",
                "0.2482874"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795"
              ],
              [
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "1.0000000",
              "1.0000000"
            ],
            "draws": [
              [
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795",
                "-3.3489795"
              ],
              [
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205",
                "-0.6510205"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.0000000",
              "0.1250000"
            ],
            "draws": [
              [
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217"
              ],
              [
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.2600382"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.0000000",
              "0.1250000"
            ],
            "draws": [
              [
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217",
                "0.4563217"
              ],
              [
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.7569779",
                "0.2600382"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.7500000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.1152563",
                "0.1455963",
                "0.0776093",
                "0.0233860",
                "0.0233860",
                "0.0164927",
                "0.0164927",
                "0.1498200"
              ],
              [
                "0.0770024",
                "0.1007460",
                "0.0612174",
                "0.0923328",
                "0.1001813",
                "0.1506970",
                "0.0995684",
                "0.0540971"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.7500000",
              "1.0000000"
            ],
            "draws": [
              [
                "0.1152563",
                "0.1455963",
                "0.0776093",
                "0.0233860",
                "0.0233860",
                "0.0164927",
                "0.0164927",
                "0.1498200"
              ],
              [
                "0.0770024",
                "0.1007460",
                "0.0612174",
                "0.0923328",
                "0.1001813",
                "0.1506970",
                "0.0995684",
                "0.0540971"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.8750000",
              "0.6250000"
            ],
            "draws": [
              [
                "1.9688654",
                "1.1864383",
                "1.8063122",
                "1.3390317",
                "1.2550353",
                "1.0602759",
                "1.2325043",
                "1.2325043"
              ],
              [
                "2.9351652",
                "3.0135680",
                "3.0428627",
                "3.0428627",
                "3.0428627",
                "3.0428627",
                "3.0646580",
                "2.9151095"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.8750000",
              "0.6250000"
            ],
            "draws": [
              [
                "1.9688654",
                "1.1864383",
                "1.8063122",
                "1.3390317",
                "1.2550353",
                "1.0602759",
                "1.2325043",
                "1.2325043"
              ],
              [
                "2.9351652",
                "3.0135680",
                "3.0428627",
                "3.0428627",
                "3.0428627",
                "3.0428627",
                "3.0646580",
                "2.9151095"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.0000000",
              "0.2500000"
            ],
            "draws": [
              [
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940"
              ],
              [
                "0.6178074",
                "0.6178074",
                "0.6178074",
                "0.6178074",
                "1.6430533",
                "1.6181324",
                "1.6181324",
                "1.6181324"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.0000000",
              "0.2500000"
            ],
            "draws": [
              [
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940",
                "0.0958940"
              ],
              [
                "0.6178074",
                "0.6178074",
                "0.6178074",
                "0.6178074",
                "1.6430533",
                "1.6181324",
                "1.6181324",
                "1.6181324"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "acceptance": [
              "0.7500000",
              "0.6250000"
            ],
            "draws": [
              [
                "-0.0976936",
                "-0.5924070",
                "-0.5924070",
                "0.3987460",
                "1.3958923",
                "1.8263675",
                "-0.5157374",
                "-0.8792061"
              ],
              [
                "0.8504564",
                "0.5728604",
                "0.5728604",
                "0.5569652",
                "0.0829183",
                "0.0829183",
                "0.0829183",
                "0.5619766"
              ]
            ]
          },
          "expected": {
            "acceptance": [
              "0.7500000",
              "0.6250000"
            ],
            "draws": [
              [
                "-0.0976936",
                "-0.5924070",
                "-0.5924070",
                "0.3987460",
                "1.3958923",
                "1.8263675",
                "-0.5157374",
                "-0.8792061"
              ],
              [
                "0.8504564",
                "0.5728604",
                "0.5728604",
                "0.5569652",
                "0.0829183",
                "0.0829183",
                "0.0829183",
                "0.5619766"
              ]
            ]
          },
          "passed": true,
          "precision": 7
        }
      ]
    },
    "misfit": {
      "known": [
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
          "actual": "0",
          "expected": "0",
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
    "moments": {
      "invariants": true,
      "known": [
        {
          "actual": "0.248",
          "expected": "0.248",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.039",
          "expected": "0.039",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.265",
          "expected": "0.265",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.043",
          "expected": "0.043",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "3.375000",
          "expected": "3.375000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "6.334000",
          "expected": "6.334000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.317742",
          "expected": "0.317742",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.421875",
          "expected": "0.421875",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.142000",
          "expected": "0.142000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.001734",
          "expected": "0.001734",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.649519",
          "expected": "0.649519",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.376829",
          "expected": "0.376829",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.041644",
          "expected": "0.041644",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "3.250000",
          "expected": "3.250000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "6.334000",
          "expected": "6.334000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.314754",
          "expected": "0.314754",
          "passed": true,
          "precision": 6
        }
      ],
      "second_route": [
        {
          "actual": "0.248",
          "expected": "0.248",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.039",
          "expected": "0.039",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.265",
          "expected": "0.265",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "0.043",
          "expected": "0.043",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "3.375000",
          "expected": "3.375000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "6.334000",
          "expected": "6.334000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.317742",
          "expected": "0.317742",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.421875",
          "expected": "0.421875",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.142000",
          "expected": "0.142000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.001734",
          "expected": "0.001734",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.649519",
          "expected": "0.649519",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.376829",
          "expected": "0.376829",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.041644",
          "expected": "0.041644",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "3.250000",
          "expected": "3.250000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "6.334000",
          "expected": "6.334000",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "0.314754",
          "expected": "0.314754",
          "passed": true,
          "precision": 6
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "270.0000000",
          "expected": "270.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0055401",
          "expected": "0.0055401",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "774878.0000000",
          "expected": "774878.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0544218",
          "expected": "0.0544218",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "10000.0000000",
          "expected": "10000.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000000",
          "expected": "0.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0002291",
          "expected": "0.0002291",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.2168732",
          "expected": "0.2168732",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000005",
          "expected": "0.0000005",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0210084",
          "expected": "0.0210084",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000059",
          "expected": "0.0000059",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.5714286",
          "expected": "0.5714286",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.9960159",
          "expected": "0.9960159",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0028087",
          "expected": "0.0028087",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "50.0000000",
          "expected": "50.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0010000",
          "expected": "0.0010000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0000079",
          "expected": "0.0000079",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0156250",
          "expected": "0.0156250",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.6495191",
          "expected": "0.6495191",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "1.0000000",
          "expected": "1.0000000",
          "passed": true,
          "precision": 7
        },
        {
          "actual": "0.0001629",
          "expected": "0.0001629",
          "passed": true,
          "precision": 7
        }
      ]
    },
    "normal": {
      "invariants": true,
      "known": [
        {
          "actual": "6.334",
          "expected": "6.334",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "31.96",
          "expected": "31.96",
          "passed": true,
          "precision": 2
        },
        {
          "actual": "0.5714",
          "expected": "0.5714",
          "passed": true,
          "precision": 4
        },
        {
          "actual": {
            "mean": "1.032258",
            "variance": "0.080645"
          },
          "expected": {
            "mean": "1.032258",
            "variance": "0.080645"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "mean": "105.698630",
            "variance": "49.315068"
          },
          "expected": {
            "mean": "105.698630",
            "variance": "49.315068"
          },
          "passed": true,
          "precision": 6
        }
      ],
      "second_route": [
        {
          "actual": "6.334",
          "expected": "6.334",
          "passed": true,
          "precision": 3
        },
        {
          "actual": "31.96",
          "expected": "31.96",
          "passed": true,
          "precision": 2
        },
        {
          "actual": "0.5714",
          "expected": "0.5714",
          "passed": true,
          "precision": 4
        },
        {
          "actual": {
            "mean": "1.032258",
            "variance": "0.080645"
          },
          "expected": {
            "mean": "1.032258",
            "variance": "0.080645"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "mean": "105.698630",
            "variance": "49.315068"
          },
          "expected": {
            "mean": "105.698630",
            "variance": "49.315068"
          },
          "passed": true,
          "precision": 6
        },
        {
          "actual": {
            "mean": "109079.1428571",
            "variance": "0.1428571"
          },
          "expected": {
            "mean": "109079.1428571",
            "variance": "0.1428571"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-477926.5053495",
            "variance": "0.0001000"
          },
          "expected": {
            "mean": "-477926.5053495",
            "variance": "0.0001000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "309300.7272855",
            "variance": "0.1999960"
          },
          "expected": {
            "mean": "309300.7272855",
            "variance": "0.1999960"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "774342.7734586",
            "variance": "9993.0048966"
          },
          "expected": {
            "mean": "774342.7734586",
            "variance": "9993.0048966"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-587773.9993541",
            "variance": "0.0100000"
          },
          "expected": {
            "mean": "-587773.9993541",
            "variance": "0.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "332361.3084112",
            "variance": "0.0093458"
          },
          "expected": {
            "mean": "332361.3084112",
            "variance": "0.0093458"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "13953.3668626",
            "variance": "0.1111099"
          },
          "expected": {
            "mean": "13953.3668626",
            "variance": "0.1111099"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-118212.9028637",
            "variance": "0.0000125"
          },
          "expected": {
            "mean": "-118212.9028637",
            "variance": "0.0000125"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-217712.3984462",
            "variance": "0.0000111"
          },
          "expected": {
            "mean": "-217712.3984462",
            "variance": "0.0000111"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "737067.8162654",
            "variance": "9991.0080927"
          },
          "expected": {
            "mean": "737067.8162654",
            "variance": "9991.0080927"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-303592.9999031",
            "variance": "0.0100000"
          },
          "expected": {
            "mean": "-303592.9999031",
            "variance": "0.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-428519.9904269",
            "variance": "1.0000000"
          },
          "expected": {
            "mean": "-428519.9904269",
            "variance": "1.0000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-219690.3508664",
            "variance": "0.0000143"
          },
          "expected": {
            "mean": "-219690.3508664",
            "variance": "0.0000143"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "3792.6649411",
            "variance": "0.0000333"
          },
          "expected": {
            "mean": "3792.6649411",
            "variance": "0.0000333"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-267043.1487236",
            "variance": "0.0000111"
          },
          "expected": {
            "mean": "-267043.1487236",
            "variance": "0.0000111"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-134581.6000000",
            "variance": "0.2000000"
          },
          "expected": {
            "mean": "-134581.6000000",
            "variance": "0.2000000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "159610.9700748",
            "variance": "0.0000249"
          },
          "expected": {
            "mean": "159610.9700748",
            "variance": "0.0000249"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-129137.5374376",
            "variance": "0.0000166"
          },
          "expected": {
            "mean": "-129137.5374376",
            "variance": "0.0000166"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-936310.9989769",
            "variance": "0.0100000"
          },
          "expected": {
            "mean": "-936310.9989769",
            "variance": "0.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-225646.6306306",
            "variance": "0.0090090"
          },
          "expected": {
            "mean": "-225646.6306306",
            "variance": "0.0090090"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "261909.8612785",
            "variance": "0.2499938"
          },
          "expected": {
            "mean": "261909.8612785",
            "variance": "0.2499938"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-357614.9996569",
            "variance": "0.0100000"
          },
          "expected": {
            "mean": "-357614.9996569",
            "variance": "0.0100000"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "120687.7110644",
            "variance": "0.4999750"
          },
          "expected": {
            "mean": "120687.7110644",
            "variance": "0.4999750"
          },
          "passed": true,
          "precision": 7
        },
        {
          "actual": {
            "mean": "-402699.9909260",
            "variance": "1.0000000"
          },
          "expected": {
            "mean": "-402699.9909260",
            "variance": "1.0000000"
          },
          "passed": true,
          "precision": 7
        }
      ]
    },
    "numerics": {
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
    "prediction": {
      "invariants": true,
      "known": [
        {
          "actual": [
            "-0",
            "0",
            "0",
            "-0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "-0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "-0",
            "-0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0"
          ],
          "expected": [
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0"
          ],
          "passed": true,
          "precision": 0
        },
        {
          "actual": [
            "3.000000",
            "4.500000",
            "4.000000",
            "3.000000",
            "4.000000",
            "4.500000",
            "2.500000",
            "4.500000",
            "6.500000",
            "4.000000",
            "3.000000",
            "5.500000",
            "1.500000",
            "3.000000",
            "3.000000",
            "5.000000",
            "4.000000",
            "4.500000",
            "3.000000",
            "5.500000",
            "6.500000",
            "1.000000",
            "5.000000",
            "6.000000",
            "4.000000",
            "1.000000",
            "5.000000",
            "3.500000",
            "4.500000",
            "1.500000",
            "1.500000",
            "5.000000",
            "0.000000",
            "5.000000",
            "3.500000",
            "2.000000",
            "4.000000",
            "3.500000",
            "3.000000",
            "1.500000",
            "4.500000",
            "2.000000",
            "4.000000",
            "6.000000",
            "2.500000",
            "2.000000",
            "2.000000",
            "7.500000",
            "6.000000",
            "2.000000"
          ],
          "expected": [
            "3.000000",
            "4.500000",
            "4.000000",
            "3.000000",
            "4.000000",
            "4.500000",
            "2.500000",
            "4.500000",
            "6.500000",
            "4.000000",
            "3.000000",
            "5.500000",
            "1.500000",
            "3.000000",
            "3.000000",
            "5.000000",
            "4.000000",
            "4.500000",
            "3.000000",
            "5.500000",
            "6.500000",
            "1.000000",
            "5.000000",
            "6.000000",
            "4.000000",
            "1.000000",
            "5.000000",
            "3.500000",
            "4.500000",
            "1.500000",
            "1.500000",
            "5.000000",
            "0.000000",
            "5.000000",
            "3.500000",
            "2.000000",
            "4.000000",
            "3.500000",
            "3.000000",
            "1.500000",
            "4.500000",
            "2.000000",
            "4.000000",
            "6.000000",
            "2.500000",
            "2.000000",
            "2.000000",
            "7.500000",
            "6.000000",
            "2.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "1.666667",
            "1.333333",
            "3.000000",
            "2.666667",
            "4.000000",
            "2.000000",
            "0.333333",
            "2.000000",
            "2.333333",
            "2.666667",
            "2.000000",
            "2.333333",
            "2.000000",
            "2.000000",
            "0.666667",
            "2.666667",
            "3.000000",
            "3.000000",
            "0.666667",
            "1.666667",
            "1.333333",
            "6.000000",
            "1.333333",
            "1.333333",
            "1.666667",
            "4.000000",
            "2.666667",
            "2.333333",
            "2.000000",
            "2.666667",
            "0.666667",
            "2.333333",
            "1.666667",
            "2.000000",
            "3.666667",
            "1.666667",
            "3.000000",
            "2.333333",
            "2.333333",
            "2.666667",
            "1.000000",
            "2.666667",
            "3.666667",
            "2.000000",
            "1.666667",
            "3.000000",
            "2.666667",
            "2.000000",
            "4.666667",
            "2.000000"
          ],
          "expected": [
            "1.666667",
            "1.333333",
            "3.000000",
            "2.666667",
            "4.000000",
            "2.000000",
            "0.333333",
            "2.000000",
            "2.333333",
            "2.666667",
            "2.000000",
            "2.333333",
            "2.000000",
            "2.000000",
            "0.666667",
            "2.666667",
            "3.000000",
            "3.000000",
            "0.666667",
            "1.666667",
            "1.333333",
            "6.000000",
            "1.333333",
            "1.333333",
            "1.666667",
            "4.000000",
            "2.666667",
            "2.333333",
            "2.000000",
            "2.666667",
            "0.666667",
            "2.333333",
            "1.666667",
            "2.000000",
            "3.666667",
            "1.666667",
            "3.000000",
            "2.333333",
            "2.333333",
            "2.666667",
            "1.000000",
            "2.666667",
            "3.666667",
            "2.000000",
            "1.666667",
            "3.000000",
            "2.666667",
            "2.000000",
            "4.666667",
            "2.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-0.219868",
            "1.422509",
            "2.763128",
            "0.744652",
            "3.410923",
            "1.566097",
            "2.576507",
            "3.357843",
            "1.882761",
            "1.924540",
            "2.243943",
            "2.732758",
            "3.220896",
            "2.112114",
            "1.856998",
            "2.007332",
            "2.033155",
            "4.940880",
            "3.141577",
            "1.826683",
            "2.913008",
            "1.214290",
            "1.562178",
            "2.489549",
            "-0.244278",
            "2.718270",
            "0.020883",
            "4.550365",
            "0.617056",
            "1.256244",
            "3.960539",
            "3.839423",
            "0.563154",
            "1.805943",
            "2.333523",
            "1.905505",
            "1.231681",
            "0.742021",
            "1.743252",
            "1.775647",
            "3.676200",
            "-0.306254",
            "0.993157",
            "1.943619",
            "2.883988",
            "3.807023",
            "0.507707",
            "0.814357",
            "-0.601369",
            "2.049016"
          ],
          "expected": [
            "-0.219868",
            "1.422509",
            "2.763128",
            "0.744652",
            "3.410923",
            "1.566097",
            "2.576507",
            "3.357843",
            "1.882761",
            "1.924540",
            "2.243943",
            "2.732758",
            "3.220896",
            "2.112114",
            "1.856998",
            "2.007332",
            "2.033155",
            "4.940880",
            "3.141577",
            "1.826683",
            "2.913008",
            "1.214290",
            "1.562178",
            "2.489549",
            "-0.244278",
            "2.718270",
            "0.020883",
            "4.550365",
            "0.617056",
            "1.256244",
            "3.960539",
            "3.839423",
            "0.563154",
            "1.805943",
            "2.333523",
            "1.905505",
            "1.231681",
            "0.742021",
            "1.743252",
            "1.775647",
            "3.676200",
            "-0.306254",
            "0.993157",
            "1.943619",
            "2.883988",
            "3.807023",
            "0.507707",
            "0.814357",
            "-0.601369",
            "2.049016"
          ],
          "passed": true,
          "precision": 6
        }
      ],
      "second_route": [
        {
          "actual": [
            "-0",
            "0",
            "0",
            "-0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "-0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "-0",
            "-0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0"
          ],
          "expected": [
            "-0",
            "0",
            "0",
            "-0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "-0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "-0",
            "-0",
            "0",
            "0",
            "-0",
            "-0",
            "0",
            "-0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0",
            "0"
          ],
          "passed": true,
          "precision": 0
        },
        {
          "actual": [
            "3.000000",
            "4.500000",
            "4.000000",
            "3.000000",
            "4.000000",
            "4.500000",
            "2.500000",
            "4.500000",
            "6.500000",
            "4.000000",
            "3.000000",
            "5.500000",
            "1.500000",
            "3.000000",
            "3.000000",
            "5.000000",
            "4.000000",
            "4.500000",
            "3.000000",
            "5.500000",
            "6.500000",
            "1.000000",
            "5.000000",
            "6.000000",
            "4.000000",
            "1.000000",
            "5.000000",
            "3.500000",
            "4.500000",
            "1.500000",
            "1.500000",
            "5.000000",
            "0.000000",
            "5.000000",
            "3.500000",
            "2.000000",
            "4.000000",
            "3.500000",
            "3.000000",
            "1.500000",
            "4.500000",
            "2.000000",
            "4.000000",
            "6.000000",
            "2.500000",
            "2.000000",
            "2.000000",
            "7.500000",
            "6.000000",
            "2.000000"
          ],
          "expected": [
            "3.000000",
            "4.500000",
            "4.000000",
            "3.000000",
            "4.000000",
            "4.500000",
            "2.500000",
            "4.500000",
            "6.500000",
            "4.000000",
            "3.000000",
            "5.500000",
            "1.500000",
            "3.000000",
            "3.000000",
            "5.000000",
            "4.000000",
            "4.500000",
            "3.000000",
            "5.500000",
            "6.500000",
            "1.000000",
            "5.000000",
            "6.000000",
            "4.000000",
            "1.000000",
            "5.000000",
            "3.500000",
            "4.500000",
            "1.500000",
            "1.500000",
            "5.000000",
            "0.000000",
            "5.000000",
            "3.500000",
            "2.000000",
            "4.000000",
            "3.500000",
            "3.000000",
            "1.500000",
            "4.500000",
            "2.000000",
            "4.000000",
            "6.000000",
            "2.500000",
            "2.000000",
            "2.000000",
            "7.500000",
            "6.000000",
            "2.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "1.666667",
            "1.333333",
            "3.000000",
            "2.666667",
            "4.000000",
            "2.000000",
            "0.333333",
            "2.000000",
            "2.333333",
            "2.666667",
            "2.000000",
            "2.333333",
            "2.000000",
            "2.000000",
            "0.666667",
            "2.666667",
            "3.000000",
            "3.000000",
            "0.666667",
            "1.666667",
            "1.333333",
            "6.000000",
            "1.333333",
            "1.333333",
            "1.666667",
            "4.000000",
            "2.666667",
            "2.333333",
            "2.000000",
            "2.666667",
            "0.666667",
            "2.333333",
            "1.666667",
            "2.000000",
            "3.666667",
            "1.666667",
            "3.000000",
            "2.333333",
            "2.333333",
            "2.666667",
            "1.000000",
            "2.666667",
            "3.666667",
            "2.000000",
            "1.666667",
            "3.000000",
            "2.666667",
            "2.000000",
            "4.666667",
            "2.000000"
          ],
          "expected": [
            "1.666667",
            "1.333333",
            "3.000000",
            "2.666667",
            "4.000000",
            "2.000000",
            "0.333333",
            "2.000000",
            "2.333333",
            "2.666667",
            "2.000000",
            "2.333333",
            "2.000000",
            "2.000000",
            "0.666667",
            "2.666667",
            "3.000000",
            "3.000000",
            "0.666667",
            "1.666667",
            "1.333333",
            "6.000000",
            "1.333333",
            "1.333333",
            "1.666667",
            "4.000000",
            "2.666667",
            "2.333333",
            "2.000000",
            "2.666667",
            "0.666667",
            "2.333333",
            "1.666667",
            "2.000000",
            "3.666667",
            "1.666667",
            "3.000000",
            "2.333333",
            "2.333333",
            "2.666667",
            "1.000000",
            "2.666667",
            "3.666667",
            "2.000000",
            "1.666667",
            "3.000000",
            "2.666667",
            "2.000000",
            "4.666667",
            "2.000000"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "-0.219868",
            "1.422509",
            "2.763128",
            "0.744652",
            "3.410923",
            "1.566097",
            "2.576507",
            "3.357843",
            "1.882761",
            "1.924540",
            "2.243943",
            "2.732758",
            "3.220896",
            "2.112114",
            "1.856998",
            "2.007332",
            "2.033155",
            "4.940880",
            "3.141577",
            "1.826683",
            "2.913008",
            "1.214290",
            "1.562178",
            "2.489549",
            "-0.244278",
            "2.718270",
            "0.020883",
            "4.550365",
            "0.617056",
            "1.256244",
            "3.960539",
            "3.839423",
            "0.563154",
            "1.805943",
            "2.333523",
            "1.905505",
            "1.231681",
            "0.742021",
            "1.743252",
            "1.775647",
            "3.676200",
            "-0.306254",
            "0.993157",
            "1.943619",
            "2.883988",
            "3.807023",
            "0.507707",
            "0.814357",
            "-0.601369",
            "2.049016"
          ],
          "expected": [
            "-0.219868",
            "1.422509",
            "2.763128",
            "0.744652",
            "3.410923",
            "1.566097",
            "2.576507",
            "3.357843",
            "1.882761",
            "1.924540",
            "2.243943",
            "2.732758",
            "3.220896",
            "2.112114",
            "1.856998",
            "2.007332",
            "2.033155",
            "4.940880",
            "3.141577",
            "1.826683",
            "2.913008",
            "1.214290",
            "1.562178",
            "2.489549",
            "-0.244278",
            "2.718270",
            "0.020883",
            "4.550365",
            "0.617056",
            "1.256244",
            "3.960539",
            "3.839423",
            "0.563154",
            "1.805943",
            "2.333523",
            "1.905505",
            "1.231681",
            "0.742021",
            "1.743252",
            "1.775647",
            "3.676200",
            "-0.306254",
            "0.993157",
            "1.943619",
            "2.883988",
            "3.807023",
            "0.507707",
            "0.814357",
            "-0.601369",
            "2.049016"
          ],
          "passed": true,
          "precision": 6
        },
        {
          "actual": [
            "1.7584117",
            "3.6388506",
            "6.7817716",
            "3.3011285",
            "3.6899004",
            "4.9667076",
            "4.3916220",
            "1.0880670",
            "6.3284429",
            "6.8501985",
            "3.9677136",
            "4.4203453",
            "3.5728192",
            "1.3617531",
            "-1.5776388",
            "5.5454287",
            "5.4474994",
            "9.6476225",
            "11.7083012",
            "0.5647858",
            "-4.1409390",
            "7.4557435",
            "2.5818208",
            "-1.2545155",
            "-3.7973384",
            "1.5860934",
            "3.6873759",
            "5.6589773",
            "-0.7962573",
            "5.6480964",
            "-0.1918118",
            "5.2079517",
            "6.0902645",
            "-1.1996573",
            "4.0997527",
            "9.7249991",
            "5.2387354",
            "4.4092003",
            "-0.0584966",
            "0.5664655",
            "2.3310061",
            "2.6433990",
            "-5.2742736",
            "5.1703142",
            "5.0832951",
            "4.7033113",
            "6.0595367",
            "4.8203290",
            "5.6449887",
            "1.6090051"
          ],
          "expected": [
            "1.7584117",
            "3.6388506",
            "6.7817716",
            "3.3011285",
            "3.6899004",
            "4.9667076",
            "4.3916220",
            "1.0880670",
            "6.3284429",
            "6.8501985",
            "3.9677136",
            "4.4203453",
            "3.5728192",
            "1.3617531",
            "-1.5776388",
            "5.5454287",
            "5.4474994",
            "9.6476225",
            "11.7083012",
            "0.5647858",
            "-4.1409390",
            "7.4557435",
            "2.5818208",
            "-1.2545155",
            "-3.7973384",
            "1.5860934",
            "3.6873759",
            "5.6589773",
            "-0.7962573",
            "5.6480964",
            "-0.1918118",
            "5.2079517",
            "6.0902645",
            "-1.1996573",
            "4.0997527",
            "9.7249991",
            "5.2387354",
            "4.4092003",
            "-0.0584966",
            "0.5664655",
            "2.3310061",
            "2.6433990",
            "-5.2742736",
            "5.1703142",
            "5.0832951",
            "4.7033113",
            "6.0595367",
            "4.8203290",
            "5.6449887",
            "1.6090051"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "5.0610245",
            "-2.1558223",
            "3.3707667",
            "2.0197547",
            "-0.7681047",
            "5.0011370",
            "-1.3285120",
            "4.5235920",
            "-2.4958144",
            "2.6859747",
            "10.9695243",
            "1.6446780",
            "3.3348326",
            "7.6016407",
            "4.2572930",
            "0.7985402",
            "5.1808440",
            "7.4995880",
            "5.0625035",
            "5.5356400",
            "-0.8260096",
            "5.7315427",
            "5.8596455",
            "5.7644727",
            "3.3704773",
            "9.1111409",
            "-1.8839112",
            "-2.1382346",
            "6.2574701",
            "1.2770285",
            "8.0626107",
            "1.4687490",
            "3.6416059",
            "6.0707912",
            "0.8885376",
            "2.5924245",
            "-2.7900794",
            "7.7243518",
            "7.8935002",
            "0.5937538",
            "5.7570822",
            "12.5686803",
            "3.7547400",
            "6.4116860",
            "0.0751132",
            "5.5036173",
            "7.8956838",
            "6.5538081",
            "8.0602942",
            "6.5125187"
          ],
          "expected": [
            "5.0610245",
            "-2.1558223",
            "3.3707667",
            "2.0197547",
            "-0.7681047",
            "5.0011370",
            "-1.3285120",
            "4.5235920",
            "-2.4958144",
            "2.6859747",
            "10.9695243",
            "1.6446780",
            "3.3348326",
            "7.6016407",
            "4.2572930",
            "0.7985402",
            "5.1808440",
            "7.4995880",
            "5.0625035",
            "5.5356400",
            "-0.8260096",
            "5.7315427",
            "5.8596455",
            "5.7644727",
            "3.3704773",
            "9.1111409",
            "-1.8839112",
            "-2.1382346",
            "6.2574701",
            "1.2770285",
            "8.0626107",
            "1.4687490",
            "3.6416059",
            "6.0707912",
            "0.8885376",
            "2.5924245",
            "-2.7900794",
            "7.7243518",
            "7.8935002",
            "0.5937538",
            "5.7570822",
            "12.5686803",
            "3.7547400",
            "6.4116860",
            "0.0751132",
            "5.5036173",
            "7.8956838",
            "6.5538081",
            "8.0602942",
            "6.5125187"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "7.5492411",
            "7.8948105",
            "7.0034758",
            "5.0382269",
            "9.7139371",
            "1.7344882",
            "5.0664928",
            "4.5959836",
            "3.7560943",
            "1.4149508",
            "7.2962638",
            "8.4181172",
            "10.4287085",
            "9.9440438",
            "7.4276755",
            "3.8039501",
            "7.1129327",
            "3.9425064",
            "7.2567174",
            "13.1863005",
            "6.3419867",
            "8.4753099",
            "4.8956863",
            "4.5504187",
            "7.3288525",
            "4.6083370",
            "10.7423182",
            "3.5327953",
            "1.8297195",
            "7.3738627",
            "8.3824839",
            "13.6063759",
            "6.1605380",
            "4.4920479",
            "10.5059642",
            "10.8528718",
            "7.4785244",
            "9.7129327",
            "9.6715034",
            "0.7175019",
            "8.9033281",
            "4.2952645",
            "3.5810320",
            "13.1684113",
            "3.6744448",
            "13.0719624",
            "7.4813926",
            "7.4852679",
            "6.5459958",
            "8.4126680"
          ],
          "expected": [
            "7.5492411",
            "7.8948105",
            "7.0034758",
            "5.0382269",
            "9.7139371",
            "1.7344882",
            "5.0664928",
            "4.5959836",
            "3.7560943",
            "1.4149508",
            "7.2962638",
            "8.4181172",
            "10.4287085",
            "9.9440438",
            "7.4276755",
            "3.8039501",
            "7.1129327",
            "3.9425064",
            "7.2567174",
            "13.1863005",
            "6.3419867",
            "8.4753099",
            "4.8956863",
            "4.5504187",
            "7.3288525",
            "4.6083370",
            "10.7423182",
            "3.5327953",
            "1.8297195",
            "7.3738627",
            "8.3824839",
            "13.6063759",
            "6.1605380",
            "4.4920479",
            "10.5059642",
            "10.8528718",
            "7.4785244",
            "9.7129327",
            "9.6715034",
            "0.7175019",
            "8.9033281",
            "4.2952645",
            "3.5810320",
            "13.1684113",
            "3.6744448",
            "13.0719624",
            "7.4813926",
            "7.4852679",
            "6.5459958",
            "8.4126680"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "4.1397870",
            "6.3182961",
            "5.5085409",
            "12.2279144",
            "5.6693944",
            "2.0911076",
            "4.3611112",
            "3.7387501",
            "6.9608652",
            "5.6263457",
            "2.5426844",
            "3.8469397",
            "7.2076337",
            "8.4520302",
            "3.0049504",
            "7.4651580",
            "3.3930959",
            "3.4256838",
            "11.4436856",
            "5.4587960",
            "-1.3990202",
            "10.6048633",
            "7.7680848",
            "8.9604813",
            "6.2633022",
            "2.2949025",
            "6.3489360",
            "8.5950989",
            "5.3094220",
            "12.6774088",
            "7.1534684",
            "3.7002923",
            "0.0581961",
            "2.8488909",
            "7.7639368",
            "5.4462986",
            "5.8461771",
            "10.9164974",
            "3.9459552",
            "6.0842607",
            "5.7464357",
            "4.2872508",
            "9.4083231",
            "2.8408849",
            "2.4485150",
            "7.1199604",
            "3.3653209",
            "0.7895756",
            "9.0978467",
            "7.8980680"
          ],
          "expected": [
            "4.1397870",
            "6.3182961",
            "5.5085409",
            "12.2279144",
            "5.6693944",
            "2.0911076",
            "4.3611112",
            "3.7387501",
            "6.9608652",
            "5.6263457",
            "2.5426844",
            "3.8469397",
            "7.2076337",
            "8.4520302",
            "3.0049504",
            "7.4651580",
            "3.3930959",
            "3.4256838",
            "11.4436856",
            "5.4587960",
            "-1.3990202",
            "10.6048633",
            "7.7680848",
            "8.9604813",
            "6.2633022",
            "2.2949025",
            "6.3489360",
            "8.5950989",
            "5.3094220",
            "12.6774088",
            "7.1534684",
            "3.7002923",
            "0.0581961",
            "2.8488909",
            "7.7639368",
            "5.4462986",
            "5.8461771",
            "10.9164974",
            "3.9459552",
            "6.0842607",
            "5.7464357",
            "4.2872508",
            "9.4083231",
            "2.8408849",
            "2.4485150",
            "7.1199604",
            "3.3653209",
            "0.7895756",
            "9.0978467",
            "7.8980680"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "1.2709441",
            "2.1630385",
            "-1.3636640",
            "2.2177366",
            "1.1187410",
            "0.3467747",
            "-0.4016991",
            "0.2996018",
            "1.9916695",
            "2.2558109",
            "1.7214242",
            "0.4540868",
            "0.3407733",
            "2.5897064",
            "0.1118476",
            "2.1766590",
            "0.9563900",
            "0.6336773",
            "2.5481997",
            "0.0495588",
            "-0.1087297",
            "0.7678241",
            "1.0159610",
            "1.2827997",
            "1.3452557",
            "0.7860370",
            "0.6044168",
            "0.9696930",
            "0.2917700",
            "-1.1773607",
            "2.7171805",
            "2.6389038",
            "1.1281151",
            "0.4902271",
            "2.8363668",
            "2.3550756",
            "-0.4733177",
            "0.4062269",
            "-0.4753761",
            "2.1568393",
            "-0.2469615",
            "-0.7799855",
            "-0.5309106",
            "2.3099779",
            "1.1634768",
            "-1.6357331",
            "0.0351776",
            "0.6474911",
            "-0.5643904",
            "0.2836470"
          ],
          "expected": [
            "1.2709441",
            "2.1630385",
            "-1.3636640",
            "2.2177366",
            "1.1187410",
            "0.3467747",
            "-0.4016991",
            "0.2996018",
            "1.9916695",
            "2.2558109",
            "1.7214242",
            "0.4540868",
            "0.3407733",
            "2.5897064",
            "0.1118476",
            "2.1766590",
            "0.9563900",
            "0.6336773",
            "2.5481997",
            "0.0495588",
            "-0.1087297",
            "0.7678241",
            "1.0159610",
            "1.2827997",
            "1.3452557",
            "0.7860370",
            "0.6044168",
            "0.9696930",
            "0.2917700",
            "-1.1773607",
            "2.7171805",
            "2.6389038",
            "1.1281151",
            "0.4902271",
            "2.8363668",
            "2.3550756",
            "-0.4733177",
            "0.4062269",
            "-0.4753761",
            "2.1568393",
            "-0.2469615",
            "-0.7799855",
            "-0.5309106",
            "2.3099779",
            "1.1634768",
            "-1.6357331",
            "0.0351776",
            "0.6474911",
            "-0.5643904",
            "0.2836470"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "-7.4974651",
            "-6.2077298",
            "-7.1415963",
            "-7.8595103",
            "-8.7968088",
            "-8.5772944",
            "-8.3270826",
            "-8.5389271",
            "-7.8591009",
            "-6.8216808",
            "-6.4714002",
            "-7.0648372",
            "-6.8476460",
            "-9.1618651",
            "-8.3524767",
            "-6.4227001",
            "-6.2711709",
            "-9.1431647",
            "-6.7333737",
            "-7.7238100",
            "-9.2472376",
            "-8.7330683",
            "-6.8867304",
            "-8.5158515",
            "-7.4485811",
            "-9.0495226",
            "-6.9655739",
            "-8.9241527",
            "-8.4594235",
            "-7.1262498",
            "-9.4308091",
            "-8.4827231",
            "-8.9124925",
            "-9.7145129",
            "-8.1612605",
            "-8.5674915",
            "-7.7436878",
            "-8.2534241",
            "-8.1169482",
            "-6.7525928",
            "-7.7416393",
            "-9.2100875",
            "-8.5243332",
            "-9.2097261",
            "-6.9574920",
            "-9.1112010",
            "-6.9908015",
            "-7.5988552",
            "-8.4550407",
            "-8.6318293"
          ],
          "expected": [
            "-7.4974651",
            "-6.2077298",
            "-7.1415963",
            "-7.8595103",
            "-8.7968088",
            "-8.5772944",
            "-8.3270826",
            "-8.5389271",
            "-7.8591009",
            "-6.8216808",
            "-6.4714002",
            "-7.0648372",
            "-6.8476460",
            "-9.1618651",
            "-8.3524767",
            "-6.4227001",
            "-6.2711709",
            "-9.1431647",
            "-6.7333737",
            "-7.7238100",
            "-9.2472376",
            "-8.7330683",
            "-6.8867304",
            "-8.5158515",
            "-7.4485811",
            "-9.0495226",
            "-6.9655739",
            "-8.9241527",
            "-8.4594235",
            "-7.1262498",
            "-9.4308091",
            "-8.4827231",
            "-8.9124925",
            "-9.7145129",
            "-8.1612605",
            "-8.5674915",
            "-7.7436878",
            "-8.2534241",
            "-8.1169482",
            "-6.7525928",
            "-7.7416393",
            "-9.2100875",
            "-8.5243332",
            "-9.2097261",
            "-6.9574920",
            "-9.1112010",
            "-6.9908015",
            "-7.5988552",
            "-8.4550407",
            "-8.6318293"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "0.9120428",
            "0.2676608",
            "0.1114720",
            "-0.5865048",
            "-0.9248972",
            "0.3458663",
            "0.9460587",
            "-2.1542722",
            "0.5747417",
            "-0.5557937",
            "-2.4076731",
            "1.1802052",
            "0.0494169",
            "-1.5549522",
            "0.8139136",
            "0.8415358",
            "-1.7924879",
            "0.7859614",
            "1.0574348",
            "0.1415334",
            "-2.2391925",
            "-2.3088972",
            "-2.4360105",
            "2.7273618",
            "-0.6152380",
            "0.6912293",
            "0.5098766",
            "-0.3115817",
            "0.3451792",
            "0.5078919",
            "0.3424444",
            "-0.4003424",
            "-0.0663098",
            "-1.0472161",
            "-0.4654188",
            "-0.4400211",
            "-0.3674634",
            "0.5939496",
            "-1.4424913",
            "-2.1964491",
            "-2.9818951",
            "0.5192946",
            "1.0728092",
            "-0.4108522",
            "0.1823033",
            "-0.8107068",
            "-0.3635535",
            "-1.1770251",
            "-0.6523713",
            "0.1676176"
          ],
          "expected": [
            "0.9120428",
            "0.2676608",
            "0.1114720",
            "-0.5865048",
            "-0.9248972",
            "0.3458663",
            "0.9460587",
            "-2.1542722",
            "0.5747417",
            "-0.5557937",
            "-2.4076731",
            "1.1802052",
            "0.0494169",
            "-1.5549522",
            "0.8139136",
            "0.8415358",
            "-1.7924879",
            "0.7859614",
            "1.0574348",
            "0.1415334",
            "-2.2391925",
            "-2.3088972",
            "-2.4360105",
            "2.7273618",
            "-0.6152380",
            "0.6912293",
            "0.5098766",
            "-0.3115817",
            "0.3451792",
            "0.5078919",
            "0.3424444",
            "-0.4003424",
            "-0.0663098",
            "-1.0472161",
            "-0.4654188",
            "-0.4400211",
            "-0.3674634",
            "0.5939496",
            "-1.4424913",
            "-2.1964491",
            "-2.9818951",
            "0.5192946",
            "1.0728092",
            "-0.4108522",
            "0.1823033",
            "-0.8107068",
            "-0.3635535",
            "-1.1770251",
            "-0.6523713",
            "0.1676176"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "4.8525848",
            "5.0458872",
            "3.5156035",
            "3.5991826",
            "4.7706125",
            "4.2535649",
            "3.7780310",
            "3.1096841",
            "4.6995483",
            "4.3688743",
            "3.1568954",
            "4.0371220",
            "4.4373929",
            "5.7397010",
            "5.0171102",
            "3.2841178",
            "4.3302785",
            "4.1969424",
            "3.2474298",
            "3.6591406",
            "4.1788456",
            "4.5342786",
            "4.4866758",
            "2.8973794",
            "3.7888580",
            "3.8386734",
            "3.5513808",
            "3.2828627",
            "3.9068288",
            "3.6979734",
            "4.1929524",
            "4.8027162",
            "4.4499725",
            "4.6761847",
            "5.3544730",
            "5.5724367",
            "4.1330194",
            "4.5911682",
            "5.2585641",
            "4.5745456",
            "3.2981709",
            "2.6866935",
            "2.1028249",
            "3.5780161",
            "4.7321151",
            "3.8819379",
            "2.2504192",
            "2.7153346",
            "3.2336795",
            "4.1561252"
          ],
          "expected": [
            "4.8525848",
            "5.0458872",
            "3.5156035",
            "3.5991826",
            "4.7706125",
            "4.2535649",
            "3.7780310",
            "3.1096841",
            "4.6995483",
            "4.3688743",
            "3.1568954",
            "4.0371220",
            "4.4373929",
            "5.7397010",
            "5.0171102",
            "3.2841178",
            "4.3302785",
            "4.1969424",
            "3.2474298",
            "3.6591406",
            "4.1788456",
            "4.5342786",
            "4.4866758",
            "2.8973794",
            "3.7888580",
            "3.8386734",
            "3.5513808",
            "3.2828627",
            "3.9068288",
            "3.6979734",
            "4.1929524",
            "4.8027162",
            "4.4499725",
            "4.6761847",
            "5.3544730",
            "5.5724367",
            "4.1330194",
            "4.5911682",
            "5.2585641",
            "4.5745456",
            "3.2981709",
            "2.6866935",
            "2.1028249",
            "3.5780161",
            "4.7321151",
            "3.8819379",
            "2.2504192",
            "2.7153346",
            "3.2336795",
            "4.1561252"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "10.5901337",
            "20.4611716",
            "5.0970776",
            "12.2495297",
            "4.6616254",
            "8.5226495",
            "10.5124422",
            "4.9034391",
            "9.7592542",
            "11.6884215",
            "1.8305261",
            "-2.0297982",
            "4.5325006",
            "1.6298744",
            "1.8856778",
            "13.3945655",
            "9.1634079",
            "8.2209077",
            "4.8443874",
            "8.2797241",
            "10.9427524",
            "5.6347273",
            "7.8926336",
            "9.0562387",
            "12.1667166",
            "4.2265624",
            "5.0888006",
            "10.8745398",
            "-0.2098051",
            "8.8926507",
            "5.0966678",
            "8.9177736",
            "7.9361975",
            "5.7879406",
            "6.6408203",
            "8.5126024",
            "13.5047036",
            "13.3564075",
            "10.2410271",
            "4.8861389",
            "9.1351660",
            "8.0656687",
            "6.8019416",
            "1.5519070",
            "12.8453784",
            "1.1106013",
            "8.7265260",
            "3.8432601",
            "8.9483566",
            "3.7440793"
          ],
          "expected": [
            "10.5901337",
            "20.4611716",
            "5.0970776",
            "12.2495297",
            "4.6616254",
            "8.5226495",
            "10.5124422",
            "4.9034391",
            "9.7592542",
            "11.6884215",
            "1.8305261",
            "-2.0297982",
            "4.5325006",
            "1.6298744",
            "1.8856778",
            "13.3945655",
            "9.1634079",
            "8.2209077",
            "4.8443874",
            "8.2797241",
            "10.9427524",
            "5.6347273",
            "7.8926336",
            "9.0562387",
            "12.1667166",
            "4.2265624",
            "5.0888006",
            "10.8745398",
            "-0.2098051",
            "8.8926507",
            "5.0966678",
            "8.9177736",
            "7.9361975",
            "5.7879406",
            "6.6408203",
            "8.5126024",
            "13.5047036",
            "13.3564075",
            "10.2410271",
            "4.8861389",
            "9.1351660",
            "8.0656687",
            "6.8019416",
            "1.5519070",
            "12.8453784",
            "1.1106013",
            "8.7265260",
            "3.8432601",
            "8.9483566",
            "3.7440793"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "-6.5030332",
            "-6.4949686",
            "-6.9126138",
            "-7.3400991",
            "-7.9584852",
            "-6.2368546",
            "-6.9004214",
            "-8.2364212",
            "-6.8687027",
            "-6.8746103",
            "-7.2886840",
            "-6.3246534",
            "-5.8453229",
            "-5.4748703",
            "-5.9684308",
            "-7.6164394",
            "-8.4734087",
            "-7.3060927",
            "-7.1389186",
            "-7.7303251",
            "-6.9203854",
            "-7.5083704",
            "-8.4045021",
            "-5.6059625",
            "-5.9710574",
            "-8.7223887",
            "-6.8868639",
            "-7.1406750",
            "-7.5237944",
            "-7.8102469",
            "-5.6788816",
            "-6.9650516",
            "-8.4366720",
            "-6.3898308",
            "-5.9949775",
            "-7.3031391",
            "-7.7843317",
            "-6.6995692",
            "-7.1881407",
            "-6.5056543",
            "-8.1803686",
            "-7.8378190",
            "-7.6363494",
            "-6.3124052",
            "-6.9375503",
            "-7.5556293",
            "-6.6326257",
            "-7.2654621",
            "-5.5367051",
            "-5.7372653"
          ],
          "expected": [
            "-6.5030332",
            "-6.4949686",
            "-6.9126138",
            "-7.3400991",
            "-7.9584852",
            "-6.2368546",
            "-6.9004214",
            "-8.2364212",
            "-6.8687027",
            "-6.8746103",
            "-7.2886840",
            "-6.3246534",
            "-5.8453229",
            "-5.4748703",
            "-5.9684308",
            "-7.6164394",
            "-8.4734087",
            "-7.3060927",
            "-7.1389186",
            "-7.7303251",
            "-6.9203854",
            "-7.5083704",
            "-8.4045021",
            "-5.6059625",
            "-5.9710574",
            "-8.7223887",
            "-6.8868639",
            "-7.1406750",
            "-7.5237944",
            "-7.8102469",
            "-5.6788816",
            "-6.9650516",
            "-8.4366720",
            "-6.3898308",
            "-5.9949775",
            "-7.3031391",
            "-7.7843317",
            "-6.6995692",
            "-7.1881407",
            "-6.5056543",
            "-8.1803686",
            "-7.8378190",
            "-7.6363494",
            "-6.3124052",
            "-6.9375503",
            "-7.5556293",
            "-6.6326257",
            "-7.2654621",
            "-5.5367051",
            "-5.7372653"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "-0.6564817",
            "-1.8908515",
            "-3.2576981",
            "-2.3549409",
            "-1.9937964",
            "-0.7757573",
            "-1.5998564",
            "0.2601640",
            "-2.1794886",
            "0.9520261",
            "-1.0022842",
            "-0.9357731",
            "-1.1337255",
            "-0.8824073",
            "-0.4451082",
            "-0.5592622",
            "-1.3081014",
            "-1.1048401",
            "-2.4095163",
            "-0.9062770",
            "-1.5355440",
            "-0.1860984",
            "-0.2076440",
            "-0.6397941",
            "-2.9821212",
            "-0.1771712",
            "-0.1495293",
            "-1.4712280",
            "-0.9379075",
            "-1.5849840",
            "-2.8166507",
            "-0.6968768",
            "-2.7992689",
            "-1.8301785",
            "1.4187472",
            "0.0144747",
            "-1.3724964",
            "-1.8776709",
            "-1.6074237",
            "0.0837776",
            "-2.4359758",
            "0.0861904",
            "-2.0896286",
            "0.9953835",
            "-0.6438667",
            "-0.2332262",
            "-1.7481647",
            "-3.0155283",
            "-0.4431939",
            "-0.8117940"
          ],
          "expected": [
            "-0.6564817",
            "-1.8908515",
            "-3.2576981",
            "-2.3549409",
            "-1.9937964",
            "-0.7757573",
            "-1.5998564",
            "0.2601640",
            "-2.1794886",
            "0.9520261",
            "-1.0022842",
            "-0.9357731",
            "-1.1337255",
            "-0.8824073",
            "-0.4451082",
            "-0.5592622",
            "-1.3081014",
            "-1.1048401",
            "-2.4095163",
            "-0.9062770",
            "-1.5355440",
            "-0.1860984",
            "-0.2076440",
            "-0.6397941",
            "-2.9821212",
            "-0.1771712",
            "-0.1495293",
            "-1.4712280",
            "-0.9379075",
            "-1.5849840",
            "-2.8166507",
            "-0.6968768",
            "-2.7992689",
            "-1.8301785",
            "1.4187472",
            "0.0144747",
            "-1.3724964",
            "-1.8776709",
            "-1.6074237",
            "0.0837776",
            "-2.4359758",
            "0.0861904",
            "-2.0896286",
            "0.9953835",
            "-0.6438667",
            "-0.2332262",
            "-1.7481647",
            "-3.0155283",
            "-0.4431939",
            "-0.8117940"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "5.6169193",
            "7.6093699",
            "8.3588554",
            "5.4966968",
            "7.6044190",
            "7.9977526",
            "5.9718567",
            "6.7647842",
            "7.1379745",
            "7.2524603",
            "6.0726061",
            "4.9340768",
            "8.7219613",
            "5.9027320",
            "5.2547487",
            "8.4397849",
            "5.7935647",
            "5.5534370",
            "6.6073776",
            "7.3484449",
            "7.7132080",
            "6.4365709",
            "6.3119243",
            "6.9524313",
            "4.4484089",
            "6.9012291",
            "9.5352708",
            "7.8938215",
            "7.3214806",
            "6.0716639",
            "7.3142626",
            "6.9307391",
            "7.3863155",
            "7.1409932",
            "9.7776102",
            "7.1453874",
            "7.5653883",
            "7.4273612",
            "8.3463367",
            "7.3416985",
            "7.7002884",
            "7.1728479",
            "6.9074880",
            "6.4294585",
            "6.7841842",
            "5.8870329",
            "6.3084967",
            "6.7618691",
            "7.9043062",
            "8.2437501"
          ],
          "expected": [
            "5.6169193",
            "7.6093699",
            "8.3588554",
            "5.4966968",
            "7.6044190",
            "7.9977526",
            "5.9718567",
            "6.7647842",
            "7.1379745",
            "7.2524603",
            "6.0726061",
            "4.9340768",
            "8.7219613",
            "5.9027320",
            "5.2547487",
            "8.4397849",
            "5.7935647",
            "5.5534370",
            "6.6073776",
            "7.3484449",
            "7.7132080",
            "6.4365709",
            "6.3119243",
            "6.9524313",
            "4.4484089",
            "6.9012291",
            "9.5352708",
            "7.8938215",
            "7.3214806",
            "6.0716639",
            "7.3142626",
            "6.9307391",
            "7.3863155",
            "7.1409932",
            "9.7776102",
            "7.1453874",
            "7.5653883",
            "7.4273612",
            "8.3463367",
            "7.3416985",
            "7.7002884",
            "7.1728479",
            "6.9074880",
            "6.4294585",
            "6.7841842",
            "5.8870329",
            "6.3084967",
            "6.7618691",
            "7.9043062",
            "8.2437501"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "5.1961986",
            "4.8290237",
            "4.3287807",
            "4.0660927",
            "4.3039898",
            "4.3804810",
            "5.6039147",
            "4.0537861",
            "2.7868758",
            "5.3218863",
            "4.2255133",
            "5.5594989",
            "4.5218530",
            "5.4442331",
            "5.7700799",
            "3.9373248",
            "4.6602822",
            "4.8303597",
            "4.6630082",
            "5.3079979",
            "6.7008813",
            "5.5403750",
            "4.8950058",
            "7.6343189",
            "5.4806341",
            "4.1985241",
            "6.6004664",
            "5.5822011",
            "5.0635850",
            "6.2028574",
            "6.7715684",
            "5.9852021",
            "5.7977473",
            "5.1518883",
            "3.2740733",
            "6.5648789",
            "4.5954135",
            "5.9393858",
            "4.0485083",
            "5.2990201",
            "4.1390568",
            "4.3552182",
            "5.7396891",
            "5.1025075",
            "6.0711215",
            "5.9552658",
            "6.1060182",
            "4.5880501",
            "4.1622177",
            "5.7457149"
          ],
          "expected": [
            "5.1961986",
            "4.8290237",
            "4.3287807",
            "4.0660927",
            "4.3039898",
            "4.3804810",
            "5.6039147",
            "4.0537861",
            "2.7868758",
            "5.3218863",
            "4.2255133",
            "5.5594989",
            "4.5218530",
            "5.4442331",
            "5.7700799",
            "3.9373248",
            "4.6602822",
            "4.8303597",
            "4.6630082",
            "5.3079979",
            "6.7008813",
            "5.5403750",
            "4.8950058",
            "7.6343189",
            "5.4806341",
            "4.1985241",
            "6.6004664",
            "5.5822011",
            "5.0635850",
            "6.2028574",
            "6.7715684",
            "5.9852021",
            "5.7977473",
            "5.1518883",
            "3.2740733",
            "6.5648789",
            "4.5954135",
            "5.9393858",
            "4.0485083",
            "5.2990201",
            "4.1390568",
            "4.3552182",
            "5.7396891",
            "5.1025075",
            "6.0711215",
            "5.9552658",
            "6.1060182",
            "4.5880501",
            "4.1622177",
            "5.7457149"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "-12.9581458",
            "-8.7504741",
            "-7.5573720",
            "-5.8606896",
            "-11.9326775",
            "-8.4144826",
            "-6.1639680",
            "-7.3159935",
            "-7.1388370",
            "-4.8399792",
            "-16.9636508",
            "-6.3014221",
            "-11.4928992",
            "-4.8493215",
            "-10.9355716",
            "-5.3769166",
            "-5.1033721",
            "-10.1237354",
            "-13.5068661",
            "-11.6345961",
            "-12.1543569",
            "-6.0456840",
            "-15.2717144",
            "-3.0975276",
            "-15.2781931",
            "-12.4171820",
            "-13.4540963",
            "-2.9464788",
            "-10.7605201",
            "-9.6261648",
            "-4.5728735",
            "-10.6654247",
            "-3.9471888",
            "-6.8782557",
            "-12.0349294",
            "-8.3678101",
            "-13.6493367",
            "-2.5902957",
            "-6.2370173",
            "-9.5833966",
            "-6.6878981",
            "-8.0668374",
            "-11.3099541",
            "-9.2463844",
            "-8.5647728",
            "-9.8037485",
            "-8.3848152",
            "-5.5194557",
            "-15.2153422",
            "-4.2756514"
          ],
          "expected": [
            "-12.9581458",
            "-8.7504741",
            "-7.5573720",
            "-5.8606896",
            "-11.9326775",
            "-8.4144826",
            "-6.1639680",
            "-7.3159935",
            "-7.1388370",
            "-4.8399792",
            "-16.9636508",
            "-6.3014221",
            "-11.4928992",
            "-4.8493215",
            "-10.9355716",
            "-5.3769166",
            "-5.1033721",
            "-10.1237354",
            "-13.5068661",
            "-11.6345961",
            "-12.1543569",
            "-6.0456840",
            "-15.2717144",
            "-3.0975276",
            "-15.2781931",
            "-12.4171820",
            "-13.4540963",
            "-2.9464788",
            "-10.7605201",
            "-9.6261648",
            "-4.5728735",
            "-10.6654247",
            "-3.9471888",
            "-6.8782557",
            "-12.0349294",
            "-8.3678101",
            "-13.6493367",
            "-2.5902957",
            "-6.2370173",
            "-9.5833966",
            "-6.6878981",
            "-8.0668374",
            "-11.3099541",
            "-9.2463844",
            "-8.5647728",
            "-9.8037485",
            "-8.3848152",
            "-5.5194557",
            "-15.2153422",
            "-4.2756514"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "1.1356357",
            "1.0154304",
            "0.1013410",
            "2.4292811",
            "2.2907552",
            "0.8513050",
            "1.6827597",
            "1.5134414",
            "2.6937098",
            "1.7865165",
            "2.0351488",
            "2.9157476",
            "-0.9207215",
            "1.8085526",
            "3.6933627",
            "2.8474170",
            "1.9099048",
            "1.2033855",
            "0.1251826",
            "1.7792090",
            "3.8358261",
            "2.6324951",
            "2.1938287",
            "1.9762711",
            "1.5362758",
            "2.0618947",
            "2.1087771",
            "2.2619804",
            "1.7679336",
            "2.1077904",
            "1.1970178",
            "1.2288678",
            "1.9604089",
            "2.3625102",
            "1.9489520",
            "2.3473308",
            "1.6827136",
            "1.9020588",
            "3.6937094",
            "1.4962898",
            "2.0542180",
            "2.4781678",
            "0.6424490",
            "0.7719191",
            "2.2389121",
            "1.5882736",
            "3.3023196",
            "3.0354968",
            "2.7357625",
            "2.6801824"
          ],
          "expected": [
            "1.1356357",
            "1.0154304",
            "0.1013410",
            "2.4292811",
            "2.2907552",
            "0.8513050",
            "1.6827597",
            "1.5134414",
            "2.6937098",
            "1.7865165",
            "2.0351488",
            "2.9157476",
            "-0.9207215",
            "1.8085526",
            "3.6933627",
            "2.8474170",
            "1.9099048",
            "1.2033855",
            "0.1251826",
            "1.7792090",
            "3.8358261",
            "2.6324951",
            "2.1938287",
            "1.9762711",
            "1.5362758",
            "2.0618947",
            "2.1087771",
            "2.2619804",
            "1.7679336",
            "2.1077904",
            "1.1970178",
            "1.2288678",
            "1.9604089",
            "2.3625102",
            "1.9489520",
            "2.3473308",
            "1.6827136",
            "1.9020588",
            "3.6937094",
            "1.4962898",
            "2.0542180",
            "2.4781678",
            "0.6424490",
            "0.7719191",
            "2.2389121",
            "1.5882736",
            "3.3023196",
            "3.0354968",
            "2.7357625",
            "2.6801824"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "8.2438617",
            "5.6802323",
            "5.0850944",
            "6.7631738",
            "7.6325176",
            "0.7871157",
            "4.5600509",
            "0.7406532",
            "6.7842625",
            "6.0372564",
            "5.9897730",
            "11.8924119",
            "5.7246715",
            "2.6096287",
            "7.0923402",
            "3.9074906",
            "5.9680193",
            "3.6758848",
            "7.6687051",
            "13.2894047",
            "7.4318429",
            "1.6043296",
            "6.9277304",
            "11.1896961",
            "5.1257465",
            "9.3516596",
            "-2.6686679",
            "3.6920214",
            "6.1266818",
            "13.2681450",
            "10.8154465",
            "7.4429090",
            "3.2152925",
            "7.7049541",
            "5.8415855",
            "-2.9233524",
            "7.0069970",
            "7.4255059",
            "4.6124099",
            "8.1998546",
            "13.3133645",
            "-1.3102167",
            "1.0135019",
            "2.7752426",
            "7.5202763",
            "4.8057394",
            "0.5515864",
            "5.3492944",
            "5.0249453",
            "5.8136134"
          ],
          "expected": [
            "8.2438617",
            "5.6802323",
            "5.0850944",
            "6.7631738",
            "7.6325176",
            "0.7871157",
            "4.5600509",
            "0.7406532",
            "6.7842625",
            "6.0372564",
            "5.9897730",
            "11.8924119",
            "5.7246715",
            "2.6096287",
            "7.0923402",
            "3.9074906",
            "5.9680193",
            "3.6758848",
            "7.6687051",
            "13.2894047",
            "7.4318429",
            "1.6043296",
            "6.9277304",
            "11.1896961",
            "5.1257465",
            "9.3516596",
            "-2.6686679",
            "3.6920214",
            "6.1266818",
            "13.2681450",
            "10.8154465",
            "7.4429090",
            "3.2152925",
            "7.7049541",
            "5.8415855",
            "-2.9233524",
            "7.0069970",
            "7.4255059",
            "4.6124099",
            "8.1998546",
            "13.3133645",
            "-1.3102167",
            "1.0135019",
            "2.7752426",
            "7.5202763",
            "4.8057394",
            "0.5515864",
            "5.3492944",
            "5.0249453",
            "5.8136134"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "11.5611610",
            "-0.5718034",
            "3.0617058",
            "0.0437826",
            "5.5447355",
            "7.0100371",
            "1.5811414",
            "0.7414726",
            "12.8438060",
            "8.8700302",
            "7.8078307",
            "9.8831288",
            "4.9923909",
            "8.2505636",
            "5.7917393",
            "9.9487774",
            "9.3531339",
            "4.3895145",
            "1.8118635",
            "1.3321791",
            "6.2304696",
            "9.9162839",
            "0.8771186",
            "8.8636645",
            "5.0465826",
            "2.7522247",
            "6.6550790",
            "1.6449978",
            "2.7116783",
            "2.5889229",
            "10.8543967",
            "10.0779096",
            "3.9799576",
            "3.9400371",
            "6.4229581",
            "5.3822178",
            "4.3692300",
            "8.7415267",
            "2.6201310",
            "4.4420135",
            "2.2656724",
            "7.2079542",
            "2.4644318",
            "6.1583994",
            "3.5292959",
            "5.5111435",
            "3.9172807",
            "0.8484263",
            "7.4196532",
            "4.4268212"
          ],
          "expected": [
            "11.5611610",
            "-0.5718034",
            "3.0617058",
            "0.0437826",
            "5.5447355",
            "7.0100371",
            "1.5811414",
            "0.7414726",
            "12.8438060",
            "8.8700302",
            "7.8078307",
            "9.8831288",
            "4.9923909",
            "8.2505636",
            "5.7917393",
            "9.9487774",
            "9.3531339",
            "4.3895145",
            "1.8118635",
            "1.3321791",
            "6.2304696",
            "9.9162839",
            "0.8771186",
            "8.8636645",
            "5.0465826",
            "2.7522247",
            "6.6550790",
            "1.6449978",
            "2.7116783",
            "2.5889229",
            "10.8543967",
            "10.0779096",
            "3.9799576",
            "3.9400371",
            "6.4229581",
            "5.3822178",
            "4.3692300",
            "8.7415267",
            "2.6201310",
            "4.4420135",
            "2.2656724",
            "7.2079542",
            "2.4644318",
            "6.1583994",
            "3.5292959",
            "5.5111435",
            "3.9172807",
            "0.8484263",
            "7.4196532",
            "4.4268212"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "-1.0907196",
            "-2.7908080",
            "-2.6430432",
            "-2.7530598",
            "-1.0932120",
            "-1.7220507",
            "-2.2843802",
            "-1.3125773",
            "-3.2376937",
            "-1.2352493",
            "-2.2659030",
            "-0.9960246",
            "-3.3492344",
            "-2.9671894",
            "-1.0199241",
            "-3.4855684",
            "-1.9531790",
            "-0.3449580",
            "-2.4946866",
            "-2.9275263",
            "-2.0706070",
            "-3.1540401",
            "-1.5638049",
            "-1.4351611",
            "-2.3839135",
            "-0.3029919",
            "-1.4817415",
            "-3.1596615",
            "-0.3921914",
            "-0.7901341",
            "-1.6320761",
            "-3.5786439",
            "-3.6223892",
            "-0.0022416",
            "-1.3001673",
            "-4.8076749",
            "-2.4861379",
            "-2.2849317",
            "-2.8569551",
            "-3.3346843",
            "-1.7084758",
            "-2.0675252",
            "-1.1807369",
            "-1.7745059",
            "-2.3361375",
            "-2.2597437",
            "-2.3740440",
            "-2.3791098",
            "-1.7898729",
            "-1.7757266"
          ],
          "expected": [
            "-1.0907196",
            "-2.7908080",
            "-2.6430432",
            "-2.7530598",
            "-1.0932120",
            "-1.7220507",
            "-2.2843802",
            "-1.3125773",
            "-3.2376937",
            "-1.2352493",
            "-2.2659030",
            "-0.9960246",
            "-3.3492344",
            "-2.9671894",
            "-1.0199241",
            "-3.4855684",
            "-1.9531790",
            "-0.3449580",
            "-2.4946866",
            "-2.9275263",
            "-2.0706070",
            "-3.1540401",
            "-1.5638049",
            "-1.4351611",
            "-2.3839135",
            "-0.3029919",
            "-1.4817415",
            "-3.1596615",
            "-0.3921914",
            "-0.7901341",
            "-1.6320761",
            "-3.5786439",
            "-3.6223892",
            "-0.0022416",
            "-1.3001673",
            "-4.8076749",
            "-2.4861379",
            "-2.2849317",
            "-2.8569551",
            "-3.3346843",
            "-1.7084758",
            "-2.0675252",
            "-1.1807369",
            "-1.7745059",
            "-2.3361375",
            "-2.2597437",
            "-2.3740440",
            "-2.3791098",
            "-1.7898729",
            "-1.7757266"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "-9.1632848",
            "-8.0932183",
            "-8.2169843",
            "-6.9688899",
            "-6.6935186",
            "-5.9639938",
            "-7.0472201",
            "-8.4409602",
            "-7.0134045",
            "-7.9827807",
            "-6.3217546",
            "-8.7216955",
            "-6.2298067",
            "-7.6218833",
            "-6.0814625",
            "-7.4696343",
            "-6.3767680",
            "-9.4647360",
            "-6.5925732",
            "-6.8595885",
            "-6.6592796",
            "-7.5738302",
            "-6.4035629",
            "-5.7299187",
            "-7.1594244",
            "-7.4927122",
            "-5.8103371",
            "-6.1525406",
            "-8.7993569",
            "-5.4403604",
            "-6.7053286",
            "-7.5555287",
            "-8.0398299",
            "-6.1806239",
            "-6.4094817",
            "-5.6889961",
            "-5.8802826",
            "-5.5782482",
            "-6.5875811",
            "-6.9016274",
            "-5.9019831",
            "-9.5112221",
            "-7.7974899",
            "-5.9396777",
            "-7.7865569",
            "-7.4809804",
            "-6.8261633",
            "-9.2396653",
            "-6.4512876",
            "-10.1562027"
          ],
          "expected": [
            "-9.1632848",
            "-8.0932183",
            "-8.2169843",
            "-6.9688899",
            "-6.6935186",
            "-5.9639938",
            "-7.0472201",
            "-8.4409602",
            "-7.0134045",
            "-7.9827807",
            "-6.3217546",
            "-8.7216955",
            "-6.2298067",
            "-7.6218833",
            "-6.0814625",
            "-7.4696343",
            "-6.3767680",
            "-9.4647360",
            "-6.5925732",
            "-6.8595885",
            "-6.6592796",
            "-7.5738302",
            "-6.4035629",
            "-5.7299187",
            "-7.1594244",
            "-7.4927122",
            "-5.8103371",
            "-6.1525406",
            "-8.7993569",
            "-5.4403604",
            "-6.7053286",
            "-7.5555287",
            "-8.0398299",
            "-6.1806239",
            "-6.4094817",
            "-5.6889961",
            "-5.8802826",
            "-5.5782482",
            "-6.5875811",
            "-6.9016274",
            "-5.9019831",
            "-9.5112221",
            "-7.7974899",
            "-5.9396777",
            "-7.7865569",
            "-7.4809804",
            "-6.8261633",
            "-9.2396653",
            "-6.4512876",
            "-10.1562027"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "3.8386212",
            "1.5517717",
            "3.7932322",
            "-2.4714054",
            "3.7990717",
            "-0.9675150",
            "-1.2467607",
            "4.0689858",
            "-4.2217555",
            "-0.5323937",
            "1.8922175",
            "0.2061935",
            "0.4140989",
            "0.1556990",
            "5.8158892",
            "5.6811821",
            "1.5767196",
            "3.9041828",
            "7.1671280",
            "-0.6250088",
            "3.9198953",
            "0.5529741",
            "0.1854655",
            "3.7407258",
            "0.6714955",
            "5.0870532",
            "0.6340952",
            "-1.5474959",
            "5.7387837",
            "0.6776302",
            "3.0649866",
            "3.1315180",
            "-1.1112467",
            "6.7510368",
            "-2.5909873",
            "0.8328833",
            "-3.1506818",
            "4.1064053",
            "-3.5891591",
            "3.7524407",
            "2.7916769",
            "1.3977811",
            "2.9032635",
            "1.2844988",
            "-2.5583479",
            "1.1650773",
            "-5.2022111",
            "-1.4483053",
            "3.9461537",
            "0.3027375"
          ],
          "expected": [
            "3.8386212",
            "1.5517717",
            "3.7932322",
            "-2.4714054",
            "3.7990717",
            "-0.9675150",
            "-1.2467607",
            "4.0689858",
            "-4.2217555",
            "-0.5323937",
            "1.8922175",
            "0.2061935",
            "0.4140989",
            "0.1556990",
            "5.8158892",
            "5.6811821",
            "1.5767196",
            "3.9041828",
            "7.1671280",
            "-0.6250088",
            "3.9198953",
            "0.5529741",
            "0.1854655",
            "3.7407258",
            "0.6714955",
            "5.0870532",
            "0.6340952",
            "-1.5474959",
            "5.7387837",
            "0.6776302",
            "3.0649866",
            "3.1315180",
            "-1.1112467",
            "6.7510368",
            "-2.5909873",
            "0.8328833",
            "-3.1506818",
            "4.1064053",
            "-3.5891591",
            "3.7524407",
            "2.7916769",
            "1.3977811",
            "2.9032635",
            "1.2844988",
            "-2.5583479",
            "1.1650773",
            "-5.2022111",
            "-1.4483053",
            "3.9461537",
            "0.3027375"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "-8.3425732",
            "-8.2706674",
            "-9.7925149",
            "-8.8848785",
            "-10.7862103",
            "-10.2166917",
            "-8.4705284",
            "-8.5964948",
            "-8.9032519",
            "-8.7131946",
            "-7.4338360",
            "-8.9412450",
            "-12.0273237",
            "-8.4998922",
            "-10.0117449",
            "-9.7469860",
            "-7.5176159",
            "-8.6576449",
            "-10.3552265",
            "-9.5856589",
            "-10.2846409",
            "-7.6932334",
            "-9.3700375",
            "-10.1549671",
            "-9.7775060",
            "-7.5528326",
            "-9.3633454",
            "-10.9432813",
            "-8.4206794",
            "-8.2217870",
            "-8.7624253",
            "-10.5127872",
            "-9.5885576",
            "-7.3995601",
            "-7.8992052",
            "-9.4737695",
            "-8.7445201",
            "-10.7436896",
            "-9.4648305",
            "-9.0723835",
            "-9.2734584",
            "-11.2305664",
            "-10.4952467",
            "-9.0662729",
            "-8.3664668",
            "-9.3684058",
            "-9.6159820",
            "-10.2844179",
            "-8.7963113",
            "-8.0543723"
          ],
          "expected": [
            "-8.3425732",
            "-8.2706674",
            "-9.7925149",
            "-8.8848785",
            "-10.7862103",
            "-10.2166917",
            "-8.4705284",
            "-8.5964948",
            "-8.9032519",
            "-8.7131946",
            "-7.4338360",
            "-8.9412450",
            "-12.0273237",
            "-8.4998922",
            "-10.0117449",
            "-9.7469860",
            "-7.5176159",
            "-8.6576449",
            "-10.3552265",
            "-9.5856589",
            "-10.2846409",
            "-7.6932334",
            "-9.3700375",
            "-10.1549671",
            "-9.7775060",
            "-7.5528326",
            "-9.3633454",
            "-10.9432813",
            "-8.4206794",
            "-8.2217870",
            "-8.7624253",
            "-10.5127872",
            "-9.5885576",
            "-7.3995601",
            "-7.8992052",
            "-9.4737695",
            "-8.7445201",
            "-10.7436896",
            "-9.4648305",
            "-9.0723835",
            "-9.2734584",
            "-11.2305664",
            "-10.4952467",
            "-9.0662729",
            "-8.3664668",
            "-9.3684058",
            "-9.6159820",
            "-10.2844179",
            "-8.7963113",
            "-8.0543723"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "-5.4452853",
            "-3.5082696",
            "-7.9322233",
            "-7.2779978",
            "-4.9480314",
            "-2.6420532",
            "-4.4678477",
            "-4.2256495",
            "-4.5824150",
            "-8.3207198",
            "-11.6079991",
            "-9.8063476",
            "-8.6479844",
            "-10.6978096",
            "-9.4813721",
            "-9.1837109",
            "-7.0426949",
            "-7.3752256",
            "-1.9672802",
            "-1.2263921",
            "-6.5212817",
            "-8.5297471",
            "-8.2268314",
            "-12.4005933",
            "-9.2168680",
            "-4.3840809",
            "-7.6405171",
            "-3.4793320",
            "-6.8527348",
            "-13.2865147",
            "-3.1890149",
            "-4.5886746",
            "0.7719627",
            "1.4066447",
            "-7.5211206",
            "-4.2493091",
            "-0.4984656",
            "-2.4245756",
            "-5.0602666",
            "-4.2785792",
            "-6.3196399",
            "-6.3632158",
            "-5.0784363",
            "-2.3169347",
            "-9.1761830",
            "-4.9837301",
            "-3.1550448",
            "-5.6101654",
            "-3.2164824",
            "-7.0814498"
          ],
          "expected": [
            "-5.4452853",
            "-3.5082696",
            "-7.9322233",
            "-7.2779978",
            "-4.9480314",
            "-2.6420532",
            "-4.4678477",
            "-4.2256495",
            "-4.5824150",
            "-8.3207198",
            "-11.6079991",
            "-9.8063476",
            "-8.6479844",
            "-10.6978096",
            "-9.4813721",
            "-9.1837109",
            "-7.0426949",
            "-7.3752256",
            "-1.9672802",
            "-1.2263921",
            "-6.5212817",
            "-8.5297471",
            "-8.2268314",
            "-12.4005933",
            "-9.2168680",
            "-4.3840809",
            "-7.6405171",
            "-3.4793320",
            "-6.8527348",
            "-13.2865147",
            "-3.1890149",
            "-4.5886746",
            "0.7719627",
            "1.4066447",
            "-7.5211206",
            "-4.2493091",
            "-0.4984656",
            "-2.4245756",
            "-5.0602666",
            "-4.2785792",
            "-6.3196399",
            "-6.3632158",
            "-5.0784363",
            "-2.3169347",
            "-9.1761830",
            "-4.9837301",
            "-3.1550448",
            "-5.6101654",
            "-3.2164824",
            "-7.0814498"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "3.8640759",
            "4.6146366",
            "4.9986871",
            "4.2427288",
            "4.9137808",
            "5.5163102",
            "3.6803017",
            "5.4828027",
            "4.6836313",
            "4.8296046",
            "4.8783640",
            "2.6984985",
            "5.1704464",
            "3.8870747",
            "7.1344764",
            "5.7144869",
            "4.2733442",
            "7.0501214",
            "4.8667678",
            "5.8633630",
            "4.1259106",
            "5.7198199",
            "5.5362524",
            "6.1191069",
            "4.8445551",
            "5.4339329",
            "5.9464620",
            "3.6538946",
            "3.9244720",
            "3.7410201",
            "5.5750537",
            "3.7439346",
            "4.3762868",
            "4.2814867",
            "6.3109154",
            "2.7330185",
            "4.7933955",
            "3.5565756",
            "4.9904559",
            "6.9255316",
            "5.2933514",
            "7.1460572",
            "4.8525634",
            "5.8565168",
            "6.0179241",
            "5.1815254",
            "5.2117572",
            "6.0440414",
            "3.9416613",
            "3.4050526"
          ],
          "expected": [
            "3.8640759",
            "4.6146366",
            "4.9986871",
            "4.2427288",
            "4.9137808",
            "5.5163102",
            "3.6803017",
            "5.4828027",
            "4.6836313",
            "4.8296046",
            "4.8783640",
            "2.6984985",
            "5.1704464",
            "3.8870747",
            "7.1344764",
            "5.7144869",
            "4.2733442",
            "7.0501214",
            "4.8667678",
            "5.8633630",
            "4.1259106",
            "5.7198199",
            "5.5362524",
            "6.1191069",
            "4.8445551",
            "5.4339329",
            "5.9464620",
            "3.6538946",
            "3.9244720",
            "3.7410201",
            "5.5750537",
            "3.7439346",
            "4.3762868",
            "4.2814867",
            "6.3109154",
            "2.7330185",
            "4.7933955",
            "3.5565756",
            "4.9904559",
            "6.9255316",
            "5.2933514",
            "7.1460572",
            "4.8525634",
            "5.8565168",
            "6.0179241",
            "5.1815254",
            "5.2117572",
            "6.0440414",
            "3.9416613",
            "3.4050526"
          ],
          "passed": true,
          "precision": 7
        },
        {
          "actual": [
            "0.8907997",
            "2.8487088",
            "4.1838619",
            "1.7783858",
            "4.6314329",
            "2.6629009",
            "3.7661539",
            "1.3405230",
            "2.3396554",
            "1.2820793",
            "4.1713162",
            "0.9636988",
            "1.3794619",
            "2.6641150",
            "2.6082925",
            "1.4298928",
            "2.2633731",
            "3.1458994",
            "0.1168996",
            "-0.0111219",
            "1.1993543",
            "2.3283008",
            "4.0017349",
            "2.7552175",
            "2.7238023",
            "3.2279433",
            "1.1715894",
            "0.8059352",
            "3.1242517",
            "1.7951196",
            "1.1227507",
            "2.9836756",
            "2.5136088",
            "1.1123306",
            "0.7406661",
            "2.7174934",
            "1.0199495",
            "1.2160782",
            "3.6776211",
            "1.5927628",
            "2.3443166",
            "1.4925017",
            "2.7438374",
            "3.0725086",
            "2.1856293",
            "1.9578353",
            "1.5948239",
            "2.6625420",
            "5.2557956",
            "1.6615630"
          ],
          "expected": [
            "0.8907997",
            "2.8487088",
            "4.1838619",
            "1.7783858",
            "4.6314329",
            "2.6629009",
            "3.7661539",
            "1.3405230",
            "2.3396554",
            "1.2820793",
            "4.1713162",
            "0.9636988",
            "1.3794619",
            "2.6641150",
            "2.6082925",
            "1.4298928",
            "2.2633731",
            "3.1458994",
            "0.1168996",
            "-0.0111219",
            "1.1993543",
            "2.3283008",
            "4.0017349",
            "2.7552175",
            "2.7238023",
            "3.2279433",
            "1.1715894",
            "0.8059352",
            "3.1242517",
            "1.7951196",
            "1.1227507",
            "2.9836756",
            "2.5136088",
            "1.1123306",
            "0.7406661",
            "2.7174934",
            "1.0199495",
            "1.2160782",
            "3.6776211",
            "1.5927628",
            "2.3443166",
            "1.4925017",
            "2.7438374",
            "3.0725086",
            "2.1856293",
            "1.9578353",
            "1.5948239",
            "2.6625420",
            "5.2557956",
            "1.6615630"
          ],
          "passed": true,
          "precision": 7
        }
      ]
    },
    "prior_shift": {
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
    "sampler_metadata": {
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
      "artifact": "229873b5509c5be646de8d1778607555357e5697",
      "barber_example:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "barber_example:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "beta:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "beta:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "beta_cdf:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "beta_cdf:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "bounds:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "convergence:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "convergence:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "credible_interval:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "credible_interval:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "evidence:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "evidence:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "gamma:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "gamma:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "gamma_cdf:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "gamma_cdf:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "mh:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "mh:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "misfit:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "moments:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "moments:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "normal:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "normal:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "numerics:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "prediction:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "prediction:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "prior_shift:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "sampler_metadata:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9"
    },
    "controls": 25,
    "frozen": {
      "barber_example:known": 24,
      "barber_example:second_route": 24,
      "beta:known": 24,
      "beta:second_route": 24,
      "beta_cdf:known": 24,
      "beta_cdf:second_route": 24,
      "bounds:known": 24,
      "convergence:known": 24,
      "convergence:second_route": 24,
      "credible_interval:known": 24,
      "credible_interval:second_route": 24,
      "evidence:known": 24,
      "evidence:second_route": 24,
      "gamma:known": 24,
      "gamma:second_route": 24,
      "gamma_cdf:known": 24,
      "gamma_cdf:second_route": 24,
      "mh:known": 24,
      "mh:second_route": 24,
      "misfit:known": 24,
      "moments:known": 24,
      "moments:second_route": 24,
      "normal:known": 24,
      "normal:second_route": 24,
      "numerics:known": 24,
      "prediction:known": 24,
      "prediction:second_route": 24,
      "prior_shift:known": 24,
      "sampler_metadata:known": 24
    },
    "positive": 26,
    "receipts": 27
  },
  "printed_values": [
    {
      "found": true,
      "location": "Bolstad chapter 16, Example 28: Archie's beta(14.4, 9.6) prior and 25 of 100 voters give the posterior beta(39.4, 84.60), printed in one passage with its prior and data.",
      "quote_sha256": "d035d37255673488cb2cb402477e922984d0875615435701c0be265096375541",
      "rule": "beta",
      "source": "bolstad-14",
      "values": [
        "39.4",
        "84.60"
      ]
    },
    {
      "found": true,
      "location": "Bolstad chapter 10, Example 17, p. 188: eight weeks' counts and Aretha's positive uniform prior give her gamma(27,8) posterior, printed in one sentence with the counts.",
      "quote_sha256": "d1cdb3e894ffbfdb15b047eb87d75995fcc771eda7db80d0aaefcb32f0fd096b",
      "rule": "gamma",
      "source": "bolstad-17",
      "values": [
        "8",
        "27"
      ]
    },
    {
      "found": true,
      "location": "Bolstad chapter 16, Example 29: Andrea's normal(8.5, .7^2) prior, known variance 1 and five measurements of mean 5.45 give the posterior mean 6.334, printed in one passage (its standard deviation, .3769, is lost to the conversion as .376g); five observations of 5.45 encode the sample mean.",
      "quote_sha256": "4fde4b03f609599cb5e13e0e376c00d91f4ab4eb0b323483339b1fba03af009c",
      "rule": "normal",
      "source": "bolstad-20",
      "values": [
        "6.334"
      ]
    },
    {
      "found": true,
      "location": "Barber section 9.1.4, equation 9.1.31: a flat prior with N_H = 2 and N_T = 8 (heads, tails) gives the printed I_0.5(N_H + 1, N_T + 1) = 0.9673 (the source's own N + 1, so a = 3, b = 9).",
      "quote_sha256": "d3e4256533c7554093fc3888c3cf9100a2a8995665487e0f90cc34df1843af5b",
      "rule": "barber_example",
      "source": "barber-beta",
      "values": [
        "0.9673"
      ]
    },
    {
      "found": true,
      "location": "Bolstad Table 8.2, p. 152: Anna's posterior's mean, printed with its parameters.",
      "quote_sha256": "bd83f6da36dba26c11976e3ffda86564a34bc2e8f5d9fd152e7b2b137a5739b4",
      "rule": "moments",
      "source": "bolstad-14",
      "values": [
        ".248"
      ]
    },
    {
      "found": true,
      "location": "Bolstad Table 8.2, p. 152: Anna's posterior's standard deviation, printed with its parameters.",
      "quote_sha256": "bd83f6da36dba26c11976e3ffda86564a34bc2e8f5d9fd152e7b2b137a5739b4",
      "rule": "moments",
      "source": "bolstad-14",
      "values": [
        ".039"
      ]
    },
    {
      "found": true,
      "location": "Bolstad Table 8.2, p. 152: Anna's posterior median, printed with its parameters.",
      "quote_sha256": "bd83f6da36dba26c11976e3ffda86564a34bc2e8f5d9fd152e7b2b137a5739b4",
      "rule": "credible_interval",
      "source": "bolstad-14",
      "values": [
        ".247"
      ]
    },
    {
      "found": true,
      "location": "Bolstad Table 8.2, p. 152: Bart's posterior's mean, printed with its parameters.",
      "quote_sha256": "bd83f6da36dba26c11976e3ffda86564a34bc2e8f5d9fd152e7b2b137a5739b4",
      "rule": "moments",
      "source": "bolstad-14",
      "values": [
        ".265"
      ]
    },
    {
      "found": true,
      "location": "Bolstad Table 8.2, p. 152: Bart's posterior's standard deviation, printed with its parameters.",
      "quote_sha256": "bd83f6da36dba26c11976e3ffda86564a34bc2e8f5d9fd152e7b2b137a5739b4",
      "rule": "moments",
      "source": "bolstad-14",
      "values": [
        ".043"
      ]
    },
    {
      "found": true,
      "location": "Bolstad Table 8.2, p. 152: Bart's posterior median, printed with its parameters.",
      "quote_sha256": "bd83f6da36dba26c11976e3ffda86564a34bc2e8f5d9fd152e7b2b137a5739b4",
      "rule": "credible_interval",
      "source": "bolstad-14",
      "values": [
        ".263"
      ]
    }
  ],
  "register": [
    {
      "clause": "Barber, sections 9.1.3-9.1.4 (equations 9.1.24-9.1.26 and 9.1.28-9.1.31): for a coin whose probability of heads is theta, a Beta(alpha, beta) prior with N_H heads and N_T tails observed gives the posterior Beta(alpha + N_H, beta + N_T); prior and posterior share the Beta form, so Beta priors are conjugate for binomial data. The posterior probability that theta is below 0.5 is then I_0.5(alpha + N_H, beta + N_T), I_x(a, b) denoting the regularised incomplete Beta function; with a flat prior (alpha = beta = 1), 2 heads and 8 tails give I_0.5(N_H + 1, N_T + 1) = 0.9673.",
      "clause_sha256": "21921eaf4e02711f20f8a7349e22b7f0aff148f1de826a6d4209db65e374f372",
      "edition": "2012; draft 6 November 2012",
      "hash_scope": "corpus_file",
      "id": "barber-beta",
      "issuing_body": "Cambridge University Press; David Barber",
      "jurisdiction": "None: mathematical methods",
      "licence": "Copyright Cambridge University Press. Citation and brief clauses only; no redistribution of the book.",
      "published": "2012-11-06",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "section": "9.1.3-9.1.4, equations 9.1.26 and 9.1.30-31",
      "sha256": "60593a73d74c093826346904989eb88a96cebcde2aa637ed3d82735ae9402f5d",
      "title": "Bayesian Reasoning and Machine Learning",
      "url": "https://www.cambridge.org/",
      "url_role": "Publisher landing page; the identified corpus file is the source",
      "withheld": true,
      "worked_example": {
        "cdf_at_half_denominator": 2048,
        "cdf_at_half_numerator": 1981,
        "heads": 2,
        "posterior": [
          3,
          9
        ],
        "prior": [
          1,
          1
        ],
        "tails": 8
      }
    },
    {
      "clause": "Barber, section 12.2.2 (equations (12.2.5) to (12.2.7), pp. 267-268, and Example 12.2): for a coin whose probability of heads is theta, with a Beta(a, b) prior (chosen for its conjugacy with the binomial), the likelihood of the fair-coin model given data D of N_H heads and N_T tails is p(D | M_fair) = the integral over theta of p(theta) theta^N_H (1 - theta)^N_T, which equals B(N_H + a, N_T + b) / B(a, b), B being the Beta function. The fair coin's prior is Beta(50, 50); Example 12.2 applies this to 5 heads and 2 tails, and to 50 heads and 20 tails.",
      "clause_sha256": "fc16346743c733d363b6681de2cc8c5355e969f749006e9bc831d1d1469bb2b3",
      "derivation": "G6 integrates the normalised prior times likelihood. Conjugate log normaliser ratios retain binomial coefficients, Poisson factorials and normal constants. Bayes factor is their ratio on identical observations.",
      "edition": "2012; draft 6 November 2012",
      "hash_scope": "corpus_file",
      "id": "barber-evidence",
      "issuing_body": "Cambridge University Press; David Barber",
      "jurisdiction": "None: mathematical methods",
      "licence": "Copyright Cambridge University Press. Citation and brief clauses only; no redistribution of the book.",
      "published": "2012-11-06",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "section": "12.2.2, equations 12.2.6-12.2.7 and Example 12.2, pp. 267-268 (equation 8.6.4 is damaged in the conversion and is not relied on)",
      "sha256": "60593a73d74c093826346904989eb88a96cebcde2aa637ed3d82735ae9402f5d",
      "title": "Bayesian Reasoning and Machine Learning",
      "url": "https://www.cambridge.org/",
      "url_role": "Publisher landing page; the identified corpus file is the source",
      "withheld": true
    },
    {
      "clause": "Barber, section 27.4.2 (equation 27.4.7, p. 547) and Algorithm 27.3, Metropolis-Hastings sampling (steps 4-10, p. 548): at step l a candidate x_cand is proposed from q~(x' | x_(l-1)), and the ratio a = q~(x_(l-1) | x_cand) p(x_cand) / (q~(x_cand | x_(l-1)) p(x_(l-1))) is formed. When a is 1 or more the candidate becomes x_l; otherwise u is drawn from the uniform distribution on [0, 1] and the candidate becomes x_l if u < a, while if not x_l stays equal to x_(l-1). This accepts with probability min(1, a), the acceptance function of equation 27.4.7, which is unchanged when p is replaced by an unnormalised p*.",
      "clause_hash_scope": "clause_utf8; sha256 below still identifies the corpus file",
      "clause_sha256": "7d5d9a4c619536432a22eabc2c998081443b913554ed7a60d9940517d80a8b96",
      "conversion_limitation": "In the held copy's conversion, Algorithm 27.3 is split across table cells (step 4's ratio apart from its numerator and denominator) and the equations around it show (cid:...) glyphs; the clause states the ratio in the register's own notation: q~ for the proposal written with a tilde, x_(l-1) for the previous state.",
      "derivation": "Symmetric Gaussian proposal cancels proposal ratio; accept when log(u) is below log posterior difference. Rejection retains the previous state.",
      "edition": "2012; draft 6 November 2012",
      "hash_scope": "corpus_file",
      "id": "barber-mh",
      "issuing_body": "Cambridge University Press; David Barber",
      "jurisdiction": "None: mathematical methods",
      "licence": "Copyright Cambridge University Press. Citation and brief clauses only; no redistribution of the book.",
      "published": "2012-11-06",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "section": "27.4.2, equation 27.4.7, p. 547; Algorithm 27.3, step 4 acceptance ratio and steps 5-10 accept/reject, p. 548",
      "sha256": "60593a73d74c093826346904989eb88a96cebcde2aa637ed3d82735ae9402f5d",
      "title": "Bayesian Reasoning and Machine Learning",
      "url": "https://www.cambridge.org/",
      "url_role": "Publisher landing page; the identified corpus file is the source",
      "withheld": true
    },
    {
      "clause": "Barber, section 18.1.6, Prediction and model averaging, equation (18.1.45): when a prior is placed on the hyperparameters Gamma in addition to the weights w, the mean prediction at x averages f(x; w) over the joint posterior of w and Gamma given the data D: f-bar(x) = the double integral of f(x; w) p(w, Gamma | D) dw dGamma, which equals the integral over Gamma of [the integral of f(x; w) p(w | Gamma, D) dw] p(Gamma | D) dGamma. The inner integral is the predictor's mean at a fixed Gamma, so the outer integral weights each such mean by Gamma's posterior probability.",
      "clause_sha256": "5d0239ced6dbfb4723a4165ab24bdbb4849009f161d51559ae793f093d40f760",
      "derivation": "G6 uses the posterior-mixture principle for the three scalar likelihoods: one posterior parameter draw per replicated dataset, then conditionally independent observations. Statistic and warning threshold are G6 policy, not a source test of model truth.",
      "edition": "2012; draft 6 November 2012",
      "hash_scope": "corpus_file",
      "id": "barber-prediction",
      "issuing_body": "Cambridge University Press; David Barber",
      "jurisdiction": "None: mathematical methods",
      "licence": "Copyright Cambridge University Press. Citation and brief clauses only; no redistribution of the book.",
      "published": "2012-11-06",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "section": "18.1.6, Prediction and model averaging, equation 18.1.45",
      "sha256": "60593a73d74c093826346904989eb88a96cebcde2aa637ed3d82735ae9402f5d",
      "title": "Bayesian Reasoning and Machine Learning",
      "url": "https://www.cambridge.org/",
      "url_role": "Publisher landing page; the identified corpus file is the source",
      "withheld": true
    },
    {
      "clause": "Bolstad, chapter 8, Example 14 and the chapter's Main Points (pp. 147-155), with equations 8.3 and 8.5: for a binomial proportion, a beta(a, b) prior combined with y successes in n trials gives a beta posterior with parameters a' = a + y and b' = b + n - y; in words, the successes are added to a and the failures to b. Because the beta family is conjugate for binomial data, this posterior is found without integration. Equation 8.3 gives its mean, a' / (a' + b'), and equation 8.5 its variance, a'b' / ((a' + b')^2 (a' + b' + 1)). The printed values checked are from Table 8.2 (p. 152) and from chapter 16, Example 28.",
      "clause_sha256": "b3d15a2703d88b4b873a5e049b7256d0fa04c8770fba241794d3f4d0b7ff691c",
      "derivation": "Add successes and failures; compute mean and variance from the beta distribution, never Table 8.2.",
      "edition": "2nd edition",
      "hash_scope": "corpus_file",
      "id": "bolstad-14",
      "issuing_body": "John Wiley & Sons; William M. Bolstad",
      "jurisdiction": "None: mathematical methods",
      "licence": "Copyright Wiley. Citation and brief clauses only; no permission to redistribute the book is claimed.",
      "published": "2007",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "section": "Chapter 8, Example 14, pp. 147-154; equations 8.3, 8.5; Main Points pp. 154-155; the quoted worked value: chapter 16, Example 28 (Archie's beta(14.4, 9.6) prior and posterior)",
      "sha256": "b3f8db1852becc0fa0da3fc75012c885f0b2f2500555ca9406c0ed5a3b7d1924",
      "title": "Introduction to Bayesian Statistics",
      "url": "https://www.wiley.com/",
      "url_role": "Publisher landing page; the identified corpus file is the source, not this web page",
      "withheld": true,
      "worked_example": {
        "anna_posterior": [
          "30.8",
          "93.2"
        ],
        "anna_prior": [
          "4.8",
          "19.2"
        ],
        "bart_posterior": [
          27,
          75
        ],
        "bart_prior": [
          1,
          1
        ],
        "n": 100,
        "y": 26
      }
    },
    {
      "clause": "Bolstad, chapter 10 (Positive uniform prior density, pp. 184-185; Example 17, pp. 187-190; Table 10.2): for n independent Poisson(mu) counts y_1, ..., y_n, the likelihood, as a function of mu, is shaped like a gamma density whose shape is one more than the total of the counts and whose rate is n. The positive uniform prior (g(mu) = 1 for every mu > 0) is improper, yet the posterior it gives is proper and has that same shape: gamma with shape (sum of y) + 1 and rate n. Under this prior, Example 17's eight weekly counts give gamma(27, 8).",
      "clause_sha256": "7ea57dceed1bf708a3ebd3dabb650c72451468ef0bed7cc21719d4f3721f67d3",
      "derivation": "Positive-uniform prior is explicit, accepted only with nonempty data; no marginal likelihood. Chase is not used.",
      "edition": "2nd edition",
      "hash_scope": "corpus_file",
      "id": "bolstad-17",
      "issuing_body": "John Wiley & Sons; William M. Bolstad",
      "jurisdiction": "None: mathematical methods",
      "licence": "Copyright Wiley. Citation and brief clauses only; no permission to redistribute the book is claimed.",
      "published": "2007",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "section": "Chapter 10, Positive uniform prior density, p. 185 (the update); Example 17, pp. 187-190; Table 10.2",
      "sha256": "b3f8db1852becc0fa0da3fc75012c885f0b2f2500555ca9406c0ed5a3b7d1924",
      "title": "Introduction to Bayesian Statistics",
      "url": "https://www.wiley.com/",
      "url_role": "Publisher landing page; the identified corpus file is the source, not this web page",
      "withheld": true,
      "worked_example": {
        "data": [
          3,
          2,
          0,
          8,
          2,
          4,
          6,
          1
        ],
        "mean": "3.375",
        "median": "3.333",
        "mode": "3.25",
        "posterior_rate": 8,
        "posterior_shape": 27,
        "sd": "0.6495"
      }
    },
    {
      "clause": "Bolstad, chapter 11 (equations 11.5-11.6, p. 209; Example 20, pp. 210-213; Known Variance, p. 212): for n independent observations from a normal(mu, sigma^2) distribution whose variance sigma^2 is known, the sample mean has a normal distribution of mean mu and variance sigma^2 / n. With a normal(m, s^2) prior (or a flat prior), mu then has the posterior normal(m', (s')^2), updated as follows: a precision is one over a variance; the posterior's precision is the prior's precision plus the sample mean's precision, n / sigma^2; and m', the posterior mean, averages m and the sample mean, each weighted by its precision's share of the posterior precision.",
      "clause_hash_scope": "clause_utf8; sha256 below still identifies the corpus file",
      "clause_sha256": "bc9ddfbea6aa15eb09077ab791e73cc65df337fc7eb8274b8509227d0336b494",
      "conversion_limitation": "In the held copy's conversion, equations 11.5-11.6 lose symbols and Example 20 loses decimal points; the clause states the rules in the register's own words, and the worked values are recomputed.",
      "derivation": "Posterior variance 1/3.0625; mean (30/16+12*32/4)/3.0625. Decimal points lost in conversion are recomputed.",
      "edition": "2nd edition",
      "hash_scope": "corpus_file",
      "id": "bolstad-20",
      "issuing_body": "John Wiley & Sons; William M. Bolstad",
      "jurisdiction": "None: mathematical methods",
      "licence": "Copyright Wiley. Citation and brief clauses only; no permission to redistribute the book is claimed.",
      "published": "2007",
      "retrieved": "2026-10-21",
      "review_months": 12,
      "section": "Chapter 11, Known Variance, p. 212, rule 2; equations 11.5-11.6, p. 209; Example 20, pp. 210-213; the quoted worked value: chapter 16, Example 29 (Andrea's normal prior and posterior mean)",
      "sha256": "b3f8db1852becc0fa0da3fc75012c885f0b2f2500555ca9406c0ed5a3b7d1924",
      "title": "Introduction to Bayesian Statistics",
      "url": "https://www.wiley.com/",
      "url_role": "Publisher landing page; the identified corpus file is the source, not this web page",
      "withheld": true,
      "worked_example": {
        "n": 12,
        "posterior_precision": "3.0625",
        "prior_mean": 30,
        "prior_variance": 16,
        "sample_mean": 32,
        "sigma": 2
      }
    },
    {
      "clause": "DLMF 8.17.22-23: the regularised incomplete beta function I_x(a,b) equals x^a (1-x)^b / (a B(a,b)) times the continued fraction 1/(1+ d_1/(1+ d_2/(1+ ...))), with d_2m = m(b-m)x / ((a+2m-1)(a+2m)) and d_2m+1 = -(a+m)(a+b+m)x / ((a+2m)(a+2m+1)). The page says the fraction converges fast for x below (a+1)/(a+b+2); elsewhere I_(1-x)(b,a) is computed and the symmetry 8.17.4, I_x(a,b) = 1 - I_(1-x)(b,a), gives the value.",
      "clause_sha256": "6c4fb5183134d4deb6400e271c967d5587d3c231c78865a42f7c018dc562872c",
      "derivation": "Use the continued fraction on that side, otherwise 8.17.4 symmetry. Modified Lentz evaluation and bounded bisection are G6 numerical choices. I_0.5(3,9)=1981/2048, I_0.5(a,a)=0.5, I_0.4(2.5,1)=0.4^2.5.",
      "edition": "1.2.8",
      "hash_scope": "retrieved_bytes",
      "id": "dlmf-beta",
      "issuing_body": "NIST",
      "jurisdiction": "None: mathematical functions",
      "licence": "NIST holds the copyright: limited copying for research is allowed; commercial reproduction and bulk copying are not. G6 keeps only this citation, the page's SHA-256 and a clause in the register's own words: cited, never quoted (owner, 2026-10-25).",
      "published": "2026-09-15",
      "retrieval_provenance": "Page bytes held by the lead (https://dlmf.nist.gov/8.17, retrieved 2026-10-23T00:29:48Z, HTTP 200, 199,907 bytes); issuance hashes them, given with --source-file.",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "section": "8.17(v) Continued Fraction: 8.17.22-23 and the paragraph after them; 8.17.4 for the other side",
      "sha256": "f9ee282306f1333057b0e17a96a264092bfe675e7acada0d17de394458d4a232",
      "title": "Digital Library of Mathematical Functions",
      "url": "https://dlmf.nist.gov/8.17",
      "withheld": true
    },
    {
      "clause": "DLMF 8.9.2: for |ph z| < pi, the upper incomplete gamma function satisfies z^(-a) e^z Gamma(a,z) = z^(-1)/(1+) (1-a)z^(-1)/(1+) z^(-1)/(1+) (2-a)z^(-1)/(1+) 2z^(-1)/(1+) (3-a)z^(-1)/(1+) 3z^(-1)/(1+) ..., a continued fraction. The series 8.7.1 for the lower function is on another page, not held.",
      "clause_sha256": "83b4b994c44960afd419fbb0f045cb68adc971ddc99cf3060cac3e55b8812dc6",
      "derivation": "ASCII clause supplied by owner; it is the first equality of 8.7.1, on page 8.7. Scale the 8.7.1 series to P for x<a+1 (the switch is G6's choice); otherwise evaluate an even contraction of the upper-gamma fraction 8.9.2 (equivalent, not its printed form) and return 1-Q. P(1,2)=1-exp(-2); Q(6,7)=0.3007082762.",
      "edition": "1.2.8",
      "hash_scope": "retrieved_bytes",
      "id": "dlmf-gamma",
      "issuing_body": "NIST",
      "jurisdiction": "None: mathematical functions",
      "licence": "NIST holds the copyright: limited copying for research is allowed; commercial reproduction and bulk copying are not. G6 keeps only this citation, the page's SHA-256 and a clause in the register's own words: cited, never quoted (owner, 2026-10-25).",
      "published": "2026-09-15",
      "retrieval_provenance": "Page bytes held by the lead (https://dlmf.nist.gov/8.9, retrieved 2026-10-23T00:29:49Z, HTTP 200, 33,495 bytes); issuance hashes them, given with --source-file.",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "section": "8.9 Continued Fractions, 8.9.2",
      "sha256": "4d172f268b6a6e09f7aede4b3cbd9a0559a31ad4d2b10d6c14cb166308a10594",
      "title": "Digital Library of Mathematical Functions",
      "url": "https://dlmf.nist.gov/8.9",
      "withheld": true
    },
    {
      "clause": "Vehtari et al. (2021), section 2, p. 4: the authors propose an R-hat computed on rank-normalized, folded draws (their section 4) and recommend using the sample only when it is below 1.01, with four or more chains as the default. Section 2, p. 5: they recommend requiring the rank-normalized effective sample size (ESS) to exceed 400. Section 3.2, p. 8: the authors' software bounds the ESS estimate above by S log10(S), for S draws.",
      "clause_sha256": "e24a610e30a8e2a71d4dab479c6caf6600e670f7d6226587c37eb0b63a3a2897",
      "derivation": "Source notes require R-hat <1.01. Split first; average pooled ranks for ties; z=Phi^-1((r-3/8)/(S+1/4)); fold about pooled median; maximum of rank and folded R-hat; tail ESS minimum at 5% and 95%. ESS uses within and between chain variance; each chain's autocorrelation weighted by its variance s2_m (equation 10: with divisor-N autocovariances, acov_t N/(N-1)); Geyer's initial positive monotone paired sums, the first pair always kept (equations 12-13); and the average of the sums truncated at the usual odd lag and at the next even lag, bounded by S log10(S) (p. 8). Tail ESS shares bulk ESS's 400: Figure 5 (p. 13) marks 400 as the recommended level on its plot of bulk and tail ESS. The hand-computed tests are G6 algebra applying equations 1-4 and 10-13, not examples printed in the paper.",
      "edition": "arXiv 1903.08008v5 (published in Bayesian Analysis 16(2), 2021)",
      "hash_scope": "retrieved_bytes",
      "id": "vehtari-2021",
      "issuing_body": "Bayesian Analysis; Aki Vehtari, Andrew Gelman, Daniel Simpson, Bob Carpenter, Paul-Christian Burkner",
      "jurisdiction": "None: statistical diagnostics",
      "licence": "The arXiv non-exclusive distribution licence, which lets arXiv distribute the paper and grants G6 nothing. G6 keeps only this citation, the file's SHA-256 and a clause in the register's own words: cited, never quoted (owner, 2026-10-25).",
      "published": "2021-06-22",
      "retrieval_provenance": "PDF bytes held by the lead (https://arxiv.org/pdf/1903.08008v5, retrieved 2026-10-23T00:30:29Z, HTTP 200, 879,518 bytes); issuance hashes them, given with --source-file.",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "section": "Section 2, pp. 4-5 (four chains, R-hat below 1.01, rank-normalized ESS above 400); 3.1-3.2, pp. 5-8 (split R-hat; ESS, equations 10-13, the next-even-lag average and the S log10(S) bound); 4.1-4.3, pp. 9-10; Figure 5 caption, p. 13 (400 on bulk and tail ESS)",
      "sha256": "d67a38f7644d7fc77dff8f727c873372f1c43fbb2a507ee146cdc139ae15a24e",
      "title": "Rank-normalization, folding, and localization: An improved R-hat for assessing convergence of MCMC",
      "url": "https://arxiv.org/pdf/1903.08008v5",
      "withheld": true
    }
  ],
  "review": {
    "binding": "SSH signature over the certificate's content digest (the record without its history positions), namespace g6-certificate; verified when given, never required to list",
    "path": null,
    "present": false,
    "required": false
  },
  "rules": {
    "barber_example": {
      "effect": "",
      "implements": "g6/core/special.py:beta_cdf",
      "kind": "register",
      "own_choice": false,
      "rule": "flat prior, two heads and eight tails",
      "source": "barber-beta",
      "tier": "computes"
    },
    "beta": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/exact.py:_beta_posterior",
      "kind": "register",
      "own_choice": false,
      "rule": "conjugate beta update: a' = a + the successes, b' = b + the failures",
      "source": "bolstad-14",
      "tier": "computes"
    },
    "beta_cdf": {
      "effect": "",
      "implements": "g6/core/special.py:beta_cdf",
      "kind": "register",
      "own_choice": false,
      "rule": "regularised beta CDF, symmetry and continued fraction (at most 10,000 terms to a relative tolerance of 2e-14, with a Lentz nonzero floor of 1e-300; refused when it does not converge)",
      "source": "dlmf-beta",
      "tier": "property"
    },
    "bounds": {
      "effect": "refuse",
      "implements": "g6/ml/adapt_bayesian/models.py:observations",
      "kind": "own",
      "own_choice": false,
      "rule": "1 to 20,000 observations, each a finite number of magnitude at most 1,000,000 and, for a count model, an integer count in the model's support whose total is at most 1,000,000; anything else is refused, as are neither or both of observations and a dataset, and a dataset row with an undeclared column or text beyond the family's limits",
      "source": "g6",
      "tier": "guard"
    },
    "convergence": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/diagnostics.py:assess",
      "kind": "register",
      "own_choice": false,
      "rule": "split, ranks, folding, bulk and tail ESS; R-hat <1.01 and ESS >400",
      "source": "vehtari-2021",
      "tier": "property"
    },
    "credible_interval": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/exact.py:quantile",
      "kind": "register",
      "own_choice": false,
      "rule": "the posterior's median and equal-tailed credible interval, from its quantiles",
      "source": "bolstad-14",
      "tier": "computes"
    },
    "evidence": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/exact.py:_beta_evidence",
      "kind": "register",
      "own_choice": false,
      "rule": "marginal likelihood from normalised prior and likelihood, in its beta-binomial form (the gamma-Poisson and normal forms are not checked here)",
      "source": "barber-evidence",
      "tier": "property"
    },
    "gamma": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/exact.py:_gamma_posterior",
      "kind": "register",
      "own_choice": false,
      "rule": "gamma shape-rate update and explicit positive-uniform prior",
      "source": "bolstad-17",
      "tier": "computes"
    },
    "gamma_cdf": {
      "effect": "",
      "implements": "g6/core/special.py:gamma_cdf",
      "kind": "register",
      "own_choice": false,
      "rule": "regularised gamma series and continued fraction (at most 10,000 terms to a relative tolerance of 2e-14; refused when it does not converge)",
      "source": "dlmf-gamma",
      "tier": "property"
    },
    "inputs": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "model, prior, noise, counts, credible mass and alternative priors, within the typed input's ranges (positive parameters .01 to 10,000; means within 1,000,000 of zero; binomial trials at most 10,000; at most 10 alternatives; mass .5 to .999; seed 0 to 2**32-1; 8 to 4,000 draws, 2 to 8 chains (default 4), 0 to 4,000 warmup; a proposal sd multiplier 1e-12 to 100 (default 2.4); at most 120 seconds (default 30); 50 to 1,000 predictive replicates and at most 2 million replicated observations and Poisson arrivals; dataset columns limited to the declared target and features, text to 10,000 characters a cell and 5,000,000 in all, checked before extraction or hashing; the PyMC child within the family's 1,536 MB and 32 MB output caps), refused beyond them",
      "source": "BayesianInput",
      "tier": ""
    },
    "mh": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/sampling.py:mh",
      "kind": "register",
      "own_choice": false,
      "rule": "symmetric random-walk Metropolis-Hastings accept/reject",
      "source": "barber-mh",
      "tier": "property"
    },
    "misfit": {
      "effect": "note",
      "implements": "g6/ml/adapt_bayesian/predictive.py:check",
      "kind": "own",
      "own_choice": false,
      "rule": "warn if the observed statistic lies outside the stated predictive interval (a G6 warning; no calibrated hypothesis test or assurance of fit); refused instead for an unregistered statistic, more than 2,000,000 replicated observations, a variance of fewer than two observations or a non-finite observed statistic",
      "source": "g6",
      "tier": "guard"
    },
    "moments": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/exact.py:summary",
      "kind": "register",
      "own_choice": false,
      "rule": "the posterior's mean, variance, standard deviation and mode, for the beta, gamma and normal posteriors",
      "source": "bolstad-14",
      "tier": "computes"
    },
    "normal": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/exact.py:_normal_posterior",
      "kind": "register",
      "own_choice": false,
      "rule": "normal precision update with separately known likelihood noise",
      "source": "bolstad-20",
      "tier": "computes"
    },
    "numerics": {
      "effect": "refuse",
      "implements": "g6/core/special.py:bisect_quantile",
      "kind": "own",
      "own_choice": false,
      "rule": "a quantile is the root of its CDF found by at most 200 bisections to a residual of 1e-12 in CDF units (where the density is small the quantile itself can be further off); when they do not reach it the calculation is refused, never answered approximately (a gamma quantile's bracket is doubled at most 127 times)",
      "source": "g6",
      "tier": "guard"
    },
    "prediction": {
      "effect": "",
      "implements": "g6/ml/adapt_bayesian/predictive.py:replicated",
      "kind": "register",
      "own_choice": false,
      "rule": "posterior mixture for prediction",
      "source": "barber-prediction",
      "tier": "property"
    },
    "prior_shift": {
      "effect": "note",
      "implements": "g6/ml/adapt_bayesian/exact.py:prior_shift",
      "kind": "own",
      "own_choice": false,
      "rule": "warn if an alternative prior moves the posterior mean more than one baseline posterior sd (a G6 descriptive warning; a small shift is not evidence a prior is justified)",
      "source": "g6",
      "tier": "guard"
    },
    "sampler_metadata": {
      "effect": "refuse",
      "implements": "g6/ml/adapt_bayesian/sampling.py:checked",
      "kind": "own",
      "own_choice": false,
      "rule": "finite in-support draws, complete chains with no exact duplicates, and integer zero PyMC divergences, or the sample is refused; it is refused too when R-hat is not below 1.01 or the bulk or tail ESS is not above 400 (rule convergence's thresholds)",
      "source": "g6",
      "tier": "guard"
    }
  },
  "schema": "g6.component_certificate.v2",
  "source_bytes_required_at_issuance": [
    {
      "id": "barber-beta",
      "sha256": "60593a73d74c093826346904989eb88a96cebcde2aa637ed3d82735ae9402f5d"
    },
    {
      "id": "barber-evidence",
      "sha256": "60593a73d74c093826346904989eb88a96cebcde2aa637ed3d82735ae9402f5d"
    },
    {
      "id": "barber-mh",
      "sha256": "60593a73d74c093826346904989eb88a96cebcde2aa637ed3d82735ae9402f5d"
    },
    {
      "id": "barber-prediction",
      "sha256": "60593a73d74c093826346904989eb88a96cebcde2aa637ed3d82735ae9402f5d"
    },
    {
      "id": "bolstad-14",
      "sha256": "b3f8db1852becc0fa0da3fc75012c885f0b2f2500555ca9406c0ed5a3b7d1924"
    },
    {
      "id": "bolstad-17",
      "sha256": "b3f8db1852becc0fa0da3fc75012c885f0b2f2500555ca9406c0ed5a3b7d1924"
    },
    {
      "id": "bolstad-20",
      "sha256": "b3f8db1852becc0fa0da3fc75012c885f0b2f2500555ca9406c0ed5a3b7d1924"
    },
    {
      "id": "dlmf-beta",
      "sha256": "f9ee282306f1333057b0e17a96a264092bfe675e7acada0d17de394458d4a232"
    },
    {
      "id": "dlmf-gamma",
      "sha256": "4d172f268b6a6e09f7aede4b3cbd9a0559a31ad4d2b10d6c14cb166308a10594"
    },
    {
      "id": "vehtari-2021",
      "sha256": "d67a38f7644d7fc77dff8f727c873372f1c43fbb2a507ee146cdc139ae15a24e"
    }
  ],
  "stale_sources": []
}
```
