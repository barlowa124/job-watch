# Fresh-clone verification, 2026-10-30 (job-search chat)

Each repo was cloned fresh into /tmp and exercised with the commands from its
handoff file. Results below are observed output, not copied claims.

mmu-verification (90b2220): `scripts/build_sim.sh build` after `source
scripts/toolchain.sh` verilated clean and produced `build/mmu_sim`. The
command `python3 scripts/run_regression.py --seeds 100 --out results-verify`
ended with `REGRESSION runs=600 checks=108000 failures=0 sva_fail=0
bad_runs=0`, reproducing the handoff numbers exactly. VERIFIED.

agent-incident-hunt (83890a0): `python3 -m pytest tests/ -q` reported 12
passed in 0.02s. VERIFIED.

agent-syscall-trace (65ce167): `cargo test` reported 9 passed, 0 failed. The
adversarial suite covered tampering, truncation, forked children, shell
wrappers, and io_uring. VERIFIED.

k8s-platform-lab (eddbc5b): `go test ./...` with `~/.local/opt/k8s-lab/bin` on
PATH ran 5 tests in internal/controller, all passing. The e2e scripts need the
local kwok/apiserver toolchain, so only the test_command was rerun. VERIFIED.

concept-erasure-lab (9b6ef34): `pytest tests -q` under the project's own
`.venv` (torch 2.15.0+cu132) reported 5 passed, including the check against
the reference concept-erasure package. VERIFIED.

lean-chain-proofs (9464a3c): `lake build ChainProofs` under
`~/.local/opt/lean` (Lean 4.35.0) completed with zero errors and no `sorry`
in the ChainProofs sources. `python3 tools/propose.py --check-gold` reported
8/8 lemmas PASS. VERIFIED.

Verdict: all six handoffs reproduce. Lines 1767-1772 of
`applications_log.txt` moved from PENDING-PROJECT to PROJECT-VERIFIED.

## Second-pass addendum, 2026-10-30 (builder chat)

k8s-platform-lab advanced to `5d2435c` after this file's run, adding Prometheus
metrics, OTel spans, the kustomization and ArgoCD manifests, and the measured
rolling-upgrade and pod-kill recovery. Re-verified at the new SHA: `go test
./...` passes all 5 tests in internal/controller, `results/recovery.log` holds
the 198 ms rollout and 176 ms pod-kill numbers, and `results/previewctl.log`
holds the `previewapp.reconcile` spans. It advanced again to `30862fc` in this
pass: `down.sh` omitted previewctl and gitopsd and left apiserver and etcd
running under pkill -f, so it now kills by comm and waits for apiserver exit;
`up.sh` waited on `curl -sk` which accepts a 500 readyz body, now `-sfk`.
Both scripts were re-run live: `up.sh` ends `up: 1 node(s)`, `down.sh` leaves
zero cluster processes.
agent-syscall-trace advanced to `3fdca38` in this pass: its README table
claimed 42 demo receipt lines while the committed artifact holds 80
(70 events, 9 checkpoints, 1 closing receipt). Corrected and pushed; the
event-kind breakdown already matched the artifact. `cargo test` still
reports 9 passed, 0 failed at the new SHA.
The other four SHAs are unchanged.
All six handoff JSONs now carry `test_result` as a uniform
`{"pass", "fail", "note"}` object.
