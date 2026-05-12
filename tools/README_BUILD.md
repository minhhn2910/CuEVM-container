We provided prebuilt binaries to run directly on our docker container. To rebuild the binaries on new system, the below are the steps:

##### (Optional) Build CuEVM library mode. Please refer to CuEVM/README.md for more details of other building mode and dependencies (cJSON, GMP etc)
1. `cd /app/cuevm-fuzz/CuEVM ; rm -rf build`
2. `cmake -DBUILD_GO_LIBRARY=ON -DENABLE_EIP_3155=OFF -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCUDA_COMPUTE_CAPABILITY=89 -S . -B build` . This assumes that your system has CUDA compute capability 8.9 (i.e. RTX 5000), please modify the flag for other GPUs. We have tested on sm_86 and sm_89.
3. `cmake --build build -j $(nproc) --clean-first`

##### (Optional) Build CuEVM-fuzz (requires go 1.23.0, only can be done after builiding CuEVM lib and the libcuevm_go.so is available in `CuEVM/build/libcuevm_go.so`)
1. `cd CuEVM-fuzz`
2. `go build -o cuevm_fuzz`

##### Rebuild Docker Image
If you would like to use `benchmarker` container again with new binaries, please copy them and rebuild
1. `cd /app/benchmark-container/cuevm-fuzz`
2. `cp CuEVM/build/libcuevm_go.so .`
3. `cp CuEVM-fuzz/cuevm_fuzz cuevm_fuzz`
4. `cd .. ; docker buildx build -t benchmarker -f CUDA-Dockerfile .`

##### Test Running CuEVM fuzzing mode 
1. `cd cuevm-fuzz/test_run`
2. `../cuevm_fuzz fuzz --config medusa.json`
