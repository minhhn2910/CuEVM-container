#!/usr/bin/env python3
"""
Extract execution speed statistics from Medusa JSON result files.

This script parses Medusa JSON result files, extracts total_transactions and 
medusa_timeout_config, calculates execution speed per second, and provides 
statistical analysis (average, count, standard deviation) for each file.

Usage:
    python extract_execution_speed.py <json_file1> [json_file2] [json_file3] ...
    python extract_execution_speed.py B1_GPU_EXECSPEED_results_B1_T5_L0_W16000_CSL10_20250714_223251.json
    python extract_execution_speed.py file1.json file2.json file3.json
"""

import argparse
import json
import sys
from pathlib import Path
from typing import List, Dict, Any, Tuple
import statistics


def extract_execution_speeds(json_file: Path, meta_config: Dict[str, str] = None) -> Tuple[List[Dict[str, Any]], int, int]:
    """
    Extract execution speeds from a Medusa JSON result file.
    
    Args:
        json_file: Path to the JSON file
        meta_config: Optional meta configuration mapping addresses to contract names
        
    Returns:
        Tuple of (execution_data, total_entries, invalid_entries)
    """
    if meta_config is None:
        meta_config = {}
    try:
        with open(json_file, 'r') as f:
            results = json.load(f)
            
        if not isinstance(results, list):
            print(f"Error: Expected a list in JSON file {json_file}, got {type(results)}", file=sys.stderr)
            return [], 0, 0
            
        execution_data = []
        total_entries = len(results)
        invalid_entries = 0
        
        for i, result in enumerate(results):
            if not isinstance(result, dict):
                invalid_entries += 1
                continue
                
            # Extract required fields
            total_transactions = result.get('total_transactions')
            medusa_timeout_config = result.get('medusa_timeout_config')
            address = result.get('address', f'unknown_{i}')
            # Use meta config if available, otherwise fall back to result or default
            if address in meta_config:
                contract_name = meta_config[address]
            else:
                contract_name = result.get('contract_name', 'unknown')
            
            # Validate data
            if not isinstance(total_transactions, (int, float)) or total_transactions < 0:
                invalid_entries += 1
                continue
                
            if not isinstance(medusa_timeout_config, (int, float)) or medusa_timeout_config <= 0:
                invalid_entries += 1
                continue
                
            # Calculate execution speed per second
            execution_speed = total_transactions / medusa_timeout_config
            # Exclude contracts with 0 or negative execution speed
            if execution_speed <= 0:
                invalid_entries += 1
                continue
            
            execution_data.append({
                'address': address,
                'contract_name': contract_name,
                'total_transactions': total_transactions,
                'medusa_timeout_config': medusa_timeout_config,
                'execution_speed_per_sec': execution_speed
            })
            
        return execution_data, total_entries, invalid_entries
        
    except json.JSONDecodeError as e:
        print(f"Error: Could not decode JSON from {json_file}: {e}", file=sys.stderr)
        return [], 0, 0
    except IOError as e:
        print(f"Error: Could not read file {json_file}: {e}", file=sys.stderr)
        return [], 0, 0
    except Exception as e:
        print(f"Error: Unexpected error processing {json_file}: {e}", file=sys.stderr)
        return [], 0, 0


def calculate_statistics(execution_speeds: List[float]) -> Dict[str, float]:
    """
    Calculate statistical measures for execution speeds.
    
    Args:
        execution_speeds: List of execution speeds
        
    Returns:
        Dictionary containing statistical measures
    """
    if not execution_speeds:
        return {
            'count': 0,
            'mean': 0.0
        }
    
    return {
        'count': len(execution_speeds),
        'mean': statistics.mean(execution_speeds)
    }


def print_detailed_results(execution_data: List[Dict[str, Any]], title: str = "Detailed Results"):
    """
    Print detailed results for each contract.
    
    Args:
        execution_data: List of execution data dictionaries
        title: Title for the results section
    """
    print(f"\n=== {title} ===")
    print(f"{'Address':<15} {'Contract Name':<20} {'Total Tx':<12} {'Timeout':<8} {'Speed (tx/s)':<15}")
    print("-" * 85)
    
    for data in execution_data:
        print(f"{data['address']:<15} {data['contract_name']:<20} "
              f"{data['total_transactions']:<12} {data['medusa_timeout_config']:<8} "
              f"{data['execution_speed_per_sec']:<15.2f}")


def print_statistics(filename: str, stats: Dict[str, float], invalid_entries: int):
    """
    Print minimal statistical summary.
    
    Args:
        filename: Name of the JSON file
        stats: Dictionary containing statistical measures
        total_entries: Total number of entries in the file
        invalid_entries: Number of invalid entries
    """
    invalid_info = f" ({invalid_entries} invalid)" if invalid_entries > 0 else ""
    print(f"{filename:<50} | Count: {stats['count']:<3} | Average TPS: {stats['mean']:<10.2f}")


def read_meta_config(meta_file: Path) -> Dict[str, str]:
    """
    Read a meta configuration file and return a mapping of address to contract name.
    
    Args:
        meta_file: Path to the meta configuration file
        
    Returns:
        Dictionary mapping address to contract name
    """
    address_to_name = {}
    try:
        with open(meta_file, 'r') as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                    
                parts = line.split(',')
                if len(parts) >= 2:
                    address = parts[0].strip()
                    contract_name = parts[1].strip()
                    address_to_name[address] = contract_name
                else:
                    print(f"Warning: Invalid format in meta file line {line_num}: {line}", file=sys.stderr)
                    
    except IOError as e:
        print(f"Error: Could not read meta file {meta_file}: {e}", file=sys.stderr)
    except Exception as e:
        print(f"Error: Unexpected error reading meta file {meta_file}: {e}", file=sys.stderr)
        
    return address_to_name


def write_meta_config(output_file: Path, execution_data: List[Dict[str, Any]]):
    """
    Write a filtered meta configuration file based on execution data.
    
    Args:
        output_file: Path to the output meta file
        execution_data: List of execution data dictionaries
    """
    try:
        with open(output_file, 'w') as f:
            for data in execution_data:
                address = data['address']
                contract_name = data['contract_name']
                # Try to preserve the original format by finding the original line
                # For now, we'll use a simple format: address,contract_name,0.4.25
                f.write(f"{address},{contract_name},0.4.25\n")
                
        print(f"\nFiltered meta configuration saved to: {output_file}")
        
    except IOError as e:
        print(f"Error: Could not write meta file {output_file}: {e}", file=sys.stderr)
    except Exception as e:
        print(f"Error: Unexpected error writing meta file {output_file}: {e}", file=sys.stderr)


def main():
    """Main function to parse arguments and run the analysis."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        'json_files',
        nargs='+',
        type=Path,
        help='Path(s) to the Medusa JSON result file(s)'
    )
    parser.add_argument(
        '--detailed',
        action='store_true',
        help='Show detailed results for each contract'
    )
    parser.add_argument(
        '--slowest',
        type=int,
        metavar='N',
        help='Show the N slowest contracts in detailed mode'
    )
    parser.add_argument(
        '--config',
        type=Path,
        metavar='META_FILE',
        help='Meta configuration file (e.g., B3_smartian_wsolc.meta) to map addresses to contract names'
    )
    parser.add_argument(
        '--output',
        type=str,
        help='Output file to save execution speed data as CSV'
    )
    parser.add_argument(
        '--output-meta',
        type=Path,
        metavar='META_OUTPUT',
        help='Output meta configuration file for filtered results (e.g., B3_slow.meta)'
    )
    
    if len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        sys.exit(1)
    
    args = parser.parse_args()
    
    # Read meta configuration if provided
    meta_config = {}
    if args.config:
        if not args.config.is_file():
            print(f"Error: Meta configuration file not found: {args.config}", file=sys.stderr)
            sys.exit(1)
        meta_config = read_meta_config(args.config)
        print(f"Loaded {len(meta_config)} contract mappings from {args.config.name}")
    
    print("-" * 80)
    
    all_execution_data = []
    
    # Process each file
    for json_file in args.json_files:
        # Validate input file
        if not json_file.is_file():
            print(f"Error: File not found: {json_file}", file=sys.stderr)
            continue
        
        # Extract execution speeds
        execution_data, _, invalid_entries = extract_execution_speeds(json_file, meta_config)
        
        if not execution_data:
            print(f"Warning: No valid execution data could be extracted from {json_file.name}", file=sys.stderr)
            continue
        
        # Extract just the execution speeds for statistics
        execution_speeds = [data['execution_speed_per_sec'] for data in execution_data]
        
        # Calculate statistics
        stats = calculate_statistics(execution_speeds)
        
        # Print results for this file
        print_statistics(json_file.name, stats, invalid_entries)
        
        # Store detailed results if requested
        if args.detailed or args.slowest:
            all_execution_data.extend(execution_data)
    
    # Print detailed results if requested
    if args.detailed and all_execution_data:
        print_detailed_results(all_execution_data)
    
    # Print slowest contracts if requested
    if args.slowest and all_execution_data:
        # Sort by execution speed (ascending - slowest first)
        slowest_contracts = sorted(all_execution_data, key=lambda x: x['execution_speed_per_sec'])[:args.slowest]
        print_detailed_results(slowest_contracts, f"{args.slowest} Slowest Contracts")
        
        # Write filtered meta config if requested
        if args.output_meta:
            write_meta_config(args.output_meta, slowest_contracts)
    
    # Save to CSV if requested
    if args.output and all_execution_data:
        try:
            import pandas as pd
            df = pd.DataFrame(all_execution_data)
            df.to_csv(args.output, index=False)
            print(f"\nExecution speed data saved to: {args.output}")
        except ImportError:
            print("Warning: pandas not available. Cannot save CSV output.", file=sys.stderr)
        except Exception as e:
            print(f"Error saving CSV: {e}", file=sys.stderr)


if __name__ == '__main__':
    main() 
