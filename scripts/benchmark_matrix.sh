#!/usr/bin/env bash
# Run the six Renegade baseline capture modes and keep their telemetry.
set -euo pipefail

usage() {
    printf 'Usage: bash scripts/benchmark_matrix.sh DEVICE [SECONDS_PER_MODE]\n'
    printf 'Requests 30 FPS. Defaults to 60 seconds per mode.\n'
}

if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then
    usage
    exit 0
fi
if (( $# < 1 || $# > 2 )); then
    usage >&2
    exit 2
fi

device=$1
seconds=${2:-60}
if [[ ! "$seconds" =~ ^[1-9][0-9]*$ ]]; then
    printf 'SECONDS_PER_MODE must be a positive integer.\n' >&2
    exit 2
fi
if ! command -v avforge >/dev/null || ! command -v python3 >/dev/null; then
    printf 'Activate the Python environment with avforge installed.\n' >&2
    exit 1
fi

out=$(mktemp -d "${TMPDIR:-/tmp}/avforge-matrix.XXXXXX")
printf 'Evidence directory: %s\n' "$out"
failed=0

for format in h264 mjpeg; do
    for size in 1920x1080 1280x720 640x480; do
        width=${size%x*}
        height=${size#*x}
        name=$format-$size
        printf '\nRunning %s for %s seconds\n' "$name" "$seconds"
        status=0
        avforge benchmark "$device" --format "$format" --width "$width" --height "$height" \
            --fps 30 --seconds "$seconds" --json \
            >"$out/$name.json" 2>"$out/$name.stderr" || status=$?
        printf '%s\t%s\n' "$name" "$status" >>"$out/exit-status.tsv"
        if (( status > 128 )); then
            exit "$status"
        fi
        if [[ -s "$out/$name.stderr" ]]; then
            cat "$out/$name.stderr" >&2
        fi
        if ! python3 - "$out/$name.json" "$status" "$width" "$height" <<'PY'
import json
import sys
from fractions import Fraction
from pathlib import Path

path, status, width, height = sys.argv[1:]
try:
    result = json.loads(Path(path).read_text())
    stats = result.get("telemetry")
    if int(status) or not stats:
        raise ValueError(result.get("error") or f"benchmark exit={status}, no usable telemetry")
    mode = stats["negotiated"]
    negotiated = (mode["width"], mode["height"])
    fps = mode["fps"]
    rate = str(Fraction(fps["numerator"], fps["denominator"])) if fps else "unreported"
    measured = stats["measured_fps"]
    cpu = stats["cpu_core_fraction"]
    measured_text = f"{measured:.2f}" if measured is not None else "unreported"
    cpu_text = f"{cpu * 100:.2f}%" if cpu is not None else "unreported"
    print(
        f"  negotiated={negotiated[0]}x{negotiated[1]} at {rate} Hz, "
        f"measured={measured_text} FPS, CPU={cpu_text} of one core, "
        f"frames={stats['frames']}, dropped={stats['dropped']}, errors={stats['errors']}"
    )
    if negotiated != (int(width), int(height)):
        raise ValueError("driver selected different dimensions")
    if stats["frames"] == 0 or stats["errors"]:
        raise ValueError("capture had acquisition errors or no valid frames")
except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
    print(f"  FAIL: {error}", file=sys.stderr)
    sys.exit(1)
PY
        then
            failed=1
        fi
    done
done

printf '\nJSON, stderr and exit status for every mode: %s\n' "$out"
exit "$failed"
