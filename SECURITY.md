# Security policy

falsegreen runs untrusted code (candidate patches and their tests) inside Docker containers; see `docs/THREAT_MODEL.md` for what is and is not protected.

**Reporting a vulnerability:** use GitHub's private vulnerability reporting on this repository (Security tab, "Report a vulnerability"). Please do not open a public issue for a sandbox escape, a leakage path or a way around the budget guard. Expect a reply within a few days; this is a research project with one maintainer, so there is no bug bounty.

**Supported versions:** only the latest commit on `main`.

**Running it safely:** run stage 2 and the labelling jobs on a disposable machine, never on one holding credentials you care about; keep `config/budget.yaml` limits; never pass real API keys to code inside a container.
