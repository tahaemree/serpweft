## Keep a private rolling incident digest

Use `serpweft-ops pulse` on a single persistent scheduler. Each tick includes trailing seven-day event counts. Set SERPWEFT_PULSE_NOTIFY=1 and configure SERPWEFT_NOTIFY to opt into count-only delivery. Pending deliveries retry on a later tick. Protect the SQLite file.
