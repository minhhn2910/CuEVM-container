#!/usr/bin/env python3
"""
Extract bug line mapping from PC (Program Counter) information in JSON result files.
Simplified and refactored version for better readability and maintainability.
"""

import json
import os
import sys
import csv
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
from pathlib import Path

# Add smart-fuzz to path if needed
script_dir = Path(__file__).parent
smart_fuzz_path = script_dir.parent / "smart-fuzz"
if smart_fuzz_path.exists():
    sys.path.insert(0, str(smart_fuzz_path))

try:
    from solc_json_parser.standard_json_parser import StandardJsonParser as SolidityAst
except ImportError as e:
    print(f"Error importing dependencies: {e}")
    print("Please ensure smart-fuzz dependencies are available")
    sys.exit(1)


@dataclass
class Bug:
    """Represents a bug with source information."""
    id: str
    bug_type: str
    contract_name: str
    method: str
    pc: int
    time: float
    line_number: List[int]
    fragment: str
    source_path: str


@dataclass
class MatchResult:
    """Results of groundtruth matching."""
    matches: List[Dict]
    other_detections: List[Dict] 
    false_negatives: List[Dict]
    total_detected: int
    total_groundtruth: int
    cve_discovery_times: Dict[str, float]


class BugProcessor:
    """Main class for processing bugs and extracting source line information."""
    # 	case CuEVM_ASSERTION_BUG_TYPE:
	# 	return "Assertion Failure"
	# case CuEVM_INTEGER_BUG:
	# 	return "Integer Overflow"
	# case CuEVM_SELF_DESTRUCT:
	# 	return "Self Destruct"
	# case CuEVM_LEAKING_ETHER:
	# 	return "Leaking Ether"
	# case CuEVM_ARBITRARY_CALL:
	# 	return "Arbitrary Call"
	# case CuEVM_REENTRANCY:
	# 	return "Reentrancy"
	# default:
	# 	return "Assertion Failure"
    # Simplified bug type mapping
    BUG_TYPE_MAP = {
        'Integer Overflow': 'INTEGER_OVERFLOW',
        'INTEGER_OVERFLOW': 'INTEGER_OVERFLOW',
        'Integer Underflow': 'INTEGER_UNDERFLOW', 
        'INTEGER_UNDERFLOW': 'INTEGER_UNDERFLOW',
        'Assertion Failure': 'ASSERTION_FAILURE',
        'ASSERTION_FAILURE': 'ASSERTION_FAILURE',
        'Self Destruct': 'SELF_DESTRUCT',
        'SELF_DESTRUCT': 'SELF_DESTRUCT',
        'Leaking Ether': 'LEAKING_ETHER',
        'LEAKING_ETHER': 'LEAKING_ETHER', 
        'Arbitrary External Call': 'ARBITRARY_EXTERNAL_CALL',
        'ARBITRARY_EXTERNAL_CALL': 'ARBITRARY_EXTERNAL_CALL',
        "Reentrancy": "REENTRANCY",
        "REENTRANCY": "REENTRANCY",
    }
    
    def __init__(self):
        self.contract_id_to_name = {}
        self.ast_cache = {}  # Cache AST objects per source file
    
    def _normalize_bug_type(self, bug_type: str) -> str:
        """Normalize bug type to standard format."""
        return self.BUG_TYPE_MAP.get(bug_type, bug_type)
    
    def _create_ast(self, source_path: str, compiler_version: str = None) -> Optional[SolidityAst]:
        """Create and cache AST object for source file."""
        cache_key = (source_path, compiler_version or "")
        if cache_key in self.ast_cache:
            return self.ast_cache[cache_key]
        
        try:
            if source_path.endswith(".json"):
                ast = SolidityAst(source_path, etherscan=True)
            elif compiler_version and compiler_version.strip():
                ast = SolidityAst(source_path, compiler_version)
            else:
                ast = SolidityAst(source_path)
            self.ast_cache[cache_key] = ast
            return ast
        except Exception as e:
            print(f"Error creating AST for {source_path}: {e}")
            return None
    
    def _extract_source_info(self, pc: int, contract_name: str, ast: SolidityAst) -> Tuple[List[int], str]:
        """Extract line numbers and source fragment from PC."""
        # print(f"Extracting source info for PC {pc} in contract {contract_name}")
        try:
            if pc > 0:
                frag = ast.source_by_pc(contract_name, pc, deploy=False)
                fragment = frag['fragment'].strip()
                linenums = frag['linenums']
            else:
                # PC is 0, get contract-level info
                contract = ast.contract_by_name(contract_name)
                fragment = f"contract {contract_name}"
                linenums = contract.line_num
            # print(f"Fragment: {fragment}")
            # print(f"Linenums: {linenums}")
            # Determine line range
            if len(linenums) == 2:
                line_range = [linenums[0], linenums[1]]
            else:
                line_range = [linenums[0], linenums[0]]
            
            return line_range, fragment
            
        except Exception as e:
            print(f"Error mapping PC {pc} for contract {contract_name}: {e}")
            return [0, 0], "Unable to map source"
    
    def _should_filter_bug(self, fragment: str, bug_type: str, line_range: List[int]) -> bool:
        """Determine if bug should be filtered out as likely false positive."""
        line_span = line_range[1] - line_range[0]
        
        # Filter multi-line function/contract definitions
        if line_span >= 3:
            return True
        if bug_type == "INTEGER_OVERFLOW" or bug_type == "INTEGER_UNDERFLOW":
            # Filter integer overflow/underflow bugs if no arithmetic operators are in the fragment
            if '+' not in fragment and '-' not in fragment and '*' not in fragment:
                return True
        # Filter assertion failures without assert keyword
        if bug_type == 'ASSERTION_FAILURE' and "assert" not in fragment:
            return True
            
        return False
    
    def _parse_bug_time(self, bug_time) -> float:
        """Parse bug time from various formats."""
        if isinstance(bug_time, str):
            return float(bug_time.replace('s', ''))
        return float(bug_time) if bug_time else 0.0
    
    def process_result_entry(self, result: Dict, skip_source_info: bool = False, dataset_path: str = None) -> List[Bug]:
        """Process a single result entry and extract bugs with source info."""
        contract_name = result.get('contract_name', '')
        contract_id = result.get('address', '')
        sol_file_path = result.get('sol_file_path', '')
        if dataset_path:
            sol_file_path = os.path.join(dataset_path, sol_file_path.split('/')[-1])
            if not os.path.exists(sol_file_path):
                # guessing filepath 
                sol_file_path = result.get('sol_file_path', '')
                if len(sol_file_path.split('/')) > 2:
                    sol_file_path = os.path.join(dataset_path, sol_file_path.split('/')[-2], sol_file_path.split('/')[-1])
                
        compiler_version = result.get('compiler_version', '')
        bugs_data = result.get('bugs', [])
        
        if not all([contract_name, contract_id, sol_file_path, bugs_data]):
            return []
        
        # Store contract mapping
        self.contract_id_to_name[contract_id] = contract_name
        if not skip_source_info:
            # Create AST
            ast = self._create_ast(sol_file_path, compiler_version)
            if not ast:
                return []
        else: 
            ast = None
        
        processed_bugs = []
        for i, bug_data in enumerate(bugs_data):
            try:
                # Extract bug information
                bug_type = self._normalize_bug_type(bug_data.get('bugType', 'UNKNOWN'))
                pc = bug_data.get('bugPC', 0)
                method = bug_data.get('method', '')
                bug_time = self._parse_bug_time(bug_data.get('bugTime', 0))
                bug_id = bug_data.get('id', f'bug_{i}')

                # For Reentrancy, Leaking Ether, Arbitrary External Call: only report contract and method
                if bug_type in ['REENTRANCY', 'LEAKING_ETHER', 'ARBITRARY_EXTERNAL_CALL'] or skip_source_info:
                    # print(f"Skipping {bug_type} for {contract_name} {method}")
                    bug = Bug(
                        id=bug_id,
                        bug_type=bug_type,
                        contract_name=contract_name,
                        method=method,
                        pc=pc,
                        time=bug_time,
                        line_number=[0, 0],
                        fragment="",
                        source_path=Path(sol_file_path).name
                    )
                    # print(f"Appending {bug_type} for {contract_name} {method}")
                    processed_bugs.append(bug)
                    continue

                # Get source information (default path)
                line_range, fragment = self._extract_source_info(pc, contract_name, ast)
                # Apply filtering
                if self._should_filter_bug(fragment, bug_type, line_range):
                    continue
                bug = Bug(
                    id=bug_id,
                    bug_type=bug_type,
                    contract_name=contract_name,
                    method=method,
                    pc=pc,
                    time=bug_time,
                    line_number=line_range,
                    fragment=fragment,
                    source_path=Path(sol_file_path).name
                )
                processed_bugs.append(bug)
                
            except Exception as e:
                print(f"Error processing bug {i} in {contract_name}: {e}")
                continue
        
        return processed_bugs
    
    def load_groundtruth(self, groundtruth_file: str) -> Dict[str, List[int]]:
        """Load groundtruth from CSV file."""
        groundtruth = {}
        try:
            with open(groundtruth_file, 'r') as f:
                csv_reader = csv.reader(f)
                for row in csv_reader:
                    if len(row) >= 2:
                        contract_id = row[0].strip()
                        line_numbers = [int(line.strip()) for line in row[1].split('/') if line.strip().isdigit()]
                        if line_numbers:
                            groundtruth[contract_id] = line_numbers
        except Exception as e:
            print(f"Error reading groundtruth file: {e}")
        return groundtruth
    
    def match_with_groundtruth(self, bugs_by_contract: Dict[str, List[Bug]], 
                              groundtruth: Dict[str, List[int]], 
                              tolerance: int = 2,
                              only_tested_contracts: bool = False) -> MatchResult:
        """Match detected bugs with groundtruth.
        
        Args:
            bugs_by_contract: Dictionary mapping contract IDs to lists of detected bugs
            groundtruth: Dictionary mapping contract IDs to lists of groundtruth line numbers
            tolerance: Line number tolerance for matching (±tolerance)
            only_tested_contracts: If True, only consider contracts in input file for false negatives
        """
        matches = []
        other_detections = []
        false_negatives = []
        cve_discovery_times = {}
        contracts_with_matches = set()  # Track contracts that have at least one match
        
        # Count totals
        total_detected = sum(len([b for b in bugs if b.bug_type in ['INTEGER_OVERFLOW', 'INTEGER_UNDERFLOW']]) 
                           for bugs in bugs_by_contract.values())
        total_groundtruth = sum(len(lines) for lines in groundtruth.values())
        
        # Process each contract
        for contract_id, gt_lines in groundtruth.items():
            # Skip contracts not in input file if only_tested_contracts is True
            if only_tested_contracts and contract_id not in bugs_by_contract:
                continue
                
            contract_bugs = bugs_by_contract.get(contract_id, [])
            overflow_underflow_bugs = [b for b in contract_bugs if b.bug_type in ['INTEGER_OVERFLOW', 'INTEGER_UNDERFLOW']]
            matched_gt_lines = set()
            contract_has_match = False
            
            # Check each detected bug
            for bug in overflow_underflow_bugs:
                detected_line = bug.line_number[0]
                matched = False
                
                for gt_line in gt_lines:
                    if abs(detected_line - gt_line) <= tolerance and gt_line not in matched_gt_lines:
                        matches.append({
                            'contract_id': contract_id,
                            'contract_name': self.contract_id_to_name.get(contract_id, contract_id),
                            'detected_line': detected_line,
                            'groundtruth_line': gt_line,
                            'bug_type': bug.bug_type,
                            'fragment': bug.fragment,
                            'time': bug.time
                        })
                        matched_gt_lines.add(gt_line)
                        matched = True
                        contract_has_match = True
                        
                        # Track discovery time
                        if contract_id not in cve_discovery_times:
                            cve_discovery_times[contract_id] = bug.time
                        else:
                            cve_discovery_times[contract_id] = min(cve_discovery_times[contract_id], bug.time)
                        break
                
                if not matched:
                    other_detections.append({
                        'contract_id': contract_id,
                        'contract_name': self.contract_id_to_name.get(contract_id, contract_id),
                        'line_number': detected_line,
                        'bug_type': bug.bug_type,
                        'fragment': bug.fragment,
                        'time': bug.time
                    })
            
            # Track contracts with matches
            if contract_has_match:
                contracts_with_matches.add(contract_id)
            
            # Only add false negatives for contracts with NO matches
            if not contract_has_match:
                for gt_line in gt_lines:
                    false_negatives.append({
                        'contract_id': contract_id,
                        'contract_name': self.contract_id_to_name.get(contract_id, contract_id),
                        'groundtruth_line': gt_line
                    })
        
        # Handle contracts with detections but no groundtruth
        for contract_id, bugs in bugs_by_contract.items():
            if contract_id not in groundtruth:
                overflow_underflow_bugs = [b for b in bugs if b.bug_type in ['INTEGER_OVERFLOW', 'INTEGER_UNDERFLOW']]
                for bug in overflow_underflow_bugs:
                    other_detections.append({
                        'contract_id': contract_id,
                        'contract_name': self.contract_id_to_name.get(contract_id, contract_id),
                        'line_number': bug.line_number[0],
                        'bug_type': bug.bug_type,
                        'fragment': bug.fragment,
                        'time': bug.time
                    })
        
        return MatchResult(
            matches=matches,
            other_detections=other_detections,
            false_negatives=false_negatives,
            total_detected=total_detected,
            total_groundtruth=total_groundtruth,
            cve_discovery_times=cve_discovery_times
        )


def get_source_line(file_path: str, line_number: int, dataset_path: str = None) -> str:
    """Get source line from file."""
    try:
        # If dataset_path is provided, use it directly with the filename
        if dataset_path:
            filename = Path(file_path).name
            full_path = Path(dataset_path) / filename
            with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()
                if 1 <= line_number <= len(lines):
                    return lines[line_number - 1].strip()
        else:
            # Use original file_path
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()
                if 1 <= line_number <= len(lines):
                    return lines[line_number - 1].strip()
    except Exception:
        pass
    return "N/A"


def print_results(result: MatchResult, contract_id_to_name: Dict[str, str], output_file: str = None, dataset_path: str = None):
    """Print comprehensive results in a clean format."""
    print("\n" + "="*60)
    print("BUG DETECTION RESULTS")
    print("="*60)
    # CVE discovery times
    if result.cve_discovery_times:
        print(f"\n{'CVE DISCOVERY TIMES':<40}")
        print("-" * 40)
        for contract_id in sorted(result.cve_discovery_times.keys()):
            contract_name = contract_id_to_name.get(contract_id, contract_id)
            time = result.cve_discovery_times[contract_id]
            print(f"{contract_id} ({contract_name}): {time:.3f}s")
    
    # Successful matches
    if result.matches:
        print(f"\n{'SUCCESSFUL MATCHES':<60}")
        print("-" * 60)
        for match in result.matches:
            diff = match['detected_line'] - match['groundtruth_line']
            diff_str = f" ({diff:+d})" if diff != 0 else ""
            print(f"{match['contract_id']} | Line {match['detected_line']} -> {match['groundtruth_line']}{diff_str} | {match['bug_type']}")
            print(f"  {match['fragment'][:80]}...")
    
  

    print(f"\nNote: Contracts with any matches are excluded from false negatives")
    if len(result.false_negatives) > 0:
        fn_contracts = set(fn['contract_id'] for fn in result.false_negatives)
        print(f"False negative CVEs: {', '.join(sorted(fn_contracts))}")

    if output_file:
        with open(output_file, 'w') as f:
            json.dump(asdict(result), f, indent=2)
            print(f"Results saved to {output_file}")


def main():
    """Main function."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Extract bug line mappings from JSON results")
    parser.add_argument('input_file', help='Input JSON results file')
    parser.add_argument('-o', '--output', help='Output JSON file')
    parser.add_argument('-g', '--groundtruth', help='Groundtruth CSV file')
    parser.add_argument('-t', '--tolerance', type=int, default=2, help='Line tolerance for matching')
    parser.add_argument('--only-tested', action='store_true', 
                       help='Only consider contracts in input file for false negatives (skip untested contracts)')
    parser.add_argument('--skip-source-info', action='store_true', 
                       help='Skip source info for certain bug types')
    parser.add_argument('--dataset-path', help='Path to dataset folder containing contract files')
    args = parser.parse_args()
    
    if not Path(args.input_file).exists():
        print(f"Error: Input file {args.input_file} does not exist")
        sys.exit(1)
    
    # Load and process results
    processor = BugProcessor()
    
    try:
        with open(args.input_file, 'r') as f:
            results = json.load(f)
    except Exception as e:
        print(f"Error reading input file: {e}")
        sys.exit(1)
    
    # Process all results
    all_bugs = {}
    for result in results:
        contract_id = result.get('address')
        if contract_id:
            bugs = processor.process_result_entry(result, args.skip_source_info, args.dataset_path)
            if bugs:
                all_bugs[contract_id] = bugs
                print(f"Processed {len(bugs)} bugs from {contract_id}")
    
    # Save processed results
 
    # Groundtruth comparison
    if args.groundtruth and Path(args.groundtruth).exists():
        groundtruth = processor.load_groundtruth(args.groundtruth)
        match_result = processor.match_with_groundtruth(all_bugs, groundtruth, args.tolerance, args.only_tested)
        print_results(match_result, processor.contract_id_to_name, args.output, args.dataset_path)
    elif args.output:
        with open(args.output, 'w') as f:
            json.dump({k: [asdict(bug) for bug in v] for k, v in all_bugs.items()}, f, indent=2)
            print(f"Results saved to {args.output}")
        
    print(f"\nProcessed {len(all_bugs)} contracts total")


if __name__ == "__main__":
    main()
