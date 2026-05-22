# Prebuilt UnixBench Binaries

This directory contains pre-compiled UnixBench binaries for systems without gcc/make/perl.

## Directory Structure

```
prebuilt/
├── x86_64/                    # x86_64 architecture
│   ├── pgms/                  # Pre-compiled binaries
│   │   ├── arithoh
│   │   ├── context1
│   │   ├── dhry2reg
│   │   ├── whetstone-double
│   │   └── ...
│   └── perl                   # Portable Perl (optional)
│
├── arm64/                     # ARM64 architecture
│   ├── pgms/
│   └── perl
│
└── README.md
```

## Building Prebuilt Binaries

### On a Linux machine with gcc/make:

```bash
# 1. Navigate to UnixBench source
cd byte-unixbench-master/UnixBench

# 2. Compile with static linking
make all LDFLAGS="-static" 2>/dev/null || make all

# 3. Copy binaries to prebuilt directory
mkdir -p ../../../prebuilt/$(uname -m)/pgms
cp pgms/* ../../../prebuilt/$(uname -m)/pgms/

# 4. (Optional) Include portable Perl
# For CentOS/RHEL:
yum install perl-core
cp /usr/bin/perl ../../../prebuilt/$(uname -m)/perl

# For Ubuntu/Debian:
apt-get install perl
cp /usr/bin/perl ../../../prebuilt/$(uname -m)/perl
```

### Required Binaries

The following binaries should be present in `pgms/`:

| Binary | Test |
|--------|------|
| arithoh | Arithmetic operations (optimized) |
| arith | Arithmetic operations |
| context1 | Context switching |
| dhry2reg | Dhrystone 2 using registers |
| whetstone-double | Double-precision Whetstone |
| execl | Execl throughput |
| fstime | File copy timing |
| fsbuffer | File buffer I/O |
| fsdisk | Disk I/O |
| pipe | Pipe throughput |
| spawn | Process creation |
| syscall | System call overhead |

## Architecture Support

| Architecture | Directory | Status |
|--------------|-----------|--------|
| x86_64 | x86_64/ | Build required |
| ARM64 | arm64/ | Build required |

## Notes

- Static linking (`LDFLAGS="-static"`) ensures binaries work on systems with different glibc versions
- Portable Perl requires the Time::HiRes module for accurate timing
- If Perl is not included, the Run script will try to use system Perl
