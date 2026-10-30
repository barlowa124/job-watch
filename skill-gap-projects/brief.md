New task from the job-search chat, at the user's direction. The user wrote: "for the skills that are not on the resume you need to tell the github chat to do a project that demonstrates the proficiency so you can apply to the job and reference the project."

This is separate from the Evonaire work. Leave the Evonaire repos alone. That push-access block needs nothing from this task.

Build the six projects below in priority order. Each one is a new public repo under barlowa124 plus a handoff file. Start project 1 now. After writing a handoff file, begin the next project in the same turn. Stop only when all six handoff files exist. If a project hits a blocker you cannot clear, write its handoff file with "status": "blocked" and the exact error, then move on. Apart Research closes 2026-11-03 end of day AoE, so if project 1 is unfinished at 20:00 EDT on 2026-10-31, pause it and finish project 2 first.

Standards for every repo. Ship working code with tests and a README covering what was built, how to run it, measured results and limits. Every number in the README traces to a committed artifact produced by a committed command. Report only what ran. Failed and partial results stay in the README, labeled as failures. Name only tools the project ran. The README describes the project and makes no claim about employment, coursework, production use or years of experience. Keep the commit trailers your tooling adds. Keep credentials, SSN digits, transcripts, home address and phone number out of every repo. Run python3 ~/.config/devin/skills/desloppify/deslop.py FILE on READMEs, docs and commit messages, then fix every hit.

Environment limits. Sudo needs a password and the Docker socket denies this user, so install toolchains in user space (mise, tarballs under ~/.local/opt, venvs) and do not try to obtain root. Open no PRs against third-party repos for this task. Do not apply to any job or edit applications_log files, because the job-search chat handles applications. Once a project's test command passes, add one row for it to the README in barlowa124/barlowa124.

Handoff file. Write ~/Work/job-watch/skill-gap-projects/<repo>.json with the keys status, repo_url, commit_sha, setup_commands, test_command, test_result (pass and fail counts copied from the run), results (a list of objects with metric, value, artifact_path), resume_bullets (two or three lines that lead with what was built and end with a metric, verified facts only), skills_shown, limits (what the project does not show) and target_reqs. The job-search chat will verify each project from a fresh clone using those commands before any application cites it. A result that does not reproduce will not be used. Target URLs and live checks are in ~/Work/job-watch/skill-gap-projects/targets.json.

## Project 1: Mmu-verification

Targets are NVIDIA ASIC Verification Engineer, Memory Management, New College Grad 2027 (JR2026341, Durham NC) and Marvell Design Verification Intern MS (2604506, Morrisville NC). The postings ask for SystemVerilog, C or C++, test planning, coverage closure, reusable verification components, constrained random testing, functional coverage, assertion-based verification, object-oriented programming, GDB and Python. They list memory subsystem micro-architecture, arbiters, scoreboards, UVM and semiformal verification as pluses.

The DUT is a SystemVerilog MMU with a set-associative TLB, a hardware page-table walker (RISC-V Sv39) and a round-robin arbiter on the shared memory port. The testbench is class-based, with transaction, driver, monitor, agent, scoreboard, coverage collector and environment classes using rand fields and constraints. Use the UVM library only if it compiles and runs on your simulator, and otherwise state in the README that the layers are hand-written SystemVerilog classes. A C++ reference model reached through DPI-C feeds the scoreboard. Write SVA for handshakes, arbiter fairness, TLB invalidation and page faults, plus SymbiYosys proofs for the arbiter and TLB lookup.

Include a test plan document mapping each feature to tests, coverage bins and assertions. Include a Python regression runner that sweeps at least 100 seeds, merges coverage and prints a closure report. Include a bug-injection study with at least ten RTL mutations kept as committed patches and a table showing which checker caught each one after how many cycles, with misses listed.

The OSS CAD Suite tarball from YosysHQ releases provides verilator, yosys, sby and z3 without root. Check what your Verilator build supports for randomize constraints and covergroups. If covergroups do not work, implement the bins in a coverage class and say so. The limits section must state that no commercial simulator (VCS, Xcelium, Questa) was used.

## Project 2: Agent-incident-hunt

The target is Apart Research AI Cyber Threat Researcher (OSINT), remote. The posting asks for hands-on OSINT or threat hunting, pivoting on indicators across public sources, tracking changing tactics, triage by credibility, severity and research value, careful evidence preservation, clear sourced reports, and automation with scripts and LLMs. MITRE ATT&CK is a plus. Honeypots, canary tokens and decoy services are named responsibilities.

Write collectors for public sources reachable without logins or paid keys: AI Incident Database, urlscan.io public search, Wayback CDX, GitHub search through gh, HN Algolia. Add a versioned indicator file and a pivot command that takes one indicator, searches at scale and outputs linked observations. The evidence store records captured bytes, SHA-256, retrieval time, source URL, archive snapshot URL and a hash-chained log entry. Add a triage rubric with an LLM-assisted step that records its rationale.

Produce real case files from real public sources, each with citations, confidence, confirmed versus inferred facts, an autonomy assessment and an ATT&CK or ATLAS mapping. Aim for five. Report the true count if fewer turn up, and invent nothing.

Add a decoy web service with canary tokens and detection rules separating agent traffic from ordinary bots and humans, evaluated on labeled traffic you generate locally (headless browser, scripted LLM agent, plain HTTP bots). Run it on localhost or in a network namespace and label it as lab data in the README.

Collection stays passive and limited to public sources. No login bypass, no scanning or probing third-party systems, no dark-web access, no executing captured payloads, no tunnels or public exposure of this machine. Honor robots.txt and API rate limits. Redact personal data of private individuals in published case files.

## Project 3: Agent-syscall-trace (Rust)

Targets are Cefense Founding Engineer, remote US (kernel-level visibility, threat hunting, tracing what agents do) and Lucid Computing Member of Technical Staff, remote allowed (Rust or C, hash-chained logs, attestation, network measurement).

Build a tracer for an AI agent's process tree using seccomp user notification, ptrace or both, capturing execve, openat, connect and child creation. Emit a normalized event stream with an Ed25519-signed job manifest, hash-chained receipts and allow, flag or block policy evaluation. For network evidence, work inside a user and network namespace (unshare -Urn works here), capture on a veth pair with AF_PACKET and commit per-flow metadata to a Merkle tree without retaining payloads, then cross-check the commitments against the manifest.

Add a threat model document and an adversarial test suite covering log tampering, truncation, forked children, shell wrappers and io_uring or other bypass paths, stating what is caught and what is missed. Commit benchmarks for per-syscall overhead and packets hashed per second. EBPF needs CAP_BPF, which this account lacks, so state that in limits.

## Project 4: K8s-platform-lab (Go)

The target is Twilio Software Engineer, Platform Engineering L2 (8026207), remote US. The posting asks for Kubernetes deployments, pods and services, GitOps with ArgoCD, CI/CD, Shell, Terraform, YAML, Go, AWS or Azure basics, metrics, alerts and tracing.

Build a Go service and a controller with Prometheus metrics and OpenTelemetry traces, Helm or Kustomize manifests, ArgoCD Application manifests and Terraform configuration. Without Docker, try rootless k3s or kind on rootless podman. If neither runs, use envtest with kube-apiserver and etcd and say so. Measure a rolling upgrade and a pod-kill recovery on whatever cluster ran. If no cloud account was used, say so.

## Project 5: Concept-erasure-lab (Python, PyTorch)

The target is EleutherAI Researcher, Interpretability, applied to by email with a resume, three papers to build on and repo links. The posting wants at least three of interpretability experiments, tooling such as concept erasure, literature review, proofs and written results.

Implement LEACE from Belrose et al. 2023. Test it against its closed-form guarantees and against the concept-erasure package. Run a layer sweep on activations from a local small model (SmolLM2-135M or Gemma 3 270M) with linear probes before and after erasure and a measured behavioral effect. Add one falsifiable question, such as whether a nonlinear probe recovers the concept after linear erasure. Write it up in the README with plots and keep negative results. The RTX 4090 is shared with other sessions, so check free memory first.

## Project 6: Lean-chain-proofs (Lean 4)

The target is Beneficial AI Foundation Research Engineer, remote. The posting asks for experience with automated proving or verification, plus tooling such as parsers, analyzers, tactics, profilers and AI-assisted tools.

Formally specify the hash-chain verifier from trust-tools/inference_receipts and prove tamper detection and the append-only prefix property in Lean 4, with collision resistance stated as an explicit hypothesis. No sorry. Commit the lake build output. Add an AI-assisted proof tool in which a model proposes proofs, the Lean kernel checks them and results are logged over a fixed lemma set with a pass rate. Add a small profiler that parses per-declaration elaboration times.
