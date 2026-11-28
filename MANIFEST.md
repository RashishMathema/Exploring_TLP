# Assignment 6 source and evidence manifest

Target repository: https://github.com/RashishMathema/Exploring_TLP

- `README.md`: ordered Ubuntu setup, execution, evidence collection, and troubleshooting.
- `configs/tlp_minor.py`: ARM MinorCPU shared-memory configuration and ROI control.
- `workloads/daxpy.c`: original, commented pthread implementation; no instructor kernel was supplied.
- `workloads/hello.c`: separate simulator installation check.
- `tools/build.sh`: reproducible ARM cross-compilation and binary inspection.
- `tools/inspect_source.py`: local simulator source and revision capture.
- `tools/run_sweep.py`: Hello World, four-case smoke, and 24-case full experiment.
- `tools/collect.py`: validated raw-statistics extraction and same-FU speedup calculation.
- `tools/show_evidence.py`: printable actual-run summary.
- `tools/plot_results.py`: plots only a complete measured sweep.
- `tools/validate_native.py`: 64 host arithmetic/threading checks.
- `tools/test_collect.py`: three parser unit tests; fixture numbers are not measurements.
- `requirements.txt`: plotting dependency manifest; gem5 and cross-compiler are separate system requirements.
- `evidence/native_validation.json`, `evidence/native_validation.log`: actual host correctness checks.
- `STATUS.json`: explicit verification and publication status at packaging time.

Generated locally after running: ARM binaries, raw per-run console/config/stats files,
ROI metadata, per-core tables, aggregate CSV/JSON, and plots. These are not present
as simulated results in this package. See README for screenshot requirements.
