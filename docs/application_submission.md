# Application submission (draft)

Edit this so that it is true for you before sending, and fill in the bracketed parts. Send only what is below the line.

---

**GitHub repository:** https://github.com/shafiqahmed-786/goaified-hr-it-agent

**Loom demo:** [paste Loom link here]

**What interests you about working for this company?**

The assignment reflects the kind of engineering I want to work on: agents that answer from a company's own data, act through tools, and have to be safe while doing it. [Add one specific sentence about GoAified: a product, something you read, or something from your conversations with them.]

**Hardest technical part**

Making sure the model was never the thing keeping the system safe. Employee IDs are read from the user's own words, a ticket needs an explicit request, citations are built from retrieved rows, and employee records never reach the model. Voice had to fit the same rule, so it only converts speech to text and back around the one agent that typed questions use.

**What I would improve next**

Sign-in first, so employees can only see their own records; today any ID can be queried. Then an evaluation set run against a real model to measure retrieval, grounding and refusals, and conversation memory so follow-up questions work.
