import os
import json
import sys
import argparse
import subprocess
import time
import re
import traceback
from pathlib import Path
from datetime import datetime
import csv

DEBUG_CONFIG_DIR_NAME = "debug-medusa"
COVERAGE_DIR = f"{DEBUG_CONFIG_DIR_NAME}/crytic-export"
COVERAGE_SUBDIR = os.path.join(COVERAGE_DIR, "coverage")
MIN_SOLC_VERSION = "0.4.24"
BUG_REPORT_FILE = os.path.join(COVERAGE_SUBDIR, "bugs.json")


def parse_solc_version(version_string: str) -> str | None:
    if not version_string or version_string == "N/A":
        return None
    match = re.search(r"v?(\d+\.\d+\.\d+)", version_string)
    if match:
        return match.group(1)
    return None


def load_contract_data_multi(input_paths, config_csv=None, bsc_mode=False, popular_mode=False, json_dir=None):
    """Load contract data from either CSV config file or by searching multiple directories for .meta.json files"""
    # input_paths: list of paths
    if config_csv:
        contracts = []
        try:
            with open(config_csv, "r", newline="") as csvfile:
                reader = csv.reader(csvfile)
                for row_idx, row in enumerate(reader):
    
                    if popular_mode:
                        print("Parsing popular contract mode")

                        if len(row) >= 2:
                            contract_address = row[0].strip()
                            tx_count = row[1].strip()

                            # Look for JSON file with contract metadata
                            json_file_path = None
                            if json_dir:
                                json_file_path = os.path.join(json_dir, f"{contract_address}.json")
                            elif input_paths:
                                # Search in input_paths
                                for p in input_paths:
                                    candidate = os.path.join(p, f"{contract_address}.json")
                                    if os.path.isfile(candidate):
                                        json_file_path = candidate
                                        break

                            if not json_file_path or not os.path.isfile(json_file_path):
                                print(
                                    f"Warning: JSON metadata file for {contract_address} not found",
                                    file=sys.stderr,
                                )
                                continue

                            # Read JSON file to get contract name, compiler version, and source code
                            try:
                                with open(json_file_path, "r") as jf:
                                    json_data = json.load(jf)
                                    contract_name = json_data.get("ContractName", "")
                                    compiler_version = json_data.get("CompilerVersion", "")
                                    constructor_args = json_data.get("ConstructorArguments", "")
                                    source_code = json_data.get("SourceCode", "")

                                    if not contract_name or not compiler_version:
                                        print(
                                            f"Warning: Missing ContractName or CompilerVersion in {json_file_path}",
                                            file=sys.stderr,
                                        )
                                        continue

                                    if not source_code:
                                        print(
                                            f"Warning: Missing SourceCode in {json_file_path}",
                                            file=sys.stderr,
                                        )
                                        continue
                            except (IOError, json.JSONDecodeError) as e:
                                print(
                                    f"Warning: Could not read JSON file {json_file_path}: {e}",
                                    file=sys.stderr,
                                )
                                continue

                            # In BSC mode, store JSON path - we'll extract source code later
                            contracts.append(
                                {
                                    "address": contract_address,
                                    "contract_name": contract_name,
                                    "compiler_version": compiler_version,
                                    "json_file_path": json_file_path,
                                    "source_code": source_code,
                                    "constructor_args": constructor_args,
                                    "transaction_hash": "0x00",
                                    "contract_balance": "0x00",
                                    "is_bsc_mode": True,
                                }
                            )

                    # BSC mode: CSV format is transaction_hash, created_contract_address, contract_balance
                    elif bsc_mode:
                        # Skip header row
                        if row_idx == 0:
                            continue

                        if len(row) >= 2:
                            transaction_hash = row[0].strip()
                            contract_address = row[1].strip()
                            contract_balance = row[2].strip() if len(row) >= 3 else "0"

                            # Look for JSON file with contract metadata
                            json_file_path = None
                            if json_dir:
                                json_file_path = os.path.join(json_dir, f"{contract_address}.json")
                            elif input_paths:
                                # Search in input_paths
                                for p in input_paths:
                                    candidate = os.path.join(p, f"{contract_address}.json")
                                    if os.path.isfile(candidate):
                                        json_file_path = candidate
                                        break

                            if not json_file_path or not os.path.isfile(json_file_path):
                                print(
                                    f"Warning: JSON metadata file for {contract_address} not found",
                                    file=sys.stderr,
                                )
                                continue

                            # Read JSON file to get contract name, compiler version, and source code
                            try:
                                with open(json_file_path, "r") as jf:
                                    json_data = json.load(jf)
                                    contract_name = json_data.get("ContractName", "")
                                    compiler_version = json_data.get("CompilerVersion", "")
                                    constructor_args = json_data.get("ConstructorArguments", "")
                                    source_code = json_data.get("SourceCode", "")

                                    if not contract_name or not compiler_version:
                                        print(
                                            f"Warning: Missing ContractName or CompilerVersion in {json_file_path}",
                                            file=sys.stderr,
                                        )
                                        continue

                                    if not source_code:
                                        print(
                                            f"Warning: Missing SourceCode in {json_file_path}",
                                            file=sys.stderr,
                                        )
                                        continue
                            except (IOError, json.JSONDecodeError) as e:
                                print(
                                    f"Warning: Could not read JSON file {json_file_path}: {e}",
                                    file=sys.stderr,
                                )
                                continue

                            # In BSC mode, store JSON path - we'll extract source code later
                            contracts.append(
                                {
                                    "address": contract_address,
                                    "contract_name": contract_name,
                                    "compiler_version": compiler_version,
                                    "json_file_path": json_file_path,
                                    "source_code": source_code,
                                    "constructor_args": constructor_args,
                                    "transaction_hash": transaction_hash,
                                    "contract_balance": contract_balance,
                                    "is_bsc_mode": True,
                                }
                            )

                    # Original mode: CSV format with contract_prefix, contract_name, compiler_version
                    else:
                        if len(row) >= 3:
                            contract_prefix, contract_name, compiler_version = (
                                row[0].strip(),
                                row[1].strip(),
                                row[2].strip(),
                            )

                            # Skip header row - check if 3rd column doesn't look like a solc version
                            if row_idx == 0 and not re.match(r"^v?[\d\.]+", compiler_version):
                                continue
                            file_name = f"{contract_prefix}.sol"
                            # Strip .json extension from contract_prefix if present
                            if contract_prefix.endswith(".json"):
                                file_name = contract_prefix
                            # Get 4th column (address/subfolder) if available
                            address_subfolder = row[3].strip() if len(row) >= 4 else None
                            constructor_args = row[19].strip() if len(row) >= 20 else ""
                            print(f"CuEVM Debug: constructor_args: {constructor_args}")
                            if contract_prefix and contract_name and compiler_version:
                                # Search for .sol file in input_paths
                                sol_file_path = None
                                for p in input_paths:
                                    # If 4th column (address) exists, use it as subfolder
                                    if address_subfolder:
                                        candidate = os.path.join(p, address_subfolder, file_name)
                                        if os.path.isfile(candidate):
                                            sol_file_path = candidate
                                            break

                                    # Fallback to direct path
                                    candidate = os.path.join(p, file_name)
                                    if os.path.isfile(candidate):
                                        sol_file_path = candidate
                                        break

                                if sol_file_path:
                                    contracts.append(
                                        {
                                            "address": contract_prefix,
                                            "contract_name": contract_name,
                                            "compiler_version": compiler_version,
                                            "sol_file_path": sol_file_path,
                                            "constructor_args": constructor_args,
                                        }
                                    )
                                else:
                                    print(
                                        f"Warning: .sol file for {contract_prefix} not found in any input path",
                                        file=sys.stderr,
                                    )
            return contracts
        except Exception as e:
            print(f"Error reading CSV config file '{config_csv}': {e}", file=sys.stderr)
            return []
    else:
        print("Using .meta.json files is not supported ")
        return []


def print_parameters(args):
    print("\n========== Medusa Batch Run Parameters ==========")
    print(f"Input Path      : {args.input_path if args.input_path else args.input_paths}")
    print(f"Config CSV      : {args.config_csv if args.config_csv else '(using .meta.json files)'}")
    bsc_mode = getattr(args, "bsc_mode", False)
    if bsc_mode:
        print(f"BSC Mode        : Enabled")
        json_dir = getattr(args, "json_dir", None)
        print(f"JSON Dir        : {json_dir if json_dir else '(searching in input paths)'}")
    print(f"Template        : {args.template}")
    print(f"Medusa Path     : {args.medusa_path}")
    print(f"Output JSON     : {args.output_json if args.output_json else '(auto-generated)'}")
    print(f"Timeout         : {args.timeout}")
    print(f"GPU Workers     : {args.gpuWorkers if args.gpuWorkers is not None else '(from template)'}")
    print(f"CPU Workers     : {args.cpuWorkers if args.cpuWorkers is not None else '(from template)'}")
    print(f"Call Seq Length : {args.call_sequence_length}")
    print("=================================================\n")


def parse_for_failed_tests(stdout):
    """Parse stdout to extract failed test names"""
    failed_tests = set()
    for line in stdout.splitlines():
        if "[FAILED]" in line:
            test_name = line.split("⇾")[-1].strip()
            failed_tests.add(test_name)
    return tuple(failed_tests)


def run_batch(args):
    """Run Medusa fuzzer on all contracts with the provided configuration"""

    # Determine output JSON path
    if args.output_json:
        output_json_path = args.output_json
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_json_path = f"medusa_results_{timestamp}.json"

    print(f"Output JSON: {output_json_path}")

    # Determine input paths (multi or single)
    input_paths = []
    if hasattr(args, "input_paths") and args.input_paths:
        input_paths = [p.strip() for p in args.input_paths.split(",") if p.strip()]
    elif args.input_path:
        input_paths = [args.input_path]
    # In BSC mode, input_paths can be empty since we extract from JSON

    # Load contract data using the new unified function
    bsc_mode = getattr(args, "bsc_mode", False)
    popular_mode = getattr(args, "popular_mode", False)
    json_dir = getattr(args, "json_dir", None)
    contracts = load_contract_data_multi(input_paths, args.config_csv, bsc_mode=bsc_mode, popular_mode=popular_mode, json_dir=json_dir)
    if not contracts:
        if args.config_csv:
            if bsc_mode and json_dir:
                print(
                    f"Error: No valid contracts found in config file '{args.config_csv}' with JSON dir '{json_dir}'.",
                    file=sys.stderr,
                )
            else:
                print(
                    f"Error: No valid contracts found in config file '{args.config_csv}'.",
                    file=sys.stderr,
                )
        else:
            print(f"Error: No valid contracts found.", file=sys.stderr)
        return 1  # Indicate failure for this batch run

    if not os.path.isfile(args.template):
        print(f"Error: Template file '{args.template}' not found.", file=sys.stderr)
        return 1  # Indicate failure for this batch run

    debug_config_dir = Path(DEBUG_CONFIG_DIR_NAME)
    try:
        debug_config_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(
            f"Warning: Could not create debug config directory '{debug_config_dir}': {e}. Configs won't be saved.",
            file=sys.stderr,
        )
        debug_config_dir = None

    print(
        f"Running with: Timeout={args.timeout}s, GPU Workers={args.gpuWorkers if args.gpuWorkers is not None else '(from template)'}, CPU Workers={args.cpuWorkers if args.cpuWorkers is not None else '(from template)'}, Call Seq Len={args.call_sequence_length}"
    )

    try:
        with open(args.template, "r") as f:
            base_config_template = json.load(f)
    except (IOError, json.JSONDecodeError) as e:
        print(f"Error reading or parsing template file '{args.template}': {e}", file=sys.stderr)
        return 1  # Indicate failure for this batch run

    all_results = []
    total_files = len(contracts)
    print(f"Found {total_files} contract(s) to process in this batch.")

    # Define success statuses - report needs to exist and be parsable
    successful_statuses = ["Success"]  # "Coverage Parsing Failed" indicates an issue, even if Medusa ran

    for i, contract_data in enumerate(contracts):
        start_time = time.perf_counter()
        address = contract_data["address"]
        sol_file_path = contract_data.get("sol_file_path") or contract_data.get("json_file_path")
        sol_file_name = Path(sol_file_path).name if sol_file_path else address

        print(f"\n--- Processing {i+1}/{total_files}: {address} ({sol_file_name}) ---")

        medusa_config_filename = f"{DEBUG_CONFIG_DIR_NAME}/{address}_medusa_config.json"

        result_entry = {
            "address": address,
            "meta_file_path": contract_data.get("meta_file_path", None),
            "sol_file_path": str(sol_file_path),
            "contract_name": None,
            "compiler_version": None,
            "medusa_timeout_config": args.timeout,
            "medusa_gpu_workers_config": args.gpuWorkers,
            "medusa_cpu_workers_config": args.cpuWorkers,
            "medusa_call_sequence_length_config": args.call_sequence_length,
            "unique_pc_count": None,
            "total_transactions": None,
            "pcs_logs": [],
            "bugs": [],
            "bugs_count": 0,
            "medusa_return_code": None,
            "time_taken_sec": None,
            "status": "Error",
            "error_message": None,
            "medusa_config_file": medusa_config_filename if debug_config_dir else None,
        }

        try:
            # In BSC mode, sol_file_path points to the JSON file
            if not contract_data.get("is_bsc_mode", False):
                # Regular mode: check if .sol file exists
                if not os.path.isfile(sol_file_path):
                    result_entry["error_message"] = (
                        f"Corresponding .sol file not found at expected location: {sol_file_path}"
                    )
                    result_entry["status"] = "Setup Error"
                    print(f"Error: {result_entry['error_message']}", file=sys.stderr)
                    all_results.append(result_entry)
                    continue
            else:
                # BSC mode: sol_file_path is the JSON file path
                sol_file_path = contract_data.get("json_file_path")

            # Handle contract metadata - from CSV or .meta.json file
            if "contract_name" in contract_data:
                # CSV data - already parsed
                contract_name = contract_data["contract_name"]
                raw_compiler_version = contract_data["compiler_version"]
                compiler_version = parse_solc_version(raw_compiler_version)
                compiler_version = compiler_version if compiler_version else raw_compiler_version
                # if version is less than MIN_SOLC_VERSION, set it to MIN_SOLC_VERSION
                if compiler_version and compiler_version < MIN_SOLC_VERSION:
                    compiler_version = MIN_SOLC_VERSION
            else:
                # .meta.json file - need to parse
                meta_file_path = contract_data["meta_file_path"]
                try:
                    with open(meta_file_path, "r") as f:
                        meta_data = json.load(f)
                except (IOError, json.JSONDecodeError) as e:
                    result_entry["error_message"] = f"Failed to read/parse meta file '{meta_file_path}': {e}"
                    result_entry["status"] = "Setup Error"
                    print(f"Error: {result_entry['error_message']}", file=sys.stderr)
                    all_results.append(result_entry)
                    continue

                if not meta_data.get("contract_name", None):
                    result_entry["error_message"] = "Metadata indicates retrieval failure in previous step."
                    result_entry["status"] = "Skipped (Retrieval Failed)"
                    print(f"Skipping: {result_entry['error_message']}", file=sys.stderr)
                    all_results.append(result_entry)
                    continue

                contract_name = meta_data.get("contract_name", "N/A")
                raw_compiler_version = meta_data.get("compiler_version", "N/A")
                compiler_version = parse_solc_version(raw_compiler_version)
                compiler_version = compiler_version if compiler_version else raw_compiler_version
                # if version is less than MIN_SOLC_VERSION, set it to MIN_SOLC_VERSION
                if compiler_version and compiler_version < MIN_SOLC_VERSION:
                    compiler_version = MIN_SOLC_VERSION

            result_entry["contract_name"] = contract_name
            result_entry["compiler_version"] = compiler_version

            if not contract_name or contract_name == "N/A" or contract_name == "Error/Not Found":
                result_entry["error_message"] = f"Invalid or missing contract name: '{contract_name}'"
                result_entry["status"] = "Skipped (Invalid Meta)"
                print(f"Skipping: {result_entry['error_message']}", file=sys.stderr)
                all_results.append(result_entry)
                continue

            if not compiler_version:
                result_entry["error_message"] = (
                    f"Could not parse or find valid compiler version: '{raw_compiler_version}'"
                )
                result_entry["status"] = "Skipped (Invalid Meta)"
                print(f"Skipping: {result_entry['error_message']}", file=sys.stderr)
                all_results.append(result_entry)
                continue

            # Deep copy template to avoid modifying it
            current_config = json.loads(json.dumps(base_config_template))

            fuzzing_config = current_config.setdefault("fuzzing", {})
            fuzzing_config["targetContracts"] = [contract_name]
            if contract_data.get("constructor_args", None):
                fuzzing_config["constructorArgsBytes"] = contract_data["constructor_args"]

            # Set configuration from args
            fuzzing_config["timeout"] = args.timeout
            fuzzing_config["testLimit"] = 0
            fuzzing_config["callSequenceLength"] = args.call_sequence_length

            if args.gpuWorkers is not None:
                fuzzing_config["gpuWorkers"] = args.gpuWorkers

            if args.cpuWorkers is not None:
                fuzzing_config["cpuWorkers"] = args.cpuWorkers
                fuzzing_config["workers"] = args.cpuWorkers

            compilation_config = current_config.setdefault("compilation", {}).setdefault("platformConfig", {})
            try:
                absolute_sol_path = Path(sol_file_path).resolve(strict=True)
                absolute_config_folder = Path(medusa_config_filename).resolve(strict=False).parent
                relative_sol_path = os.path.relpath(str(absolute_sol_path), str(absolute_config_folder))
            except FileNotFoundError as e:
                result_entry["error_message"] = f"{e} before config generation: {sol_file_path}"
                result_entry["status"] = "Setup Error"
                print(f"Error: {result_entry['error_message']}", file=sys.stderr)
                all_results.append(result_entry)
                continue
            compilation_config["target"] = relative_sol_path
            compilation_config["solcVersion"] = compiler_version

            # Write config only if debug_config_dir was successfully created
            if debug_config_dir:
                try:
                    with open(medusa_config_filename, "w") as f:
                        json.dump(current_config, f, indent=4)
                except IOError as e:
                    result_entry["error_message"] = (
                        f"Failed to write temporary config file '{medusa_config_filename}': {e}"
                    )
                    result_entry["status"] = "Setup Error"
                    result_entry["medusa_config_file"] = None
                    print(f"Error: {result_entry['error_message']}", file=sys.stderr)
                    all_results.append(result_entry)
                    continue

            cmd = [args.medusa_path, "fuzz", "--config", medusa_config_filename]
            print(f"Executing: {' '.join(cmd)}")

            # Determine process timeout based on configured Medusa timeout
            # Add a small buffer to allow Medusa to clean up or report status
            medusa_cfg_timeout = fuzzing_config.get("timeout", 0)
            # If timeout is > 0, add a buffer. If 0 (disabled), use a long safeguard.
            process_timeout = None  # Default: no process timeout
            if medusa_cfg_timeout > 0:
                # Use max of (medusa_cfg_timeout + buffer, minimum_buffer)
                process_timeout = max(
                    medusa_cfg_timeout + 15, medusa_cfg_timeout * 2
                )  # 2x leeway or 15s, whichever is larger
            else:
                print("error: medusa_cfg_timeout is not set")
                return 1

            try:
                # Use subprocess.run for simpler timeout handling and capturing output
                medusa_run_result = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=process_timeout,  # Apply process timeout here
                )
                return_code = medusa_run_result.returncode
                stdout = medusa_run_result.stdout
                stderr = medusa_run_result.stderr

            except FileNotFoundError:
                result_entry["error_message"] = (
                    f"Medusa executable not found at '{args.medusa_path}'. Please check the path."
                )
                result_entry["status"] = "Setup Error"
                print(f"Critical Error: {result_entry['error_message']}", file=sys.stderr)
                # Don't continue processing other files if Medusa isn't found
                all_results.append(result_entry)
                # Return a non-zero error code to signal critical failure for the batch
                return 1  # Return 1 to signal an unrecoverable error for the whole permutation

            except subprocess.TimeoutExpired:
                return_code = -1  # Custom code for process timeout
                stdout = "Process timed out"  # Placeholder
                stderr = f"Medusa process exceeded the allocated time ({process_timeout} seconds) and was killed."
                result_entry["error_message"] = stderr
                result_entry["status"] = "Timeout"
                print(f"Warning: {result_entry['error_message']}", file=sys.stderr)
            except Exception as e:
                return_code = -2  # Custom code for other execution errors
                stdout = "Execution error"  # Placeholder
                stderr = f"An unexpected error occurred during Medusa execution: {e}"
                result_entry["error_message"] = stderr
                result_entry["status"] = "Execution Error"
                print(f"Error: {result_entry['error_message']}", file=sys.stderr)
                traceback.print_exc(file=sys.stderr)

            result_entry["medusa_return_code"] = return_code
            result_entry["medusa_failed_tests"] = parse_for_failed_tests(stdout)
            result_entry["medusa_failed_tests_number"] = len(result_entry["medusa_failed_tests"])

            # Parse metrics from stdout
            unique_pc_count = 0
            match = re.search(r"MEDUSA_UNIQUE_PC_COUNT:\s*(\d+)", stdout)
            if match:
                unique_pc_count = int(match.group(1))

            total_transactions = 0
            match = re.search(r"MEDUSA_TOTAL_TRANSACTIONS:\s*(\d+)", stdout)
            if match:
                total_transactions = int(match.group(1))

            pcs_logs = []
            match = re.search(r"MEDUSA_PCS_LOGS:\s*\[([\d\s]+)\]", stdout)
            if match:
                pcs_logs = [int(x) for x in match.group(1).split() if x.strip()]

            # Parse bug reports from JSON file
            bugs = []
            bug_exists = os.path.exists(BUG_REPORT_FILE)
            if bug_exists:
                try:
                    with open(BUG_REPORT_FILE, "r") as bug_file:
                        bug_data = json.load(bug_file)
                        bugs = list(bug_data)
                except (IOError, json.JSONDecodeError) as e:
                    print(f"Warning: Could not parse bugs.json file: {e}", file=sys.stderr)

            # Populate result entry
            result_entry["unique_pc_count"] = unique_pc_count
            result_entry["total_transactions"] = total_transactions
            result_entry["pcs_logs"] = pcs_logs
            result_entry["bugs"] = bugs
            result_entry["bugs_count"] = len(bugs)

            # Determine status based on return code
            if return_code == 0:
                result_entry["status"] = "Success"
                print(f"Success - Bugs: {len(bugs)}, PC Count: {unique_pc_count}, Transactions: {total_transactions}")
            elif return_code == -1:
                result_entry["status"] = "Timeout"
                result_entry["error_message"] = "Medusa process timed out"
                print(f"Warning: {result_entry['error_message']}", file=sys.stderr)
            elif return_code == -2:
                result_entry["status"] = "Execution Error"
                print(f"Error: {result_entry.get('error_message', 'Execution error')}", file=sys.stderr)
            elif return_code == 7:
                result_entry["status"] = "Success"  # medusa report error and return code 7
                result_entry["error_message"] = "Medusa exited with code 7. bugs found"
                print(f"Error: {result_entry['error_message']}", file=sys.stderr)
            else:
                result_entry["status"] = "Medusa Error"
                stderr_summary = (stderr or "").strip()
                if len(stderr_summary) > 500:
                    stderr_summary = stderr_summary[:497] + "..."
                result_entry["error_message"] = f"Medusa exited with code {return_code}. Stderr: {stderr_summary}"
                print(f"Error: {result_entry['error_message']}", file=sys.stderr)

        except Exception as e:
            # Catch unexpected errors during processing *outside* the subprocess call
            result_entry["error_message"] = f"Unhandled exception during processing of {address}: {e}"
            result_entry["status"] = "Processing Error"
            print(f"Critical Error processing {address}: {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)

        finally:
            end_time = time.perf_counter()
            result_entry["time_taken_sec"] = round(end_time - start_time, 2)
            print(f"Time taken for {address}: {result_entry['time_taken_sec']} seconds")
            all_results.append(result_entry)

    print(f"\nWriting final results for {len(all_results)} contract(s) to {output_json_path}...")
    try:
        with open(output_json_path, "w") as f:
            json.dump(all_results, f, indent=4)
        print("Done.")
    except IOError as e:
        print(f"Error: Could not write output file '{output_json_path}': {e}", file=sys.stderr)
        return 1

    # Return count of failed runs
    failed_runs = sum(1 for r in all_results if r["status"] not in successful_statuses)
    return failed_runs


def main():
    parser = argparse.ArgumentParser(description="Run Medusa fuzzer on contracts from CSV config or .meta.json files.")
    parser.add_argument(
        "-i",
        "--input-path",
        required=False,
        help="Path to directory containing .sol files (when using --config-csv) or .meta.json/.sol files",
    )
    parser.add_argument(
        "--input-paths",
        required=False,
        default=None,
        help="Comma-separated list of directories to search for .sol/.meta.json files. Overrides --input-path if provided.",
    )
    parser.add_argument(
        "-c",
        "--config-csv",
        required=False,
        default=None,
        help='Path to CSV config file with format "contract_prefix,contract_name,compiler_version"',
    )
    parser.add_argument(
        "--bsc-mode",
        action="store_true",
        help='Enable BSC mode: CSV format is "transaction_hash,created_contract_address,contract_balance". Contract metadata read from JSON files.',
    )
    parser.add_argument(
        "--popular-mode",
        action="store_true",
        help='Enable popular mode: CSV format is "contract_address,tx_count". Contract metadata read from JSON files.',
    )
    parser.add_argument(
        "--json-dir",
        required=False,
        default=None,
        help="Directory containing JSON metadata files (for BSC mode). If not provided, searches in input paths.",
    )
    parser.add_argument("-t", "--template", required=True, help="Path to the medusa-template.json configuration file")
    parser.add_argument(
        "-o",
        "--output-json",
        required=False,
        default=None,
        help="Path to output JSON file. If not provided, auto-generated with timestamp.",
    )
    parser.add_argument("--medusa-path", default="medusa", help='Path to the medusa executable (default: "medusa")')

    # Configuration parameters
    parser.add_argument(
        "--timeout", type=int, default=300, help="Timeout for Medusa run in seconds. 0 to disable. Default: 300"
    )

    parser.add_argument("--gpuWorkers", type=int, default=32768, help="Number of GPU workers. Default: 32768")
    parser.add_argument("--cpuWorkers", type=int, default=10, help="Number of CPU workers. Default: 10")
    parser.add_argument(
        "--call-sequence-length", type=int, default=10, help="Maximum call sequence length. Default: 10"
    )

    args = parser.parse_args()

    # Validate input paths
    bsc_mode = getattr(args, "bsc_mode", False)
    json_dir = getattr(args, "json_dir", None)

    # In BSC mode, we only need json_dir (input paths are optional)
    if bsc_mode:
        if not json_dir and not args.input_path and not args.input_paths:
            print(
                "Error: In BSC mode, either --json-dir or --input-path/--input-paths must be specified.",
                file=sys.stderr,
            )
            sys.exit(1)
    else:
        # In regular mode, input paths are required
        if not args.input_path and not args.input_paths:
            print("Error: Either --input-path or --input-paths must be specified.", file=sys.stderr)
            sys.exit(1)

    print_parameters(args)

    # Run the batch
    errors = run_batch(args)

    if errors > 0:
        print(f"\nCompleted with {errors} failed run(s).")
        sys.exit(1)
    else:
        print("\nAll contracts processed successfully.")
        sys.exit(0)


if __name__ == "__main__":
    main()
