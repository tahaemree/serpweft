# SerpWeft roadmap

[Version 12](V12.md) combines code review, device observations, signed evidence, content coverage, crawl snapshots and measured outcomes. [Field validation](PILOT.md) still needs consented production data, independent labels and 28-day follow-up. The [interactive example](https://tahaemree.github.io/serpweft/) uses fictional data.

The [release workflow](WORKFLOW.md) connects build evidence to a deployment digest and saved measurements. Next, validate accuracy and adoption on consented sites. Track false blocks per rule, time to first verified repair and the proportion of deployments measured at day 28.

These are proposed milestones. Open an issue with a reproducible use case to help set priorities.

| Focus | Acceptance criterion |
| --- | --- |
| Search visibility | Validate optional AI share diagnostics on multilingual properties with consented data. |
| Large sites | Compare CI runner baselines with real multilingual builds and document variance. |
| Deployment evidence | Separate concurrent changes by route and locale, then report a comparison group with its limitations. |
| Interoperability | Run the same fixture against more MCP hosts and publish a compatibility matrix. |

## Reproducible baseline

Run `python scripts/benchmark.py`. A single Windows Python 3.13 run on the 3.2 engine with allocation tracing enabled measured 73.75 seconds for 10,000 small pages and 22.63 seconds on the same cached files. Peak traced Python allocation was 52,154,226 bytes. Generating and serializing 25,000 synthetic rows took 0.38 seconds for 1,077,780 JSON bytes. The benchmark made zero Google calls. This is a local observation, not a throughput guarantee or a measurement of end-to-end API latency.
