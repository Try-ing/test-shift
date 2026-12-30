# newbreak | A candidate test failed or errored without a matching broken identity before.

Block the comparison and inspect that case in the private report. Separate a previously passing test, a previously skipped test, and a new test. Only the first is direct evidence of a pass becoming a failure. The other two also need investigation before release.

Try the same narrow test on the old revision in a clean build when the test exists there. Keep module, suite, test class and parameter label together. A different test with the same method name is a different identity. Check for renames and unstable labels. Do not infer why the case broke from a count.
