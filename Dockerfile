FROM nvidia/cuda:12.8.0-devel-ubuntu24.04

# Set environment variables
ENV DEBIAN_FRONTEND=noninteractive

# Update and install basic dependencies.
# Keep `apt-get update` and `apt-get install` in the same RUN so the package
# index is never served from a stale BuildKit cache layer (which causes
# "Unable to fetch some archives" failures when upstream mirrors rotate).
RUN apt-get update && apt-get install -y \
        build-essential \
        ca-certificates \
        cmake \
        curl \
        git \
        wget \
        unzip \
        z3 \
        libz3-dev \
        libfontconfig1 \
        python3 \
        python3-pip \
        pipx \
        libcjson1 \
        libcjson-dev \
    && rm -rf /var/lib/apt/lists/*

# Go toolchain (required for building medusa-cuevm; medusa-cuevm/go.mod requires go 1.23+)
ARG GO_VERSION=1.23.3
RUN curl -fsSL "https://go.dev/dl/go${GO_VERSION}.linux-amd64.tar.gz" \
        | tar -C /usr/local -xzf -
ENV PATH="/usr/local/go/bin:${PATH}"

# Python dependencies (forked branches are pinned via git+https in requirements.txt).
RUN pip3 install beautifulsoup4 --break-system-packages
COPY python-dependencies/requirements.txt /tmp/requirements.txt
RUN pip3 install --break-system-packages --no-cache-dir -r /tmp/requirements.txt

# Build the CuEVM dynamic library (libcuevm_go.so) from the CuEVM submodule (branch: v2).
# Adjust CUDA_COMPUTE_CAPABILITY to match the target GPU(s) before building.
COPY CuEVM /app/CuEVM
RUN cmake -DBUILD_GO_LIBRARY=ON \
          -DENABLE_EIP_3155=OFF \
          -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
          -DCUDA_COMPUTE_CAPABILITY="86;89" \
          -S /app/CuEVM -B /app/CuEVM/build \
    && cmake --build /app/CuEVM/build -j "$(nproc)" --clean-first \
    && cp /app/CuEVM/build/libcuevm_go.so /usr/local/lib/

# Build medusa-cuevm from the medusa-cuevm submodule (branch: gpu).
# Its CGo flags reference ../../CuEVM-internal, so expose CuEVM under that path
# so the relative include/lib lookup succeeds at build time.
COPY medusa-cuevm /app/medusa-cuevm
RUN ln -sfn /app/CuEVM /app/CuEVM-internal \
    && cd /app/medusa-cuevm \
    && go build -trimpath -ldflags="-s -w" -o /usr/local/bin/medusa-cuevm .

# Pre-installed solc / solc-select caches.
#
# The README tells users to run the container with `--user "$(id -u):$(id -g)"`.
# With that flag the host UID/GID has no entry in the container's /etc/passwd,
# so bash defaults $HOME to `/` and the caches under /root/ are unreachable
# anyway (mode 700). Instead we host them in a shared, world-writable home
# directory and force HOME to point at it via ENV, which applies to root as
# well as arbitrary --user invocations.
#
# We also export SOLCX_BINARY_PATH so py-solc-x picks up the cache even if a
# caller overrides HOME.
ENV HOME=/opt/cuevm-home
ENV SOLCX_BINARY_PATH=/opt/cuevm-home/.solcx
RUN mkdir -p /opt/cuevm-home && chmod 1777 /opt/cuevm-home
COPY binaries/solc-binaries/solcx-binaries /opt/cuevm-home/.solcx
COPY binaries/solc-binaries/solc-select-binaries /opt/cuevm-home/.solc-select
RUN chmod -R a+rwX /opt/cuevm-home/.solcx /opt/cuevm-home/.solc-select

COPY binaries/CuEVM/CuEVM_notrace /usr/local/bin/
COPY binaries/CuEVM/CuEVM_withtrace /usr/local/bin/
COPY binaries/goevmlab-runtest /usr/local/bin/

WORKDIR /tmp
RUN wget https://github.com/ethereum/tests/archive/refs/heads/shanghai.zip \
    && unzip shanghai.zip \
    && mv /tmp/tests-shanghai/GeneralStateTests /ethereum-tests-shanghai \
    && rm -f shanghai.zip \
    && rm -rf tests-shanghai

RUN ldconfig

# Set working directory
WORKDIR /app
