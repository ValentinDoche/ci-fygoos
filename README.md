# ci-fygoos

Shared CI for the `-fygoos` packages: reusable GitHub Actions workflows and the test runner that installs and checks a package on a real FygoOS VM.

The package repos (`radarr-fygoos`, `sonarr-fygoos`, `openspeedtest-fygoos`...) call these workflows from their own `release.yml` and `check-upstream.yml`. Nothing here is released: the package repos read `main`.

## Workflows

### `fygoos-test.yml`: test a package on FygoOS

Builds a throwaway x86-64 VM from the official FygoOS installer, then installs the package on the oldest supported FygoOS (`os_min_version`), updates FygoOS, and on the latest one does a new install, the upgrade from the previous release, opens the app and uninstalls it. It also writes the release notes of the version from `CHANGELOG.md` and stops when the section is missing or malformed.

- Inputs: none. Secrets: none (it uses the caller's `github.token`, `contents: read`).
- The caller must upload its `.fpk` as the artifact `packages` before this job, and have `package/manifest`, `package/app/ui/config`, `CHANGELOG.md` and `README.md` in its repo.
- Artifacts it leaves: `release-notes` (`release-notes.md`) and `fygoos-screens` (every screen, the README images under `readme/`).

```yaml
  test-fygoos:
    needs: test
    uses: ValentinDoche/ci-fygoos/.github/workflows/fygoos-test.yml@main
```

### `gateway-update.yml`: follow gateway-fygoos

Compares the gateway-fygoos version pinned in the caller's `src/go.mod` with the latest tag. Minor or patch: bumps `src/go.mod` on the default branch. Security version (a line `Security: ...` in the tag message): also bumps the package revision, tags it and starts the caller's `release.yml`. Major: opens an issue.

- Inputs: none. Secrets: none (it uses the caller's `github.token`).
- The caller must grant `contents: write`, `actions: write` and `issues: write`, and have `src/go.mod`, `package/manifest`, `CHANGELOG.md`, `CLAUDE.md` and a `release.yml` with `workflow_dispatch`.

```yaml
  gateway:
    permissions:
      contents: write
      actions: write
      issues: write
    uses: ValentinDoche/ci-fygoos/.github/workflows/gateway-update.yml@main
```

## Scripts

`tests/vm/`, checked out by `fygoos-test.yml` into `.fygoos/` of the caller's workspace:

- `start.sh`: starts the FygoOS VM with QEMU.
- `qmp.py`: drives the VM through its QMP socket (keys, clicks, screenshots).
- `fygoos.py`: drives FygoOS through its web page, as a user would (`setup`, `volume`, `minimum`, `update`, `app`).
- `release_notes.py`: prints the release notes of the manifest version from `CHANGELOG.md`.
- `readme_images.py`: replaces the README images with those taken on FygoOS. The `screenshots` job of each package's `release.yml` runs it after checking out this repo:

```yaml
      - uses: actions/checkout@v4
        with:
          repository: ValentinDoche/ci-fygoos
          path: .fygoos
      # ...
      - run: python3 .fygoos/tests/vm/readme_images.py .screens/readme "${GITHUB_REF_NAME#v}"
```

## Pinning

`@main` follows this repo. A package that pins by commit (`@<sha>`) must pin the same commit in both places of its `release.yml` (`test-fygoos` and the checkout of `screenshots`). Note that `fygoos-test.yml` always checks out the scripts from `main`.
