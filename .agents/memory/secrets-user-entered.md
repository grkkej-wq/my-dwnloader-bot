---
name: Secrets must be user-entered
description: Why the agent cannot programmatically set a secret value even when it already knows it from prior context (e.g. a file that was later scrubbed).
---

There is no agent-side callback to set a secret's value directly (only `requestSecrets`, which opens a secure form the *user* fills in). `setEnvVars` is for plain, non-sensitive environment variables only.

**Why:** Even if the agent already saw a credential (e.g. it read a hardcoded API key in a file before redacting it), the platform intentionally routes all secret writes through the user's own secure entry to avoid the agent handling/transmitting sensitive values on the user's behalf.

**How to apply:** If a user says "just reuse the values that were already in the file" for a secret, explain that they still need to retype them into the `requestSecrets` form themselves — do not attempt to find another way to set the value programmatically.
