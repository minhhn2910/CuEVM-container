# CuEVM Container

This repository packages a Docker-based reproducible environment for experimenting with [CuEVM](https://github.com/minhhn2910/CuEVM) (GPU-native EVM) and [medusa-cuevm](https://github.com/minhhn2910/medusa-cuevm) (CuEVM-backed fuzzer built on Medusa 1.2.1). The image exposes three workflows for CuEVM:

1. **Uninstrumented CuEVM speed benchmark** — measure raw GPU EVM throughput on the ERC-20 and Uniswap-v3 workloads bundled in `uninstrumented-EVM-experiment/`.
2. **CuEVM correctness on the Ethereum tests** — line-by-line EIP-3155 trace comparison against `go-ethereum` 1.14.12 over the `GeneralStateTests` suite.
3. **CuEVM-backed fuzzing with medusa-cuevm** — end-to-end smart-contract fuzzing using the GPU-accelerated EVM as the execution backend.

## System requirements

Tested on:
* Ubuntu 24.04 LTS, CUDA 12.4+ 
* NVIDIA RTX 5000 Ada, A100, H100 (CUDA compute capability `sm_86` and above)

The image is compiled with `-DCUDA_COMPUTE_CAPABILITY="86;89;90"`. Edit this value in `Dockerfile` if you target a different GPU before building. A working [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) is required so that the container can access the GPU (`docker run --gpus all`).

## Repository layout

```
.
├── CuEVM/                          # submodule -> minhhn2910/CuEVM @ v2
├── medusa-cuevm/                   # submodule -> minhhn2910/medusa-cuevm @ gpu
├── python-dependencies/
│   └── requirements.txt            # pip-installed forks (slither, crytic-compile, solc-json-parser)
├── binaries/                       # prebuilt helpers (CuEVM standalone, goevmlab runtest, solc, …)
├── json-templates/                 # medusa-cuevm fuzzing config templates
├── scripts/                        # benchmark / parsing scripts
├── uninstrumented-EVM-experiment/  # workload inputs (erc20, uniswap-v3)
└── Dockerfile                      # cuevm image definition
```

The two source dependencies are tracked as git submodules:

| Path             | Upstream                                                | Branch |
| ---------------- | ------------------------------------------------------- | ------ |
| `CuEVM/`         | <https://github.com/minhhn2910/CuEVM>                   | `v2`   |
| `medusa-cuevm/`  | <https://github.com/minhhn2910/medusa-cuevm>            | `gpu`  |

Python dependencies (required for medusa-cuevm etherscan mode and bug line number mapping) are preinstalled from `python-dependencies/requirements.txt`.

## Build the `cuevm` image

```bash
# Clone with submodules (or run `git submodule update --init --recursive` if you forgot).
git clone --recurse-submodules <this-repo-url> cuevm-container
cd cuevm-container

docker buildx build -t cuevm -f Dockerfile .
```

## Start a container

All three workflows below run inside the same `cuevm` image. Pass `--user` so that files created inside the container are owned by your host user (avoids root-owned files in bind mounts):

```bash
docker run --rm --gpus all -it --user "$(id -u):$(id -g)" -v "$(pwd)":/app -w /app cuevm
```

For systems where `--gpus all` alone is not enough, pass the device nodes explicitly:

```bash
docker run --device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm \
           --rm --gpus all -it --user "$(id -u):$(id -g)" -v "$(pwd)":/app -w /app cuevm
```
For system with multiple GPUs, it's recommended to test the single-GPU version of cuevm first by setting the `--gpus` flag in docker run or by the environment variable `CUDA_VISIBLE_DEVICES=0`. 
**Important:** Run `nvidia-smi` inside the container to verify GPUs are accessible before next steps.

## 1. Uninstrumented CuEVM speed benchmark

Measure raw EVM throughput on the workloads in `uninstrumented-EVM-experiment/data/`. Each script runs CuEVM three times and reports per-run kernel time and the averaged transactions-per-second throughput.

```bash
# ERC-20 transfer workload 500,000 clones (higher to utilize all GPU resource, adjust the clones count down for smaller GPUs).
./scripts/benchmark_erc20.sh 500000

# Sample output from RTX5000 
Run 1 with 500000 clones...
  Time: 57.611263 ms, Throughput: 8678858.51 tx/s
Run 2 with 500000 clones...
  Time: 57.696194 ms, Throughput: 8666082.90 tx/s
Run 3 with 500000 clones...
  Time: 57.853951 ms, Throughput: 8642452.09 tx/s
---------------------------------
Average throughput: 8662464.50 tx/s


# Uniswap-v3 single-pool workload (default: 100k transactions).
./scripts/benchmark_uniswap.sh
```

Both scripts invoke the prebuilt `binaries/CuEVM/CuEVM_notrace`.

## 2. CuEVM correctness on the Ethereum tests

We use the [cassc/goevmlab](https://github.com/cassc/goevmlab) fork (`add-cuevm` branch, extends [holiman/goevmlab](https://github.com/holiman/goevmlab)) to perform a line-by-line comparison of EIP-3155 traces between `go-ethereum` and CuEVM. Every trace line must match (gas, stack content, memory size), final stateroot is skipped. The comparison driver `binaries/goevmlab-runtest` source code can be rebuilt from source as follows (you can skip this step):

```bash
git clone -b add-cuevm https://github.com/cassc/goevmlab
cd goevmlab ; go build -o goevmlab-runtest ./cmd/runtest
cp goevmlab-runtest /path/to/cuevm-container/binaries/goevmlab-runtest
```

The reference binary (`goevm-1.14.12`) is built from the official [go-etherem release](https://github.com/ethereum/go-ethereum/releases/tag/v1.14.12).

Check the correctness of the speed benchmark workload:

```bash
python3 /app/scripts/run-ethtest-without-stateroot-comparison.py \
    --runtest-bin ./binaries/goevmlab-runtest \
    --geth ./binaries/goevm-1.14.12 \
    --cuevm ./binaries/CuEVM/CuEVM_withtrace \
    --ignore-errors \
    -t /tmp/ethtest \
    -i /app/uninstrumented-EVM-experiment/
```

Run the full Ethereum `GeneralStateTests` (shanghai) suite bundled in the image at `/ethereum-tests-shanghai`:

```bash
python3 /app/scripts/run-ethtest-without-stateroot-comparison.py \
    --runtest-bin ./binaries/goevmlab-runtest \
    --geth ./binaries/goevm-1.14.12 \
    --cuevm ./binaries/CuEVM/CuEVM_withtrace \
    --ignore-errors \
    -t /tmp/ethtest \
    -i /ethereum-tests-shanghai
```

The folders `stQuadraticComplexityTest`, `stTimeConsuming`, and `vmPerformance` are skipped because they contain stress tests that exceed the log printing buffer size and routinely time out. For a faster test run on essential functionality, consider `-i /ethereum-tests-shanghai/VMTests` (pass rate 100%)

## 3. Fuzzing with medusa-cuevm

`medusa-cuevm` is the GPU-accelerated fuzzer built on Medusa 1.2.1; it offloads EVM execution to CuEVM through `libcuevm_go.so`. The image installs the binary at `/usr/local/bin/medusa-cuevm`.

### Fuzz a single contract

Copy one of the templates in `json-templates/` and adjust it for your target (compiler version, contract name, source path), then run:

```bash
medusa-cuevm fuzz --config my_medusa_config.json
```

Sample results 

```bash 
⇾ [FAILED] Assertion Test: Test.bug1()
Test for method "Test.bug1()" resulted in an Assertion Failure after the following call sequence:
Bug PC: 285
[Call Sequence]
1) Test.set1(uint256)(69) (block=30342, time=515084, gas=12500000, gasprice=1, value=0, sender=0x00000000000000000000000000000000CaFECAfE)
2) Test.bug1()() (block=30343, time=515085, gas=12500000, gasprice=1, value=0, sender=0x0000000000000000000000000000000000020000)

⇾ [FAILED] Assertion Test: Test.bug2(uint256)
Test for method "Test.bug2(uint256)" resulted in an Integer Overflow after the following call sequence:
Bug PC: 259
[Call Sequence]
1) Test.bug2(uint256)(115792089237316195423570985008687907853269984665640564039448360635876274864128) (block=87433, time=2134373, gas=12500000, gasprice=1, value=0, sender=0x00000000000000000000000000000000C0DE0001)

...

CuEVM Debug: output Compiling with solc version: 0.7.6
CuEVM Debug: pc 259 frag {'pc': 259, 'linenums': [19, 19], 'fragment': 'counter2*input', 'fid': 'source.sol', 'begin': 406, 'end': 420, 'source_idx': 0, 'source_path': 'source.sol'}
CuEVM Debug: bug_type 19 fragment=counter2*input, expected_op=*, is_yul=False
Bug found: PC={pc}, type={bug_type}, fragment={fragment}
********************************************************************************
CuEVM Debug: Found 2 valid bugs and 0 false positives:
  CuEVM_BUG_REPORT 0: Contract=Test, Method=bug2, Type=19, PC=259, Time=1.122268
  CuEVM_BUG_REPORT 1: Contract=Test, Method=bug1, Type=255, PC=285, Time=1.122330

```

For sample flag (to disable solc install, to fuzz etherscan json or standard json etc), please find the flags at json templates:
 * `json-templates/medusa-template-solidity.json` 
 * `json-templates/medusa-template-etherscan.json`
 * `json-templates/medusa-template-etherscan-noinstall.json`

Raw bug reports, corpora, and coverage are written under `crytic-export/coverage/` inside the working directory.

