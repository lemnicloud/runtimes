# base-15-1-r6

FreeBSD 15.1 base copied from r5, retaining its packages, shell and RPC behavior.
Adds structural validation for scalar `service` fields. The control plane checks
namespace, private network, runtime filter and current endpoint eligibility.
Service values are private `hostname:port` strings; no credentials are resolved.

Build r6 ready before building WordPress or another service-field adapter. Existing
r5 children and deployed snapshots remain unchanged. Service field descriptors
also require the updated backend, rebuilt/restarted runner and frontend.

Base runtime records cannot declare smoke tests. WordPress carries the r6 SDK
compatibility checks in its child smoke tests; the shared SDK also has local
contract tests.
