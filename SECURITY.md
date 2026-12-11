# Security policy

## Reporting a vulnerability

Report vulnerabilities privately through GitHub's private vulnerability reporting: open the repository's **Security** tab and choose **Report a vulnerability**. Do not open a public issue, pull request or discussion for a security problem.

Please include:

- the affected runtime, script or tool, and the commit you tested;
- what an attacker can do and under which conditions;
- steps to reproduce, or a proof of concept;
- any suggested fix or mitigation.

We will acknowledge the report, investigate, and keep you informed while a fix is prepared. Please keep the details private until a fix is released.

This project does not offer a bug bounty.

## Scope

This repository covers the runtime catalog and its tooling: manifests, setup scripts, files installed into runtime templates, RPC adapters and the scripts at the repository root. Vulnerabilities in upstream software that a runtime installs should also be reported to that project.
