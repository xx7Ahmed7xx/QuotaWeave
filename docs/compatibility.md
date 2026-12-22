# Python compatibility and packaged install verification

## Tested matrix

The QuotaWeave wheel was installed into a fresh isolated virtual environment
outside the source checkout for each interpreter below. The complete test
suite, SDK import-path assertion, installed CLI help, package metadata,
dependency check, and Ruff check passed in every environment.

| Python interpreter | Runtime source | Full suite | SDK import | CLI help | `pip check` | Ruff |
| --- | --- | ---: | --- | --- | --- | --- |
| 3.11.9 | Official python.org Windows x64 release ZIP | 147 passed | Passed from venv `site-packages` | Passed | No broken requirements | Passed |
| 3.12.10 | Official python.org Windows x64 release ZIP | 147 passed | Passed from venv `site-packages` | Passed | No broken requirements | Passed |
| 3.13.5 | Existing official Python x64 runtime; fresh verification venv | 147 passed | Passed from venv `site-packages` | Passed | No broken requirements | Passed |

The tested runtimes are Windows x64. The project metadata declares
`requires-python = ">=3.11"`; this matrix verifies the listed interpreter
versions and does not claim tests on every Python micro release or platform.

## Optional LiteLLM integration

The optional `litellm` extra is constrained to `litellm>=1.114.2,<1.115`.
LiteLLM 1.114.2 was installed from official PyPI in a separate Python 3.13.5
Windows x64 environment. The integration contract and LiteLLM adapter tests
passed against the package's actual `litellm.types.router.RoutingContext`.
The full suite with the optional extra enabled passed (178 tests), including
construction of a real `litellm.Router(plugins=[...])`; Ruff and `pip check`
also passed. The project core environment, without the extra, passed 170 tests
and skipped eight optional integration tests. LiteLLM was absent from the core
environment and is not a core dependency. Other LiteLLM patch/minor versions,
Python 3.11/3.12 integration environments, Linux/macOS, proxy YAML loading,
and a live provider request are not claimed as tested.

## Build and install evidence

- The declared build requirements remain `setuptools>=68` and `wheel`.
- Build environment interpreter: Python 3.13.5.
- Build tools installed from official PyPI: setuptools 84.2.1, wheel 0.48.0,
  and wheel's packaging dependency 26.4.
- Built artifact: `quotaweave-0.1.0-py3-none-any.whl`.
- SHA-256: `a82cadb4c161dfd1657e4867963169af0d8cda757e52df2d316e213b205e4d6d`.
- Fresh verification environments installed the wheel and its runtime
  dependency `keyring` plus test tools from official PyPI. `pip show` reported
  QuotaWeave 0.1.0 and keyring 25.7.0; `pip check` found no broken
  requirements.
- Tests were run from the temporary verification root with the checkout's
  pytest `pythonpath` setting overridden to empty. An explicit assertion
  confirmed `quotaweave.__file__` resolved to that environment's `site-packages`,
  not the source checkout.
- The default pytest temporary root was not writable in the automation
  session. The same full suite was rerun successfully with pytest's supported
  `--basetemp` pointing to a fresh directory inside the isolated verification
  root; no tests were deselected.

The isolated runtime archives, environments, and built wheel were kept under
the current user's temporary `QuotaWeave-Compatibility` directory and are not
part of the repository.

## Optional inference gateway

The `gateway` extra was installed from official PyPI into an isolated Python
3.13.5 Windows x64 environment. `httpx` 0.29.0 satisfied the declared
`httpx>=0.27,<1` range. Ten gateway tests passed, including mock HTTP
completion/streaming, retry, fallback, timeout, cancellation, transformation,
and credential redaction. The complete suite with the gateway extra passed
(180 passed, eight LiteLLM tests skipped); Ruff and `pip check` passed. The
core-only environment passed 170 tests and skipped nine optional tests (one
gateway test module and eight LiteLLM cases). The gateway extra was not tested
under Python 3.11/3.12 or Linux/macOS. No live inference request was made.

## M8 installed-wheel acceptance matrix

Built the M7 commit as `quotaweave-0.1.0-py3-none-any.whl` using Python 3.13.5,
setuptools 84.2.1, and wheel 0.48.0. SHA-256:
`a9d2dee660797885a022f56510fff72b12ce76daf3ee32a61ebc24d84d5cd89f`.
Each fresh verification environment installed that wheel with `dev` and
`gateway` extras from official PyPI. Tests ran from outside the checkout with
pytest's `pythonpath` overridden to empty; a direct import assertion confirmed
`quotaweave.__file__` resolved to each environment's `site-packages`.

| Python | Full suite | Installed SDK import | Installed CLI help | Ruff | `pip check` |
| --- | ---: | --- | --- | --- | --- |
| 3.11.9 | 180 passed, 8 LiteLLM skipped | Passed | Passed | Passed | Clean |
| 3.12.10 | 180 passed, 8 LiteLLM skipped | Passed | Passed | Passed | Clean |
| 3.13.5 | 180 passed, 8 LiteLLM skipped | Passed | Passed | Passed | Clean |

The optional LiteLLM contract tests were separately verified with LiteLLM
1.114.2 on Python 3.13.5/Windows x64 (see M6 above); they remain skipped in
the three gateway-wheel environments because the LiteLLM extra was not
installed there. PyPI advisory scans found no known vulnerabilities in the
resolved gateway/dev, LiteLLM, keyring, SecretStorage, and audited
transitive-package sets. A broad scan also caught outdated `pip` versions in
disposable test environments; those installers were upgraded to 26.3.1, after
which the installed gateway environment scan reported no known vulnerabilities.
Pip is not a QuotaWeave runtime dependency.

These tests cover Windows x64 only. Native Keychain/Secret Service writes,
Windows credential writes without an interactive logon session, Linux/macOS
package behavior, and live provider/inference calls remain unverified.

## M9 installed-wheel acceptance

Built the M9 implementation commit
`3bf6486413972a99af452eda5371ea459ce26d14` as
`quotaweave-0.1.0-py3-none-any.whl` using Python 3.13.5 and the project's
declared build requirements. SHA-256:
`b914baf80a531ffd93d3d8d8ca20ffe4c7df6e9eb55b79c858e0ac299fdc94b2`.
Installed from the exact wheel into a fresh temporary environment outside the
checkout with `dev`, `gateway`, and `litellm` extras from official PyPI.

| Python | Full suite | SDK import path | CLI help | Mocked example | Ruff | `pip check` |
| --- | ---: | --- | --- | --- | --- | --- |
| 3.13.5, Windows x64 | 212 passed, 0 skipped | Passed from external environment `site-packages` | Passed | Passed | Passed | Clean |

The suite ran from the external environment against the repository tests with
pytest's `pythonpath` setting overridden to empty. The LiteLLM extra was
installed, and the optional integration tests ran (no skips). Runtime package
metadata was `quotaweave` 0.1.0 with `keyring` as its runtime requirement;
installed test tools were pytest 9.2.0, pytest-asyncio 1.5.0, and Ruff 0.17.8;
the gateway used httpx 0.29.0 and LiteLLM was 1.114.2. `pip check` found no
broken requirements. The installed CLI's `--help` succeeded and the example
used only mock provider behavior.

This M9 verification covers Python 3.13.5/Windows x64 only. It does not
extend the older M3/M8 Python 3.11/3.12 results to M9 changes. Linux/macOS,
live providers, and real historical schema-v1 installation migration remain
unverified. Ruff emitted the known access-denied warning for the untouched
`.pytest-remediation-release` directory while completing successfully.

## M10 cross-platform CI status

The workflow `.github/workflows/ci.yml` defines the requested matrix:

| OS | Python 3.11 | Python 3.12 | Python 3.13 |
| --- | --- | --- | --- |
| Windows x64 (`windows-latest`) | Local verified; CI pending | Local verified; CI pending | Local verified; CI pending |
| Ubuntu Linux (`ubuntu-latest`) | CI pending | CI pending | CI pending |

The workflow separately installs the core development extra, runs Ruff and
the core suite, installs and tests the gateway extra, installs and tests the
LiteLLM extra, builds a wheel, then installs that wheel with all extras into a
fresh temporary environment outside the checkout. The installed-wheel helper
checks package metadata and import origin, CLI help, the mocked first-use
example, `pip check`, Ruff, and the full suite. M10 has not been pushed, so no
GitHub Actions run has occurred; workflow results are not claimed.

### Actual local M10 results

| Environment | Result |
| --- | --- |
| Windows x64, Python 3.13.5, project `.venv` (gateway available; LiteLLM absent) | 205 passed, 9 skipped; eight optional LiteLLM tests and one POSIX-only permission test |
| Windows x64, Python 3.11.9, fresh wheel environment with all extras, source-build hash `e250…` | 213 passed, 1 skipped; POSIX-only permission test |
| Windows x64, Python 3.12.10, fresh wheel environment with all extras, source-build hash `e250…` | 213 passed, 1 skipped; POSIX-only permission test |
| Windows x64, Python 3.13.5, fresh wheel environment with all extras, source-build hash `e250…` | 213 passed, 1 skipped; POSIX-only permission test |
| Windows x64, Python 3.13.5, fresh wheel from commit `89a208e`, hash `b3e4…` | 213 passed, 1 skipped; POSIX-only permission test |
| Gateway module, installed wheel environment, Python 3.13.5 | 13 passed |
| LiteLLM module, installed wheel environment, Python 3.13.5 / LiteLLM 1.114.2 | 8 passed |

An M10 working-tree wheel was built on Python 3.13.5 using PEP 517 build
isolation and the declared `setuptools>=68` and `wheel` requirements from
official PyPI. This artifact was installed and tested under Python 3.11.9,
3.12.10, and 3.13.5. The artifact was:
`quotaweave-0.1.0-py3-none-any.whl`; SHA-256
`e250d98a72ced3db53f1e68215208ddfa74d2e684066cffd7bfb1efa89840f9c`.
After commit `89a208e243910c94e4b0c6bd3beea66e0fdd08c8`, a new wheel was
built and the exact committed artifact was installed and tested on Python
3.13.5. Its SHA-256 is
`b3e4f2b27d53063981b75bed350f9f4fe11e10d7b7072a994eb0dc2ba64a8ed7` and
its result was also **213 passed, 1 skipped**. The two builds have different
hashes; the 3.11/3.12 results are attributed only to the first hash.
The fresh environment reported package 0.1.0, imported from its external
`site-packages`, and contained `keyring` 25.7.0, pytest 9.2.0,
pytest-asyncio 1.5.0, Ruff 0.17.8, httpx 0.29.0, and LiteLLM 1.114.2.
`pip check`, CLI help, mocked example, Ruff, and the full suite passed.

Added a POSIX-only profile-file mode test requiring owner-only `0600`, and a
cross-platform read-only SQLite test using a path with a space and `#`. The
POSIX test is intentionally skipped on Windows because Windows ACLs do not
use POSIX mode bits. Existing keyring tests mock native backends; no actual
Windows Credential Manager, macOS Keychain, or Linux Secret Service session
was exercised. Linux execution is currently unavailable locally (WSL access
denied and Docker daemon not running); macOS is outside the requested matrix.
These are unverified platform/service behaviors, not claimed as supported by
this M10 run. The prior real historical schema-v1 migration limitation is
unchanged.
