# kindchange | The same test changed between an assertion failure and a test error.

Keep the candidate in review. A setup error can prevent the original assertion from being reached, and a fixed setup error can reveal an assertion that now fails. Both revisions still contain a broken case. Treating the two categories as interchangeable loses this distinction.

Compare where execution stopped in each private log and run the narrow test after correcting setup. Do not export those logs or claim a repair based on the change in category.
