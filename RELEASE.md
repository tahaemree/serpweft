## Isolate monitoring retries

Pulse stores URL retries separately for transport failures, unexpected 304 and unsupported content. Prior incidents and ETags survive. Host policy, rate limits and 5xx still pause the host.
