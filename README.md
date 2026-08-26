# UnlinkPCN Code

This repository contains the source code for the implementation and evaluation of **UnlinkPCN: Payer-Payee Unlinkability without an Honest Intermediary**.

Only code and this README are kept in this directory. Experimental results, figures, notebooks, papers, datasets, cache files, and generated build outputs are not included.

## Structure

```text
UnlinkPCNs/
  README.md
  contracts/
    ShadowPayChannels.sol
  java/
    pom.xml
    src/main/java/
      org/aion/tetryon/    BN128 pairing and curve wrapper classes
      shadowpay/           UnlinkPCN and baseline benchmark code
    src/test/java/
      shadowpay/           unit tests
  scripts/
    run_implementation_overhead.py
    run_static_routing_experiment.py
    prepare_ln_snapshot.py
  src/
    Lightning Network topology and routing simulation code
```

Some Java package and class names still contain the historical name `shadowpay`. This is only an internal implementation name; the protocol should be referred to as **UnlinkPCN**.

## Requirements

- Python 3.10+
- JDK 11+
- Maven 3.8+
- Node.js/npm, only if compiling the Solidity contract
- A local Ganache-compatible Ethereum test chain, only for gas benchmarks

Python packages used by the scripts include:

```text
zstandard
```

Install it with:

```bash
python -m pip install zstandard
```

## Build and Test

```bash
cd java
mvn -q test
mvn -q -DskipTests package
cd ..
```

The Java implementation uses BN128/G1 operations through `org/aion/tetryon` and `shadowpay.Bn128`.

If your platform needs a separately built BN128 native/JNI library, provide it through `java.library.path`:

```bash
python scripts/run_implementation_overhead.py \
  --mode computation \
  --java-library-path /path/to/native/bn128/library
```

## Off-chain Experiments

Communication overhead:

```bash
python scripts/run_implementation_overhead.py --mode communication
```

Computational overhead:

```bash
python scripts/run_implementation_overhead.py \
  --mode computation \
  --payments 1000 \
  --offchain-rounds 1 \
  --min-intermediaries 1 \
  --max-intermediaries 6 \
  --intermediary-fee 0 \
  --schemes AMHL,LockSig,Blitz,UnlinkPCN
```

## On-chain Gas Experiment

Compile the Solidity contract:

```bash
npx -y solc@0.8.20 --bin --abi contracts/ShadowPayChannels.sol -o build/contracts
```

Run the gas benchmark against a local test chain:

```bash
python scripts/run_implementation_overhead.py \
  --mode gas \
  --ganache-url http://127.0.0.1:7545 \
  --contract-bin build/contracts/ShadowPayChannels.bin \
  --accounts-file java/paper/users.txt
```

Use only local test-chain accounts.

## Routing Experiment

Place the Lightning Network snapshot at:

```text
data/ln/lngraph_2021_11_25__15_02.json.zst
```

Prepare the normalized topology:

```bash
python scripts/prepare_ln_snapshot.py \
  --input data/ln/lngraph_2021_11_25__15_02.json.zst \
  --output data/ln/ln_snapshot.csv
```

Run the routing experiment:

```bash
python scripts/run_static_routing_experiment.py
```

Generated outputs are written by the scripts at runtime and are intentionally not part of this cleaned code directory.
