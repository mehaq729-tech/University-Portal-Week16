# Home Task: Test and Improve Semester-Project Code

Module: saving and managing student records (`app.py`, roll numbers in `index.html`).

## Problems found and fixed
1. **Bug: duplicate roll numbers.** Roll numbers were made by counting students, so after a
   delete a new student could get a number that was already in use. `nextRoll()` now uses
   the highest existing number + 1.
2. **Missing validation.** The server saved student records without checking them.
   `validate_students()` now rejects incomplete records, blank names and duplicate rolls.
3. **Long, repeated code.** The change-detection loop moved into `changed_keys()`, with a docstring.

4. **Bug: changes were never saved to the server.** The save code called `uid()`, which only
   existed inside another block, so it failed silently. It now creates the username itself.

## Logging
Failed login (warning), rejected save: old version or invalid data (warning), successful save (info).

## Assertions
`write_state()` checks the version and state type; `changed_keys()` checks its input.

## Unit tests
`test_app.py` has 6 tests (normal, edge and invalid cases). Run: `python -m unittest -v`
