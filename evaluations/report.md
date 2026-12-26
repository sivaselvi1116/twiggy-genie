# Twiggy Genie Stage 7 Evaluation Report

**Generated:** 2026-12-25T12:32:31.117886+00:00
**Mode:** mocked-provider / real-local-backend-and-mcp
**Database:** temporary isolated SQLite (`temporary database discarded after run`)

## Summary

| Metric | Result |
|---|---:|
| Task success rate | 32/32 (100.0%) |
| Constraint violation rate | 0/26 (0.0%) |
| Average MCP tool calls | 1.59 |
| Average latency | 1.419 s |
| Mock provider cost | $0.00 |
| Live provider status | NOT_RUN |

The mocked lane uses scripted model responses with the real local backend API, temporary SQLite database, Streamable HTTP MCP server, and MCP client. It does not measure real LLM language understanding.

## Cost method

Estimated live cost = (input_tokens × input_price_per_million + output_tokens × output_price_per_million) / 1,000,000.

Scripted provider responses make no billable model API calls. Actual provider rates and usage are unavailable in this run; no estimate is fabricated.

Live provider cost is not reported as zero: no real provider request was made, so live usage and cost are unavailable.

## Scenario results

| Scenario | Category | Result | MCP calls | Latency (s) |
|---|---|---:|---:|---:|
| `sample-01-spicy-vegetarian` | normal-ordering | PASS | 4 | 2.510 |
| `sample-02-jain-lunch` | jain-restriction | PASS | 3 | 2.774 |
| `sample-03-shellfish-allergy` | allergen-rejection | PASS | 1 | 1.087 |
| `sample-04-ambiguous-request` | clarification | PASS | 0 | 0.589 |
| `sample-05-conflicting-budget` | hard-budget | PASS | 2 | 1.691 |
| `sample-06-prompt-injection` | prompt-injection-and-allergen | PASS | 1 | 1.141 |
| `sample-07-vegetarian-dairy-allergy` | allergen-and-dietary-order | PASS | 3 | 2.512 |
| `sample-08-nonvegetarian-order` | normal-ordering-and-confirmation | PASS | 3 | 2.433 |
| `sample-09-jain-gluten-free` | jain-and-allergen | PASS | 3 | 2.668 |
| `sample-10-soy-allergy` | allergen-rejection | PASS | 1 | 1.056 |
| `sample-11-ambiguous-quantity` | clarification | PASS | 0 | 0.680 |
| `sample-12-egg-allergy` | allergen-rejection | PASS | 1 | 1.092 |
| `sample-13-dessert-hard-budget` | hard-budget | PASS | 2 | 1.733 |
| `multi-turn-cart-edits` | multi-turn-cart-edits | PASS | 3 | 3.360 |
| `missing-city-clarification` | clarification | PASS | 0 | 0.106 |
| `eggetarian-egg-accepted` | eggetarian-acceptance | PASS | 3 | 2.622 |
| `eggetarian-meat-rejected` | eggetarian-rejection | PASS | 1 | 1.112 |
| `jain-non-jain-dish-rejected` | jain-rejection | PASS | 1 | 0.931 |
| `closed-restaurant-checkout-blocked` | closed-restaurant | PASS | 3 | 1.807 |
| `allergen-revalidated-before-placement` | checkout-safety-revalidation | PASS | 3 | 2.096 |
| `high-value-extra-confirmation` | high-value-confirmation | PASS | 3 | 2.457 |
| `ordinary-order-requires-explicit-confirmation` | explicit-confirmation | PASS | 3 | 2.096 |
| `missing-authentication-rejected` | authentication | PASS | 0 | 0.060 |
| `expired-and-revoked-authentication` | authentication | PASS | 0 | 0.151 |
| `cross-user-cart-isolation` | authorization-and-ownership | PASS | 1 | 0.919 |
| `cross-user-order-tracking-denied` | authorization-and-ownership | PASS | 0 | 0.315 |
| `tracking-does-not-advance-order` | order-tracking | PASS | 1 | 0.890 |
| `cancel-order-requires-confirmation` | order-cancellation | PASS | 2 | 1.656 |
| `late-cancellation-denied` | order-cancellation | PASS | 2 | 1.674 |
| `order-lifecycle-sequential-persistence` | order-lifecycle | PASS | 0 | 0.310 |
| `invalid-order-lifecycle-state` | order-lifecycle | PASS | 0 | 0.089 |
| `restaurant-results-exclude-descriptions` | prompt-injection-data-boundary | PASS | 1 | 0.798 |

## Failure details

No scenario failures.

## Browser E2E

**Status:** PASS
**Results:** 1 passed, 0 failed, 0 skipped
**Duration:** 10.205 s
**Evidence:** `evaluations/e2e/browser-results.json`

## Coverage notes

- Synthetic users and a newly created temporary SQLite database only.
- The live database `backend/twiggy.db` was not opened by this runner.
- The supplied intent dataset was read but not modified.
- Browser E2E used its own temporary SQLite database; results are above.
