"""JAX room simulator for training the low-level fighter (SPEC §11).

Layout:
- `config`: static configuration, measured constants, randomization ranges (no JAX).
- `state`: the `State` pytree of fixed-size padded arrays (no JAX).
- `raw`: one sim state -> the mod's raw `obs` message (NumPy only), for parity tests
  against `bridge.encode.Encoder` and for replays.
- `env`: `reset` / `step`, pure and jit/vmap-safe (JAX).
- `obs`: `observe`, the §7 observation computed in JAX, mirroring the encoder.

JAX modules (`env`, `obs`, `room`) only run in WSL2/Linux; the Windows side never
imports them.
"""
