# maskedbreak | The number of broken tests stayed flat. Their identities changed.

Stop the candidate. With baseline A failed and B passed, swapping those two outcomes keeps the dashboard at one failure but adds one regression. Match the module, suite, class and test name. Show the new break and the old recovery as two separate changes. Never subtract the recovery from the failure.

Check how much information totals discard. Let a and b count broken identities before and after. Let s count shared identities and u count all distinct identities across both runs. Between max(0, a + b - u) and min(a, b, s) broken identities can persist. Subtract that overlap from b to bound new breaks. Only comparing the actual identities establishes where in that interval this pair falls.

Ask the build owner to rerun the new failure on both revisions under the same setup before attributing cause. A rename or unstable parameter label can also change identity.
