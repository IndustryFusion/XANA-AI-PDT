## 1. Backend

- [x] 1.1 Read the attribute again before each whole-attribute write, apply the edit again to the second read when it changed, at most three times, then refuse as `conflict` with nothing written. Verified by `tests/test_write_back_retry.py`: "A device update between the read and the write" for an edit at a path, an added sub-attribute, a deleted dataset instance and an attribute written whole (each fails on main), and "An attribute that keeps changing".
- [x] 1.2 Leave merges unchecked. Verified by the existing broker tests (`tests/test_explorer_broker.py`, `tests/test_data_writes.py`), unchanged.
