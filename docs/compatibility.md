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
`httpx>=0.27,<1` range. Nine gateway tests passed, including mock HTTP
completion/streaming, retry, fallback, timeout, cancellation, transformation,
and credential redaction. The complete suite with the gateway extra passed
(180 passed, eight LiteLLM tests skipped); Ruff and `pip check` passed. The
core-only environment passed 170 tests and skipped nine optional tests (one
gateway test module and eight LiteLLM cases). The gateway extra was not tested
under Python 3.11/3.12 or Linux/macOS. No live inference request was made.
