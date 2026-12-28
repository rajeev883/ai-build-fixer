# Tests

Automatic tests for the code in `src/build_fixer/`. GitHub runs them on every pull request.

`test_project_setup.py` checks the project itself: every part can be imported, and `.env.example` contains no values. The parts have no code yet, so they have no tests of their own.
