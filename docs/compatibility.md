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
