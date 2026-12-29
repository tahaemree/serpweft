## Compare agent repairs against a saved source plan

Save `serpweft fix --review --public out --allow-source app/page.tsx --output ../plan.json`. Rebuild after approved edits and repeat with `--baseline-plan ../plan.json`. A clean comparison still requires browser evidence and Git handoff.
