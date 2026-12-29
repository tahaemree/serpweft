# Validation and pilot protocol

Use an authorized local archive with one UTF-8 HTML document per file named by the lowercase SHA-256 digest of its original bytes. Samples are never executed. Do not commit customer markup or private exports.

```sh
python scripts/corpus15.py CACHE > corpus.json
python scripts/labels15.py corpus.json > labels.json
python scripts/repair_pilot.py
python scripts/benchmark14.py
```

The v15 development run used 1,000 distinct archived documents, including revisions from the [public PR manifest](examples/pilot9-manifest.json). It recorded 10,000 expected detector responses to prepended tags. Existing finding codes are skipped. Some checks measure a change in parser counts rather than a new warning. This controlled sensitivity test does not establish field precision. The separate checkpoint test mocks HTTP and waiting.

The repair pilot uses twenty cases per layout, varying page identity and one of two index risks. Next.js, Astro, Nuxt, Laravel and React layouts are fixtures with simulated exports. It checks both a cleared finding and an introduced unresolved link. No framework runtime or client project is executed.

## Human and field review

Provide independent reviewers only the sample and original documents as inert text. For the first 500 sorted hashes, mark `present` true if an HTML image lacks the alt attribute. Empty alt is different from a missing attribute. Resolve disagreements before running `python scripts/labels15.py corpus.json labels.json`. Missing labels fail validation. Do not use synthetic labels as field evidence.

Recruit five authorized projects. Pre-register matched controls and the outcome windows before any deployment. Target 100 reviewed changes, recording rejected edits, rollbacks, source hashes, deployment time and independent Git and device checks. Assess at days 7, 14 and 28 using `follow-up`. Keep these results separate from simulated cases. No customer uplift or human accuracy estimate is claimed here.
