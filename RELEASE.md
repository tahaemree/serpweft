## Retry failed watch observations independently

Watch accepts checkpoints in minutes per release or page from 5, 15, 60, 1440, 10080, 20160 and 40320. Defaults remain 15 and 1440. Two retries at +5 and +15 minutes cover network failures, 429 and 5xx. Persist previous state. Unknown responses never resolve an incident. Start a fresh state file when upgrading.
