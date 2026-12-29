## Prepare source-scoped agent reviews

Run `serpweft fix --review --public out --allow-source app/page.tsx` from a Next project. Repeat allow-source and pass `--sources routes.json` with `{"/":"app/page.tsx"}` for explicit mapping. Check the hash before edits. Only the host agent can edit. Handoffs distinguish repair_changed_files and cumulative_changed_files.
