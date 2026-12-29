# Validation scope

## Replay

- 528 archived public PR pairs with hash-checked HTML. The offline runner detected 1,056 of 1,056 inserted changes and raised no alerts on identical controls. Five natural changes had a signal. No human accuracy label is inferred. Reproduce with `python scripts/pilot_replay.py CACHE examples/pilot9-manifest.json` and the corresponding authorized cache.
- Public snapshot run across 60 addresses with a single request per URL. 40 HTTP 200 responses, ten 403s, five timeouts, four redirects, one 404. Two challenge pages excluded. Offline mutations on 38 usable bodies produced 38 index intent, 38 additional title, 38 replacement title, 38 added canonical and 29 removed canonical detections. Unchanged controls generated no alerts. A canonical in noscript on the ITU page still requires browser interpretation.
- Local Chrome under desktop and mobile settings, 2400 ms observation delay. Twelve changed routes stopped review. One stable control proceeded to human review. Includes shared canonical changes, shared noindex, open shadow headings and links, route changes, and a two-second delay. Longer delays and closed shadow trees remain outside the guarantee.
- AI schedule replay included 1000 prompts over 100 days with four source families in total and one competitor. 100,000 synthetic observations, none missing. No paid model calls.
- `python -m unittest test_v13` exercises the 1000-page shared source, partial coverage, data quality and queue regressions.

## Limitations

The snapshot is a convenience sample. These checks measure deterministic behavior on specific inputs. No claim about market ranking, organic lift, human false-positive rates or post-deployment outcomes follows. Follow PILOT.md for authorized field measurements. Private browser outputs and third-party HTML are excluded from the distribution.
