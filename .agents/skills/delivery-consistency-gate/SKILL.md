---
name: delivery-consistency-gate
description: "Use when starting, deploying, demonstrating, or accepting a web application to prevent source, image, port, and feature-version drift."
---

# Delivery Consistency Gate

Use this skill whenever a task changes a user-facing web application and someone will open a URL, inspect a deployed container, or accept a feature. The goal is to prove that the URL being demonstrated serves the source version that was just changed and that the requested feature structure is present.

## Non-negotiable rules

- Treat the source tree, built artifact, running container, and demo URL as four separate identities. Do not infer one from another.
- Never claim a feature is deployed from a successful source build alone. Rebuild the serving image after frontend changes and recreate the serving container.
- Do not trust a cached build when the previous image predates the relevant source changes. Use a no-cache rebuild once, then record the resulting image/container creation time or digest.
- Classify every URL as a design preview, development server, deployed application, API, or report/artifact endpoint before comparing it. Never replace a design-preview port with the deployed application.
- Every documented application port must be checked. Only ports explicitly intended to serve the same built application should have matching body and asset hashes.
- A browser-level check is required when Playwright is available. If the browser binary is missing, report that limitation and do not describe the check as passed.
- Validate the requested information architecture, not just HTTP 200. Check the route, navigation label, tab label, and critical action list from the acceptance matrix.
- Preserve unrelated services and worktree changes. Do not kill an unknown process or run destructive cleanup just to make a port available.

## Workflow

1. **Inventory the release identity.** Record the repository root, current Git revision, dirty paths, canonical build command, serving image, container name, backend URL, and every user-facing URL with its role. Read persisted brainstorm `server-info` files before reusing a port; then read the compose file, Dockerfile, frontend request base URL, and router.
2. **Separate design status from deployment status.** If the requested information architecture is not present in source, say so explicitly. Do not treat a port rebuild as completion of an unimplemented tab or workflow.
3. **Build the artifact.** Run the project's typecheck/build. After UI source changes, run the container build and recreate the container. Use `--no-cache` when the image timestamp or digest cannot be tied to the source revision.
4. **Check live endpoints.** Run `scripts/verify_delivery_consistency.ps1 -ProjectRoot <repo> -AppUrl <app> -DesignUrl <preview> -BackendUrl <api> -FrontendContainer <container>` with the actual URLs and container name. It must report HTTP success, identical hashes for equivalent frontend URLs, a healthy backend, and the active container identity when Docker is available.
5. **Run feature acceptance.** Use [acceptance-matrix.md](references/acceptance-matrix.md). For React apps, load the real URL with Playwright, authenticate using the test account or fixture, and assert the required route, tabs, and action affordances. Capture a screenshot when visual layout is part of acceptance.
6. **Report evidence.** State the source revision, image/container identity, URLs checked, build/test results, browser result, and any warnings or blocked checks. A failed browser dependency is a test gap, not a pass.

## Project-specific defaults

This repository currently uses `http://localhost:60152` for the approved automation-workbench design preview, `http://localhost:8080` for the Docker application, and `http://localhost:18000` for the backend. These URLs have different roles. Treat them as defaults only; re-read brainstorm `server-info`, `docker-compose.yml`, and the active process list each time.

## Supporting resources

- Run [scripts/verify_delivery_consistency.ps1](scripts/verify_delivery_consistency.ps1) for the non-browser deployment check.
- Read [references/acceptance-matrix.md](references/acceptance-matrix.md) when a task changes routes, navigation, tabs, or user-visible workflows.
