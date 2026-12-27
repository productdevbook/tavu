# Ecosystem experiment preregistration

The [selection and versions](../scripts/ecosystem/projects.txt) are fixed. We chose eight widely used Python libraries and two JavaScript libraries with existing test suites. Any installation failures stay in the denominator.

[Python inputs](../scripts/ecosystem/load.py) in order are 20 thousand HTML rows, 4 thousand session records, an HTML list of 40 thousand products, conversion of 20 thousand objects to dictionaries, filtering and projection on 40 thousand products, 25 searches over 6 thousand products, 3 thousand HTTP requests and 1,500 lines of Python. [Node inputs](../scripts/ecosystem/load.cjs) compare a hundred-product page 8 thousand times or convert it to JSON 3 thousand times.

Start at 0 with scales 1, 2, 4 and 8. Expect linear growth apart from fixed startup overhead. Profile and acceptance load is 4×. Separate output checks use (scale, start) pairs (1, 37) and (2, 101). Run seven pairs, original first, reversing order every round. Median time or peak RSS must fall at least 3%, the other may rise at most 5%, and the winning metric must fall in at least five pairs. Output and error digests must match every run and all project test results must be preserved.
