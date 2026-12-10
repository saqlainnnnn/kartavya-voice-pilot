Provider response bodies, replayed through `httpx.MockTransport` by the adapter tests.
No test touches the network.

These were written from each API's documented response shape. Replace them with real recorded
bodies (keys and personal data removed) when the providers are first called for real
(ticket P1-08).
