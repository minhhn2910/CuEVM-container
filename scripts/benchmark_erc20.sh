#!/bin/bash

# Benchmark script for CuEVM
# Usage:
#   ./benchmark.sh [clones]
#   ./benchmark.sh --help
#
# Example:
#   ./benchmark.sh 100000

show_help() {
    cat <<EOF
Usage: ./benchmark_erc20.sh [OPTIONS] [CLONES]

Run CuEVM benchmark multiple times and compute throughput.

Options:
  --help        Show this help message and exit.

Arguments:
  CLONES        Number of clones (default: 100000)

Throughput is computed as:
  throughput = (clones * 1000) / execution_time_ms

The script runs 3 iterations and prints per-run results and the average.
EOF
}

# Handle --help
if [[ "$1" == "--help" ]]; then
    show_help
    exit 0
fi

CLONES=${1:-100000}  # Default to 100000 if not provided
BIN="./binaries/CuEVM/CuEVM_notrace"
INPUT="uninstrumented-EVM-experiment/data/erc20_transfer_basic_usdt.json"

runs=3
total_throughput=0

for i in $(seq 1 $runs); do
    echo "Run $i with $CLONES clones..."
    output=$($BIN --input "$INPUT" --clones "$CLONES")
    
    # Extract kernel execution time in milliseconds (floating point)
    time_ms=$(echo "$output" | grep "Kernel execution time" | awk '{print $7}')
    
    # Compute throughput with awk
    throughput=$(awk -v c=$CLONES -v t=$time_ms 'BEGIN {printf "%.2f", (c*1000)/t}')
    
    echo "  Time: $time_ms ms, Throughput: $throughput tx/s"
    
    # Accumulate throughput
    total_throughput=$(awk -v a=$total_throughput -v b=$throughput 'BEGIN {printf "%.6f", a+b}')
done

# Compute average throughput
average=$(awk -v sum=$total_throughput -v n=$runs 'BEGIN {printf "%.2f", sum/n}')

echo "---------------------------------"
echo "Average throughput: $average tx/s"

