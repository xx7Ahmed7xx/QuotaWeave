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
