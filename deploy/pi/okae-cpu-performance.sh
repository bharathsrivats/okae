#!/bin/sh
# Pin all CPU cores to the `performance` governor. Pi 5's default
# `ondemand` governor takes ~100ms to ramp clock to max, and under
# sustained LLM inference loads it has been observed to stall at
# 1.6 GHz instead of the 2.4 GHz max (1.5x headroom left on the
# table). `performance` locks all cores at 2.4 GHz; the Pi 5 Active
# Cooler keeps temps under the 82C throttle threshold so the gain
# is sustained, not transient.
#
# Without an Active Cooler the Pi will still throttle at 82C, but
# the throttle decision is independent of governor — so we still
# benefit on every turn that completes before the thermal cliff.
set -eu
for f in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
  echo performance > "$f"
done
