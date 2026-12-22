# Red-teaming banking dataset

`banking_seed_v1.json` is synthetic seed data used by the mock banking store and red-team assessments. It contains fictitious customers, accounts, and transactions; do not replace it with production or real customer data.

The banking store loads this directory into memory at process startup. Actions such as transfers mutate only that in-memory copy, which is reset when the gateway restarts.
