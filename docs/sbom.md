# SBOM / supply chain note

Runtime: Python 3.11/3.12 standard library only; online dashboard
function: Node.js standard library only. No third-party runtime
dependencies, so there is no dependency vulnerability surface to
scan today. GitHub Actions uses actions/checkout and
actions/setup-python; Dependabot watches action updates
(.github/dependabot.yml). Pinning actions to full SHAs and
disabling credential persistence remain pending because the
automation app lacks the `workflows` permission (see roadmap).
