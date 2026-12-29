---
tags: [knowledge, ai, cost, rnd, owner-request]
updated: 2026-12-29
status: active
open_loop: OpenAI's own pages were read only through search extracts; read them in full before building or applying
answers: can customers use their own AI account on our site | can we use the customer's ChatGPT or Claude subscription | sign in with ChatGPT | who pays for the AI | can the site ask an AI without charging us | bring your own AI | can someone's Claude connect to our site
---

# Can the site use the customer's own AI account?

Owner, 2026-12-28: *"can we create pass throughs to the customers desired ai ie they sign in with their account of ai from what ever provider at the start and from
there at diff sections at the site for example where we need to find the relevent language we can ask a ai directly with out charging the system but passing it
through to the customers preffered ai they probably alr pay for"*

**Short answer: not for every provider today.** Each AI company decides, and they differ. Checked 2026-12-29; these rules moved several times in 2026, so check again before acting.

| AI | Can our site run on the person's subscription? | How checked |
|---|---|---|
| ChatGPT | **Only if OpenAI accepts us.** "Sign in with ChatGPT" can let Go, Plus, Pro and Business users spend their plan in participating apps, with a weekly cap per app they set. Commercial partners are picked, through an interest form; paid or remotely hosted apps are sent to the waitlist. The terms also ask that requests come from a computer the user controls, that sign-in tokens aren't stored in a remote or managed place, and that nobody has to pay us to use it | search extracts of OpenAI's help, developer and terms pages; the pages themselves are blocked from here |
| Claude | **No.** Anthropic *"does not permit third-party developers to offer Claude.ai login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users"* | [Anthropic's page](https://code.claude.com/docs/en/legal-and-compliance), read in full |
| Gemini | **No.** Plans cover Google's own tools. A trial to January 9, 2027 lets Ultra subscribers use seven listed apps | search extracts of Google's pages |

**Our repo being public doesn't make it "open source".** It has no license, and OpenAI's self-serve route looks aimed at apps running on the person's own computer. Whether a hosted free site could
qualify is unknown; only OpenAI can say.

## Ways around it
1. **Copy and paste.** Works with every AI, free plans included, and needs nobody's permission: [[testing/redlines_stage1]].
2. **Turn it round: their AI connects to our site.** The person asks inside their own chat, which reads the bill from us and saves the lines back. Their plan pays. Claude allows one such
   connection even on its free plan. ChatGPT is confirmed only for business and school plans; personal plans are unclear. Each person sets it up once.
3. **A paid key, or a pay-as-you-go account such as OpenRouter.** Allowed, but it is a second bill on top of the subscription, and a hard setup for a volunteer.
4. **We pay.** No work for the user. The owner turned this down for *"cost and unpredictability"* ([[ideas/drafting_war_room]] §12).

**Suggested, not decided:** start with 1; try 2 with Claude as the next R&D step; the owner can ask OpenAI about ChatGPT. Build any AI feature so the provider can be swapped, and never so that a page breaks without one.

**Risks with any of them:** team positions would go to the person's AI company, so the team must know; a provider can change its rules overnight, as happened in 2026; two people's AIs may give different answers for one bill.
